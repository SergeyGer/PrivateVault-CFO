#!/usr/bin/env python3
"""Assemble the rc.4 60-second video from rc.4 UI footage and stills.

Inputs (all produced from the rc.4 isolated demo):
  * raw Playwright WebM + recording timeline from tests/e2e/rc4-video.mjs
  * rc.4 stills in docs/video (opener/end cards, benchmark report, controls)
  * the English voiceover master and SRT built from the documented script

The edit trims the raw recording at the magenta pre-roll marker and uses the
same scene timing / freeze-frame bridge approach as rc.3. It never adds
burned-in subtitles. Outputs the final 60 s H.264/AAC MP4 with an embedded
mov_text caption track and a machine-readable final timeline.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import subprocess
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
FPS = 30
SCENE = {
    "overview": 0.0,
    "documents": 9.5,
    "privacyAllowed": 17.0,
    "privacyBlocked": 26.5,
    "audit": 31.0,
    "scenario": 35.0,
    "benchmarks": 40.5,
    "end": 49.5,
}
# Freeze-frame bridge at scene start, using the already-loaded frame `delay_s`
# into the scene, then resume motion from that frame. Mirrors the rc.3 edit.
BRIDGES = {
    "documents": 2.5,
    "privacyAllowed": 5.0,
    "privacyBlocked": 1.0,
    "audit": 0.5,
}


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd[:10]), "..." if len(cmd) > 10 else "")
    return subprocess.run(cmd, check=True, **kwargs)


def ffprobe(path: pathlib.Path, entries: str, stream: bool = False) -> dict:
    cmd = ["ffprobe", "-v", "error", "-of", "json"]
    if stream:
        cmd += ["-show_entries", f"stream={entries}"]
    else:
        cmd += ["-show_entries", f"format={entries}"]
    out = subprocess.check_output(cmd + [str(path)])
    return json.loads(out)


def detect_marker_removal(raw: pathlib.Path, scan_s: float = 20.0) -> tuple[float, int]:
    """Return the first raw-video time after the magenta pre-roll marker."""
    out = subprocess.check_output(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(raw),
            "-t",
            str(scan_s),
            "-vf",
            "fps=10,crop=40:40:10:10,scale=1:1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
    )
    frames = np.frombuffer(out, dtype=np.uint8).reshape(-1, 3)
    magenta = (frames[:, 0] > 200) & (frames[:, 1] < 80) & (frames[:, 2] > 200)
    indices = np.flatnonzero(magenta)
    if len(indices) == 0:
        raise SystemExit("marker not found in raw recording")
    last = int(indices.max())
    # First frame after the last magenta sample, in 10 fps sampling.
    return (last + 1) / 10.0, last


def still_clip(image: pathlib.Path, duration: float, out: pathlib.Path, zoom: bool = True) -> None:
    vf = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,"
    if zoom:
        vf += (
            "zoompan=z='min(zoom+0.00022,1.035)':"
            "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1920x1080:fps=30,"
        )
    vf += "format=yuv420p"
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-i",
            str(image),
            "-t",
            f"{duration:.3f}",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-r",
            str(FPS),
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out),
        ]
    )


def motion_clip(raw: pathlib.Path, start: float, duration: float, out: pathlib.Path) -> None:
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(raw),
            "-vf",
            f"fps={FPS},scale=1920:1080,format=yuv420p",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-r",
            str(FPS),
            "-frames:v",
            str(int(round(duration * FPS))),
            "-pix_fmt",
            "yuv420p",
            str(out),
        ]
    )


def extract_frame(raw: pathlib.Path, at: float, out: pathlib.Path) -> None:
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{at:.3f}",
            "-i",
            str(raw),
            "-frames:v",
            "1",
            str(out),
        ]
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="/tmp/pvcfo-video-rc4/ui.webm")
    ap.add_argument("--timeline", default="/tmp/pvcfo-video-rc4-timeline.json")
    ap.add_argument("--audio", default="/tmp/pvcfo-video-rc4/voiceover-60s.m4a")
    ap.add_argument("--srt", default="/tmp/pvcfo-video-rc4/privatevault-cfo-60s.srt")
    ap.add_argument("--video-dir", default=str(ROOT / "docs/video"))
    ap.add_argument("--out", default=str(ROOT / "docs/video/privatevault-cfo-60s.mp4"))
    ap.add_argument("--work", default="/tmp/pvcfo-video-rc4/edit")
    ap.add_argument("--timeline-out", default="")
    ap.add_argument("--comment", default="")
    args = ap.parse_args()

    raw = pathlib.Path(args.raw)
    video_dir = pathlib.Path(args.video_dir)
    out = pathlib.Path(args.out)
    work = pathlib.Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    clips = work / "clips"
    clips.mkdir(exist_ok=True)
    frames = work / "stills"
    frames.mkdir(exist_ok=True)
    if not raw.is_file():
        raise SystemExit(f"raw recording not found: {raw}")

    marker_time, marker_sample = detect_marker_removal(raw)
    t0 = marker_time
    print(f"marker removed at raw {t0:.2f}s (last magenta sample index {marker_sample})")

    segments: list[dict] = []
    files: list[pathlib.Path] = []

    def add(
        name: str, duration: float, file_path: pathlib.Path, kind: str, source: str, note: str = ""
    ) -> None:
        segments.append(
            {
                "order": len(segments) + 1,
                "name": name,
                "duration_s": round(duration, 3),
                "kind": kind,
                "source": source,
                "note": note,
            }
        )
        files.append(file_path)

    # 0:00-0:05 problem opener
    opener = video_dir / "opener-1920x1080.png"
    f = clips / "00-opener.mp4"
    still_clip(opener, 5.0, f)
    add(
        "opener",
        5.0,
        f,
        "generated card",
        "docs/video/opener-1920x1080.png",
        "five-second problem statement, generated from the repository SVG",
    )

    # UI scenes
    def scene_window(start_key: str, end_key: str) -> tuple[float, float]:
        return SCENE[start_key], SCENE[end_key] - SCENE[start_key]

    # overview: continuous motion
    s, d = scene_window("overview", "documents")
    f = clips / "01-overview.mp4"
    motion_clip(raw, t0 + s, d, f)
    add("overview", d, f, "motion", f"raw WebM {t0 + s:.2f}-{t0 + s + d:.2f}s", "overview, real demo UI")

    # documents: freeze bridge + motion
    s, d = scene_window("documents", "privacyAllowed")
    bridge = BRIDGES["documents"]
    still = frames / "documents.png"
    extract_frame(raw, t0 + s + bridge, still)
    f = clips / "02-documents-still.mp4"
    still_clip(still, bridge, f, zoom=False)
    add(
        "documents still",
        bridge,
        f,
        "freeze-frame",
        f"raw frame at {t0 + s + bridge:.2f}s",
        "loaded documents frame bridging the route transition",
    )
    f = clips / "03-documents-motion.mp4"
    motion_clip(raw, t0 + s + bridge, d - bridge, f)
    add(
        "documents motion",
        d - bridge,
        f,
        "motion",
        f"raw WebM {t0 + s + bridge:.2f}-{t0 + s + d:.2f}s",
        "statement detail, reconciliation and extracted rows",
    )

    # privacy allowed: freeze bridge + motion
    s, d = scene_window("privacyAllowed", "privacyBlocked")
    bridge = BRIDGES["privacyAllowed"]
    still = frames / "privacy-allowed.png"
    extract_frame(raw, t0 + s + bridge, still)
    f = clips / "04-privacy-allowed-still.mp4"
    still_clip(still, bridge, f, zoom=False)
    add(
        "privacy allowed still",
        bridge,
        f,
        "freeze-frame",
        f"raw frame at {t0 + s + bridge:.2f}s",
        "loaded privacy capture frame bridging the route transition",
    )
    f = clips / "05-privacy-allowed-motion.mp4"
    motion_clip(raw, t0 + s + bridge, d - bridge, f)
    add(
        "privacy allowed motion",
        d - bridge,
        f,
        "motion",
        f"raw WebM {t0 + s + bridge:.2f}-{t0 + s + d:.2f}s",
        "allowed mock/replay decision and typed outbound body",
    )

    # privacy blocked: freeze bridge + motion
    s, d = scene_window("privacyBlocked", "audit")
    bridge = BRIDGES["privacyBlocked"]
    still = frames / "privacy-blocked.png"
    extract_frame(raw, t0 + s + bridge, still)
    f = clips / "06-blocked-still.mp4"
    still_clip(still, bridge, f, zoom=False)
    add("blocked still", bridge, f, "freeze-frame", f"raw frame at {t0 + s + bridge:.2f}s", "")
    f = clips / "07-blocked-motion.mp4"
    motion_clip(raw, t0 + s + bridge, d - bridge, f)
    add(
        "blocked motion",
        d - bridge,
        f,
        "motion",
        f"raw WebM {t0 + s + bridge:.2f}-{t0 + s + d:.2f}s",
        "FORBIDDEN_FIELD blocked decision",
    )

    # audit still + audit/scenario motion
    s, d = scene_window("audit", "benchmarks")
    bridge = BRIDGES["audit"]
    still = frames / "audit.png"
    extract_frame(raw, t0 + s + bridge, still)
    f = clips / "08-audit-still.mp4"
    still_clip(still, bridge, f, zoom=False)
    add("audit still", bridge, f, "freeze-frame", f"raw frame at {t0 + s + bridge:.2f}s", "")
    f = clips / "09-audit-scenario-motion.mp4"
    motion_clip(raw, t0 + s + bridge, d - bridge, f)
    add(
        "audit + scenario motion",
        d - bridge,
        f,
        "motion",
        f"raw WebM {t0 + s + bridge:.2f}-{t0 + s + d:.2f}s",
        "audit correlation trace then local Scenario Lab stress run",
    )

    # benchmark and controls real-UI stills (slow zoom)
    bench = video_dir / "benchmark-report-1920x1080.png"
    ctrl = video_dir / "security-controls-1920x1080.png"
    f = clips / "10-benchmark-still.mp4"
    still_clip(bench, 4.5, f)
    add(
        "benchmark report still",
        4.5,
        f,
        "real-UI still",
        "docs/video/benchmark-report-1920x1080.png",
        "mock/replay labels and LIVE: BLOCKED",
    )
    f = clips / "11-controls-still.mp4"
    still_clip(ctrl, 4.5, f)
    add(
        "negative controls still",
        4.5,
        f,
        "real-UI still",
        "docs/video/security-controls-1920x1080.png",
        "ST-01–ST-16 stored controls",
    )

    # end card
    end = video_dir / "end-card-1920x1080.png"
    f = clips / "12-end-card.mp4"
    still_clip(end, 5.5, f)
    add(
        "end card",
        5.5,
        f,
        "generated card",
        "docs/video/end-card-1920x1080.png",
        "final five seconds show the verified repository URL",
    )

    total = sum(s["duration_s"] for s in segments)
    if abs(total - 60.0) > 0.01:
        raise SystemExit(f"segment durations sum to {total}, expected 60.0")

    concat_txt = work / "concat.txt"
    concat_txt.write_text("".join(f"file '{p}'\n" for p in files), encoding="utf-8")
    silent = work / "silent.mp4"
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c",
            "copy",
            str(silent),
        ]
    )

    srt = pathlib.Path(args.srt)
    vtt = video_dir / "privatevault-cfo-60s.vtt"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(srt), "-c:s", "webvtt", str(vtt)])
    srt_target = video_dir / "privatevault-cfo-60s.srt"
    srt_target.write_text(srt.read_text(encoding="utf-8"), encoding="utf-8")

    now = dt.datetime.now(dt.UTC).isoformat()
    comment = args.comment or (
        "Recorded from the v1.0.0-rc.4 release-candidate synthetic mock/replay demo build "
        "(API 1.0.0rc4); see docs/video-script.md."
    )
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(silent),
            "-i",
            args.audio,
            "-i",
            str(srt_target),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-map",
            "2:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:s",
            "mov_text",
            "-metadata:s:s:0",
            "language=eng",
            "-metadata",
            "title=PrivateVault CFO — 60-second product demo",
            "-metadata",
            f"comment={comment}",
            "-t",
            "60",
            "-movflags",
            "+faststart",
            str(out),
        ]
    )

    duration = float(ffprobe(out, "duration")["format"]["duration"])
    streams = ffprobe(
        out, "index,codec_type,codec_name,width,height,r_frame_rate,channels,sample_rate", stream=True
    )["streams"]
    final = {
        "generated_at": now,
        "target_release": "v1.0.0-rc.4",
        "marker_removal_raw_s": round(t0, 3),
        "segments": segments,
        "segment_total_s": round(total, 3),
        "video": {
            "path": "docs/video/privatevault-cfo-60s.mp4",
            "duration_s": duration,
            "size_bytes": out.stat().st_size,
            "streams": streams,
        },
        "voiceover": {
            "master": args.audio,
            "captions_srt": "docs/video/privatevault-cfo-60s.srt",
            "captions_vtt": "docs/video/privatevault-cfo-60s.vtt",
            "embedded_subtitle_codec": "mov_text",
        },
        "notes": [
            "The raw WebM remains outside the repository; this timeline and recording-timeline.json are retained.",
            "First 5 s: problem opener. Final 5 s: end card with the repository URL.",
            "No burned-in subtitles: captions are a sidecar SRT/VTT and an embedded mov_text track.",
            "All UI footage is from the rc.4 isolated synthetic demo (mock/replay, demo mode).",
        ],
    }
    timeline_out = pathlib.Path(args.timeline_out) if args.timeline_out else work / "final-timeline.json"
    timeline_out.write_text(json.dumps(final, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"out": str(out), "duration": duration, "segments": len(segments), "timeline": str(timeline_out)},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
