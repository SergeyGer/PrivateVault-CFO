import { chromium } from '@playwright/test';
import fs from 'node:fs';
const URL=process.env.RC3_VIDEO_URL;
if (!URL) { console.error('RC3_VIDEO_URL is required (set it to the reviewed review-page or local server URL)'); process.exit(2); }
const OUT='/tmp/pvcfo-video';
const browser=await chromium.launch({headless:true});
const ctx=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true,locale:'en-GB'});
const page=await ctx.newPage();
const errors=[];
page.on('pageerror',(e)=>errors.push('pageerror: '+e.message));
page.on('console',(msg)=>{ if(msg.type()==='error') errors.push('console: '+msg.text()); });
const started=new Date().toISOString();
const response=await page.goto(URL,{waitUntil:'domcontentloaded',timeout:60000});
await page.locator('video').waitFor({state:'attached',timeout:30000});
await page.waitForTimeout(2500);
const info=await page.evaluate(async () => {
  const v=document.querySelector('video');
  const src=v?.querySelector('source')?.getAttribute('src') ?? null;
  const track=v?.querySelector('track')?.getAttribute('src') ?? null;
  const canPlay=v?.canPlayType('video/mp4; codecs="avc1.42E01E, mp4a.40.2"');
  const before={readyState:v?.readyState, networkState:v?.networkState, duration:v?.duration, videoWidth:v?.videoWidth, videoHeight:v?.videoHeight, error:v?.error?.code ?? null, src, track, canPlay};
  let play=null;
  if (v) {
    v.muted=true;
    try {
      await v.play();
      await new Promise((r)=>setTimeout(r,2500));
      play={currentTime:v.currentTime, paused:v.paused, readyState:v.readyState, networkState:v.networkState, error:v.error?.code ?? null};
    } catch (e) {
      play={error:String(e)};
    }
  }
  return {before, play, title:document.title, h1:document.querySelector('h1')?.innerText, bodyText:document.body.innerText.slice(0,600)};
});
await page.screenshot({path:OUT+'/public-video-mobile.png',fullPage:false});
const result={checked_at:new Date().toISOString(),started_at:started,url:URL,http_status:response?.status(),viewport:'390x844@2x',mobile:true,info,page_errors:errors};
fs.writeFileSync(OUT+'/public-video-mobile.json',JSON.stringify(result,null,2));
console.log(JSON.stringify(result,null,2));
await browser.close();
