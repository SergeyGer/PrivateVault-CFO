import { chromium } from '@playwright/test';
import fs from 'node:fs';
const svg = fs.readFileSync('/root/projects/PrivateVault-CFO/docs/social-preview/privatevault-cfo-social-preview.svg', 'utf8');
const browser = await chromium.launch({ headless: true });
for (const [scale, suffix] of [[1, '1280x640'], [2, '2560x1280']]) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 640 }, deviceScaleFactor: scale });
  const page = await ctx.newPage();
  await page.setContent(`<!doctype html><html><head><style>html,body{margin:0;padding:0;background:#060c0a}svg{display:block}</style></head><body>${svg}</body></html>`, { waitUntil: 'load' });
  await page.screenshot({ path: `/root/projects/PrivateVault-CFO/docs/social-preview/privatevault-cfo-social-preview-${suffix}.png`, animations: 'disabled' });
  await ctx.close();
}
await browser.close();
