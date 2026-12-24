import { chromium } from '@playwright/test';
const BASE='http://127.0.0.1:28000';
const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ viewport:{width:1920,height:1080}, storageState:'/tmp/pvcfo-video-state.json', locale:'en-GB' });
const page = await ctx.newPage();
// scenario
let t=Date.now();
await page.goto(BASE + '/#/scenario', {waitUntil:'domcontentloaded'});
await page.getByRole('heading', {level:1, name:/Stress-test the plan/i}).waitFor({timeout:30000});
console.log('scenario heading ms', Date.now()-t);
t=Date.now();
await page.getByRole('button', {name:/Load golden preset/i}).click();
await page.getByRole('button', {name:/Run stress test/i}).click();
await page.getByText('All metrics side by side').waitFor({timeout:30000});
await page.getByText('Cash stays positive through the horizon').waitFor({timeout:30000});
console.log('scenario result ms', Date.now()-t);
await page.screenshot({path:'/tmp/scenario-top-1920.png'});
// scroll positions
console.log('scenario boxes', await page.evaluate(() => {
  const box = (s) => { const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect(); return {y:Math.round(r.y+window.scrollY), h:Math.round(r.height)}; };
  return {results: box('.scenario-results'), form: box('.scenario-form, .scenario-inputs, form'), h1: box('h1')};
}));
// benchmarks
t=Date.now();
await page.goto(BASE + '/#/benchmarks', {waitUntil:'domcontentloaded'});
await page.getByRole('heading', {level:1, name:/Benchmark & Security Lab/i}).waitFor({timeout:30000});
console.log('bench heading ms', Date.now()-t);
t=Date.now();
await page.locator('.bench-table tbody tr').first().waitFor({timeout:30000});
console.log('bench table ms', Date.now()-t);
t=Date.now();
await page.locator('.controls-table tbody tr').first().waitFor({timeout:30000});
console.log('controls table ms after bench', Date.now()-t);
console.log('bench boxes', await page.evaluate(() => {
  const box = (s) => { const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect(); return {y:Math.round(r.y+window.scrollY), h:Math.round(r.height)}; };
  return {benchTable: box('.bench-table'), controlsTable: box('.controls-table'), panels: Array.from(document.querySelectorAll('.benchmark-screen .panel')).map(e=>{const r=e.getBoundingClientRect();return {y:Math.round(r.y+window.scrollY),h:Math.round(r.height)}}), scrollH: document.documentElement.scrollHeight};
}));
await page.screenshot({path:'/tmp/bench-top-1920.png'});
await browser.close();
