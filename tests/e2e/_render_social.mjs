import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const OUT = path.join(ROOT, 'docs/social-preview');
const svg = fs.readFileSync(path.join(OUT, 'privatevault-cfo-social-preview.svg'), 'utf8');
const browser = await chromium.launch({ headless: true });
for (const [scale, suffix] of [[1, '1280x640'], [2, '2560x1280']]) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 640 }, deviceScaleFactor: scale });
  const page = await ctx.newPage();
  await page.setContent(`<!doctype html><html><head><style>html,body{margin:0;padding:0;background:#060c0a}svg{display:block}</style></head><body>${svg}</body></html>`, { waitUntil: 'load' });
  await page.screenshot({ path: path.join(OUT, `privatevault-cfo-social-preview-${suffix}.png`), animations: 'disabled' });
  await ctx.close();
}
await browser.close();
