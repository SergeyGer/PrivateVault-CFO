import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const OUT = path.join(ROOT, 'docs/video');
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
for (const name of ['opener-1920x1080','end-card-1920x1080']) {
  const svg = fs.readFileSync(path.join(OUT, `${name}.svg`), 'utf8');
  await page.setContent(`<!doctype html><html><head><style>html,body{margin:0;padding:0;background:#060c0a}svg{display:block}</style></head><body>${svg}</body></html>`, { waitUntil: 'load' });
  await page.screenshot({ path: path.join(OUT, `${name}.png`), animations: 'disabled' });
  console.log('rendered', name);
}
await browser.close();
