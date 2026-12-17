import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const runtime=process.env.SMARTCOURSE_M3_RUNTIME;
const require=createRequire(path.join(runtime,'node/package.json'));
const {chromium}=require('playwright');
const browser=await chromium.launch({executablePath:process.env.SMARTCOURSE_CHROMIUM,headless:true,
 args:['--no-sandbox','--headless=new','--enable-begin-frame-control','--run-all-compositor-stages-before-draw']});
try{
 const page=await browser.newPage({viewport:{width:1920,height:1080}});
 await page.addInitScript({path:path.join(path.dirname(fileURLToPath(import.meta.url)),'virtual_clock_preload.js')});
 await page.goto(process.argv[2],{waitUntil:'networkidle'});
 const result=await page.evaluate(async()=>{
  const log=[],start=Date.now();
  let count=0,raf=0;
  const cancelled=setTimeout(()=>{throw new Error('Cancelled timeout fired');},20);clearTimeout(cancelled);
  const cancelledRaf=requestAnimationFrame(()=>{throw new Error('Cancelled rAF fired');});cancelAnimationFrame(cancelledRaf);
  const id=setInterval(()=>{count++;if(count===4)clearInterval(id);},250);
  setTimeout(()=>{log.push(performance.now());setTimeout(()=>log.push(performance.now()),100);},100);
  requestAnimationFrame(()=>{raf++;});
  const box=document.createElement('div');document.body.append(box);
  const animation=box.animate([{transform:'translateX(0px)'},{transform:'translateX(200px)'}],{duration:2000,fill:'forwards'});
  const video=document.createElement('video');video.src='robot_15s.mp4';video.preload='auto';video.muted=true;document.body.append(video);
  await new Promise((resolve,reject)=>{video.addEventListener('loadeddata',resolve,{once:true});video.addEventListener('error',reject,{once:true});});
  let cues=0;window.addEventListener('smartcourse:cue',()=>cues++);
  const steps=[];
  steps.push(await window.__SC_STEP_TO(0));
  steps.push(await window.__SC_STEP_TO(1000/30));
  window.__SC_DISPATCH_CUE('clock_contract',{word:'test'});
  steps.push(await window.__SC_STEP_TO(1000));
  return {dateElapsed:Date.now()-start,performanceNow:performance.now(),timerTimes:log,intervalCount:count,
    rafCount:raf,cues,animationTime:animation.currentTime,videoTime:video.currentTime,steps};
 });
 fs.writeFileSync(process.argv[3],JSON.stringify(result,null,2));
}finally{await browser.close();}
