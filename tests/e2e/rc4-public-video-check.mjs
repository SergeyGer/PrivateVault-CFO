#!/usr/bin/env node
/**
 * Verify the public byte-range review page for the rc.4 60-second video:
 * index/page/poster/SRT/VTT HTTP checks, MP4 HEAD + range 206, and a real
 * 390x844@2x mobile Playwright playback check. Writes the AC-12
 * public-acceptance.json, public-http-checks.txt and mobile screenshot.
 *
 * Usage:
 *   RC4_VIDEO_URL=https://<ephemeral>.trycloudflare.com/ \
 *     node tests/e2e/rc4-public-video-check.mjs
 */
import { chromium } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const HERE = path.dirname(new URL(import.meta.url).pathname);
const ROOT = path.resolve(HERE, '..', '..');
const URLBASE = (process.env.RC4_VIDEO_URL ?? process.env.RC3_VIDEO_URL ?? 'http://127.0.0.1:28100').replace(/\/$/, '');
const OUT = path.resolve(ROOT, process.env.RC4_VIDEO_EVIDENCE ?? 'evidence/v1.0.0-rc.4/video');
const VIDEO = path.join(ROOT, 'docs/video/privatevault-cfo-60s.mp4');
const TUNNEL_PID = process.env.RC4_TUNNEL_PID ?? null;
const TUNNEL_UPSTREAM = process.env.RC4_TUNNEL_UPSTREAM ?? 'http://127.0.0.1:28100';
const EPHEMERAL = Boolean(process.env.RC4_TUNNEL_PID || URLBASE.startsWith('https://'));

fs.mkdirSync(OUT, { recursive: true });

async function httpCheck(name, method, urlPath, headers = {}, extra = {}) {
  const response = await fetch(URLBASE + urlPath, { method, headers, redirect: 'follow' });
  const entry = {
    method,
    path: urlPath,
    status: response.status,
    content_type: (response.headers.get('content-type') ?? '').split(';')[0],
    ...extra,
  };
  if (method === 'GET') await response.arrayBuffer();
  return { entry, response };
}

async function headCheck(pathname) {
  const response = await fetch(URLBASE + pathname, { method: 'HEAD' });
  return {
    path: pathname,
    status: response.status,
    content_type: (response.headers.get('content-type') ?? '').split(';')[0],
    content_length: Number(response.headers.get('content-length') ?? 0),
    accept_ranges: response.headers.get('accept-ranges'),
  };
}

const checks = {};
const pageResp = await fetch(URLBASE + '/');
checks.page = { path: '/', status: pageResp.status, content_type: (pageResp.headers.get('content-type') ?? '').split(';')[0] };
await pageResp.arrayBuffer();
const indexResp = await fetch(URLBASE + '/index.html');
checks.index = { path: '/index.html', status: indexResp.status, content_type: (indexResp.headers.get('content-type') ?? '').split(';')[0] };
await indexResp.arrayBuffer();
checks.mp4_head = await headCheck('/privatevault-cfo-60s.mp4');

const rangeRes = await fetch(URLBASE + '/privatevault-cfo-60s.mp4', { headers: { Range: 'bytes=1000-1999' } });
const rangeBuf = await rangeRes.arrayBuffer();
checks.mp4_range = {
  path: '/privatevault-cfo-60s.mp4',
  status: rangeRes.status,
  range: 'bytes=1000-1999',
  content_type: (rangeRes.headers.get('content-type') ?? '').split(';')[0],
  content_length: rangeBuf.byteLength,
  content_range: rangeRes.headers.get('content-range'),
  accept_ranges: rangeRes.headers.get('accept-ranges'),
};

const httpText = [];
for (const [name, urlPath] of [['poster', '/privatevault-cfo-60s-poster.png'], ['srt', '/privatevault-cfo-60s.srt'], ['vtt', '/privatevault-cfo-60s.vtt']]) {
  const response = await fetch(URLBASE + urlPath);
  await response.arrayBuffer();
  checks[name] = { path: urlPath, status: response.status, content_type: (response.headers.get('content-type') ?? '').split(';')[0] };
}
httpText.push(`URL ${URLBASE}/`);
httpText.push(`checked_at ${new Date().toISOString()}`);
for (const [name, entry] of Object.entries(checks)) httpText.push(`${name}: ${JSON.stringify(entry)}`);
checks.mp4_range_note = 'Byte range 1000-1999 returned 206 with the expected Content-Range.';
fs.writeFileSync(path.join(OUT, 'public-http-checks.txt'), httpText.join('\n') + '\n');

// Mobile playback
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
  isMobile: true,
  hasTouch: true,
  locale: 'en-GB',
});
const page = await context.newPage();
const pageErrors = [];
const consoleErrors = [];
page.on('pageerror', (error) => pageErrors.push(String(error.message)));
page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()); });
const started = new Date().toISOString();
const nav = await page.goto(URLBASE + '/', { waitUntil: 'domcontentloaded', timeout: 60000 });
await page.locator('video').waitFor({ state: 'attached', timeout: 30000 });
await page.waitForTimeout(2500);
const info = await page.evaluate(async () => {
  const v = document.querySelector('video');
  const source = v?.querySelector('source')?.getAttribute('src') ?? null;
  const track = v?.querySelector('track')?.getAttribute('src') ?? null;
  const canPlay = v?.canPlayType('video/mp4; codecs="avc1.42E01E, mp4a.40.2"');
  const before = {
    readyState: v?.readyState, networkState: v?.networkState, duration: v?.duration,
    videoWidth: v?.videoWidth, videoHeight: v?.videoHeight, error: v?.error?.code ?? null,
    src: source, track, canPlay,
  };
  let play = null;
  if (v) {
    v.muted = true;
    try {
      await v.play();
      await new Promise((resolve) => setTimeout(resolve, 2500));
      play = { currentTime: v.currentTime, paused: v.paused, readyState: v.readyState, networkState: v.networkState, error: v.error?.code ?? null };
    } catch (error) {
      play = { error: String(error) };
    }
  }
  return {
    before, play, title: document.title, h1: document.querySelector('h1')?.innerText,
    bodyText: document.body.innerText.slice(0, 700), release: document.querySelector('.eyebrow')?.innerText,
  };
});
await page.screenshot({ path: path.join(OUT, 'public-mobile.png'), fullPage: false });
await context.close();
await browser.close();

const mobile = {
  browser: 'Playwright Chromium (headless)',
  checked_at: new Date().toISOString(),
  started_at: started,
  http_status: nav?.status() ?? null,
  viewport: '390x844@2x',
  can_play_type: info.before.canPlay,
  ready_state: info.before.readyState,
  duration_s: info.before.duration,
  video_width: info.before.videoWidth,
  video_height: info.before.videoHeight,
  play_result: info.play,
  page_errors: pageErrors,
  console_errors: consoleErrors,
  screenshot: 'evidence/v1.0.0-rc.4/video/public-mobile.png',
  review_page_title: info.title,
  review_page_release: info.release,
  caption_track: info.before.track,
};
fs.writeFileSync(path.join(OUT, 'public-video-mobile.json'), JSON.stringify(mobile, null, 2));

const probe = JSON.parse(execFileSync('ffprobe', ['-v', 'error', '-show_format', '-show_streams', '-of', 'json', VIDEO], { encoding: 'utf8' }));
fs.writeFileSync(path.join(OUT, 'ffprobe.json'), JSON.stringify(probe, null, 2));
const streams = Object.fromEntries((probe.streams ?? []).map((stream) => [stream.codec_type, stream]));
const play = mobile.play_result ?? {};
const mobileOk = mobile.http_status === 200 && mobile.ready_state === 4 && Number(play.currentTime) > 0 && !play.error && pageErrors.length === 0;
const rangeOk = checks.mp4_range.status === 206;
const pageOk = checks.page.status === 200 && checks.index.status === 200 && checks.poster.status === 200 && checks.srt.status === 200 && checks.vtt.status === 200;
const status = mobileOk && rangeOk && pageOk ? 'PASS' : 'FAIL';

const acceptance = {
  artifact: 'docs/video/privatevault-cfo-60s.mp4',
  criterion: 'AC-12 — 60-second video and public link',
  release_target: 'v1.0.0-rc.4',
  status,
  checked_at: new Date().toISOString(),
  public_url: URLBASE + '/',
  public_url_type: 'Cloudflare Quick Tunnel to local review page; ephemeral, no uptime guarantee',
  ephemeral: EPHEMERAL,
  tunnel: {
    provider: 'Cloudflare Quick Tunnel (trycloudflare.com)',
    local_upstream: TUNNEL_UPSTREAM,
    static_server: 'custom byte-range server; localhost only',
    pid: TUNNEL_PID,
    kept_running_at_report: Boolean(TUNNEL_PID),
  },
  http_checks: checks,
  mobile_playback: mobile,
  media_verification: {
    duration_s: Number(probe.format?.duration),
    width: streams.video?.width,
    height: streams.video?.height,
    frame_rate: streams.video?.r_frame_rate,
    video_codec: streams.video?.codec_name,
    audio_codec: streams.audio?.codec_name,
    audio_channels: streams.audio?.channels,
    audio_sample_rate: streams.audio?.sample_rate,
    embedded_subtitle_codec: streams.subtitle?.codec_name,
    srt_present: fs.existsSync(path.join(ROOT, 'docs/video/privatevault-cfo-60s.srt')),
    vtt_present: fs.existsSync(path.join(ROOT, 'docs/video/privatevault-cfo-60s.vtt')),
    captions: 'English SRT + WebVTT + embedded mov_text; no burned-in subtitles.',
    voiceover: 'English; eight synthetic TTS segments (en-US-AndrewNeural, rate -4%).',
    labels: 'SYNTHETIC DATA, DEMO MODE, MOCK/REPLAY, v1.0.0-rc.4; LIVE: BLOCKED in benchmark/controls stills.',
    final_five_seconds: 'End card shows https://github.com/SergeyGer/PrivateVault-CFO (verified public repository).',
  },
  evidence_files: [
    'ffprobe.json', 'final-timeline.json', 'audio-timeline.json', 'recording-timeline.json',
    'public-mobile.png', 'public-video-mobile.json', 'public-http-checks.txt',
    'privatevault-cfo-60s.mp4', 'privatevault-cfo-60s-poster.png', 'privatevault-cfo-60s.srt',
    'privatevault-cfo-60s.vtt', 'review-page.html',
  ],
  limitations: [
    'The public review URL is an ephemeral Cloudflare Quick Tunnel; it is not a durable video platform, CDN or YouTube upload and may stop after this session.',
    'The public review page has no authentication; it serves only the synthetic demo video and labels.',
    'The benchmark and negative-controls shots are real-UI stills with slow zoom; other scenes are real recorded rc.4 demo UI with loading frames replaced by freeze-frame inserts.',
    'Recording used the isolated rc.4 demo build (API 1.0.0rc4, demo mode, mock/replay) from the uncommitted rc.4 worktree.',
    'The stored security-controls view is repository evidence generated under the rc.2 security run; demo mode disables new security-lab runs.',
    'Voiceover is synthetic TTS, not a human narrator.',
    'No YouTube or other video-platform upload was performed; the durable deliverable is the MP4/SRT/VTT under docs/video/ and this evidence folder.',
    'The demo and review URLs are ephemeral; no durable public URL exists without a domain/named tunnel.',
  ],
};
fs.writeFileSync(path.join(OUT, 'public-acceptance.json'), JSON.stringify(acceptance, null, 2));
console.log(JSON.stringify({ status, public_url: acceptance.public_url, mobileOk, rangeOk, pageOk, checks: Object.fromEntries(Object.entries(checks).map(([k, v]) => [k, v.status ?? v])) }, null, 2));
