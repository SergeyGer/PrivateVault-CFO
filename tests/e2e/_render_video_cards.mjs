import { chromium } from '@playwright/test';
import fs from 'node:fs';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
for (const name of ['opener-1920x1080','end-card-1920x1080']) {
  const svg = fs.readFileSync(`/root/projects/PrivateVault-CFO/docs/video/${name}.svg`, 'utf8');
  await page.setContent(`<!doctype html><html><head><style>html,body{margin:0;padding:0;background:#060c0a}svg{display:block}</style></head><body>${svg}</body></html>`, { waitUntil: 'load' });
  await page.screenshot({ path: `/root/projects/PrivateVault-CFO/docs/video/${name}.png`, animations: 'disabled' });
  console.log('rendered', name);
}
await browser.close();
