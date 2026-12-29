import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { once } from 'node:events';

const options = {};
for (let i = 2; i < process.argv.length; i += 2) {
  if (!process.argv[i].startsWith('--') || process.argv[i + 1] === undefined) throw new Error('Arguments must be --name value pairs');
  options[process.argv[i].slice(2)] = process.argv[i + 1];
}
for (const key of ['url', 'duration-sec', 'fps', 'cues-json', 'output-mp4', 'telemetry-json']) {
  if (!options[key]) throw new Error(`Missing --${key}`);
}
const runtime = process.env.SMARTCOURSE_M3_RUNTIME;
if (!runtime) throw new Error('SMARTCOURSE_M3_RUNTIME must name the persistent M3 runtime');
for (const name of ['TMPDIR', 'TEMP', 'TMP', 'PLAYWRIGHT_BROWSERS_PATH', 'npm_config_cache']) {
  if (!process.env[name] || !path.resolve(process.env[name]).startsWith(path.resolve(runtime) + '/')) {
    throw new Error(`${name} must be explicitly set inside the persistent M3 runtime`);
  }
}
const require = createRequire(path.join(runtime, 'node', 'package.json'));
const {chromium} = require('playwright');
let utilsBundle;
try {
  utilsBundle = require(path.join(runtime, 'node/node_modules/playwright/lib/utilsBundle.js'));
} catch {
  utilsBundle = require(path.join(runtime, 'node/node_modules/playwright-core/lib/utilsBundle.js'));
}
const {PNG} = utilsBundle;
const duration = Number(options['duration-sec']), fps = Number(options.fps);
if (fps !== 30 || !Number.isFinite(duration) || duration <= 0) throw new Error('M3 uses a positive duration and CFR 30fps');
const frameCount = Math.round(duration * fps), intervalMs = 1000 / fps;
const cues = JSON.parse(fs.readFileSync(options['cues-json'], 'utf8')).map(cue => ({...cue, frame: Math.round(Number(cue.timeSec) * fps)}));
for (const cue of cues) {
  if (!cue.cueId || !Number.isFinite(cue.timeSec) || cue.frame < 0 || cue.frame >= frameCount) throw new Error('Invalid cue or cue outside the recorded frame range');
}
const output = path.resolve(options['output-mp4']), telemetryPath = path.resolve(options['telemetry-json']);
fs.mkdirSync(path.dirname(output), {recursive:true});
fs.mkdirSync(path.dirname(telemetryPath), {recursive:true});
const ffmpeg = process.env.SMARTCOURSE_FFMPEG, executablePath = process.env.SMARTCOURSE_CHROMIUM;
if (!ffmpeg || !fs.existsSync(ffmpeg) || !executablePath || !fs.existsSync(executablePath)) throw new Error('Explicit FFmpeg and Chromium executables are required');
const telemetry = {status:'RECORDING',method:'CDP HeadlessExperimental.beginFrame',fps,width:1920,height:1080,
  expectedFrames:frameCount,intervalMs,frames:[],cues:[],browserExecutable:executablePath};
let browser, encoder, encoderCompletion, encoderInputError;
const profile = fs.mkdtempSync(path.join(runtime, 'tmp', 'chromium-profile-'));
try {
  browser = await chromium.launchPersistentContext(profile, {executablePath,headless:true,
    viewport:{width:1920,height:1080},deviceScaleFactor:1,locale:'zh-CN',timezoneId:'UTC',reducedMotion:'no-preference',
    args:['--no-sandbox','--headless=new','--hide-scrollbars','--enable-webgl','--enable-begin-frame-control',
      '--run-all-compositor-stages-before-draw','--disable-threaded-animation','--disable-threaded-scrolling',
      '--disable-checker-imaging','--disable-new-content-rendering-timeout','--disable-background-timer-throttling',
      '--disable-features=PaintHolding','--font-render-hinting=none','--force-color-profile=srgb',
      `--disk-cache-dir=${runtime}/cache/chromium`,`--crash-dumps-dir=${runtime}/logs/crashes`]});
  const page = browser.pages()[0];
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  page.on('requestfailed', request => errors.push(`${request.url()}: ${request.failure()?.errorText}`));
  await page.addInitScript({path:path.join(path.dirname(fileURLToPath(import.meta.url)), 'virtual_clock_preload.js')});
  await page.goto(options.url, {waitUntil:'networkidle',timeout:60000});
  await page.waitForFunction(() => window.__SC_READY === true, undefined, {timeout:60000,polling:100});
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.all([...document.images].map(image => image.decode()));
    await Promise.all([...document.querySelectorAll('video')].map(video => new Promise((resolve,reject) => {
      if (video.readyState >= 2) return resolve();
      video.addEventListener('loadeddata',resolve,{once:true});
      video.addEventListener('error',() => reject(new Error('Video resource failed')),{once:true});
    })));
  });
  if (errors.length) throw new Error(errors.join('\n'));
  telemetry.fonts = await page.evaluate(() => ({status:document.fonts.status, cjk:document.fonts.check('32px "SmartCourse CJK"'),
    faces:[...document.fonts].map(font => ({family:font.family,status:font.status}))}));
  const cdp = await browser.newCDPSession(page);
  await cdp.send('Performance.enable');
  const metrics = await cdp.send('Performance.getMetrics');
  const originMs = metrics.metrics.find(metric => metric.name === 'Timestamp').value * 1000;
  const log = fs.openSync(output + '.ffmpeg.log', 'w');
  const command = ['-y','-f','image2pipe','-framerate','30','-i','pipe:0','-an','-c:v','libx264','-preset','medium',
    '-threads','4','-pix_fmt','yuv420p','-r','30','-vsync','cfr','-crf','18','-movflags','+faststart',output];
  telemetry.ffmpegCommand = [ffmpeg,...command];
  encoder = spawn(ffmpeg, command, {env:{...process.env},stdio:['pipe','ignore',log]});
  encoder.stdin.on('error', error => { encoderInputError = error; });
  fs.closeSync(log);
  encoderCompletion = new Promise(resolve => {
    encoder.on('error',error => resolve({error}));
    encoder.on('close',(code,signal) => resolve({code,signal}));
  });
  let previous;
  for (let frame = 0; frame < frameCount; frame++) {
    const timeMs = frame * intervalMs;
    const frameCues = cues.filter(cue => cue.frame === frame);
    await page.evaluate(async ({timeMs,frameCues}) => {
      window.__SC_NEXT_FRAME_MS = timeMs;
      for (const cue of frameCues) window.__SC_DISPATCH_CUE(cue.cueId,cue.payload || {});
      await window.__SC_STEP_TO(timeMs);
    }, {timeMs,frameCues});
    const result = await cdp.send('HeadlessExperimental.beginFrame', {
      frameTimeTicks:originMs + timeMs,interval:intervalMs,screenshot:{format:'png'}});
    if (!result.screenshotData) throw new Error(`beginFrame did not return PNG pixels for frame ${frame}`);
    const png = Buffer.from(result.screenshotData,'base64'), decoded = PNG.sync.read(png);
    if (decoded.width !== 1920 || decoded.height !== 1080) throw new Error('Unexpected screenshot dimensions');
    let mad = null;
    if (previous) {
      let sum = 0;
      for (let i = 0; i < decoded.data.length; i += 4) {
        sum += Math.abs(decoded.data[i]-previous[i]) + Math.abs(decoded.data[i+1]-previous[i+1]) + Math.abs(decoded.data[i+2]-previous[i+2]);
      }
      mad = sum / (1920 * 1080 * 3);
    }
    previous = decoded.data;
    telemetry.frames.push({frame,timeMs,mad,hasDamage:result.hasDamage});
    for (const cue of frameCues) telemetry.cues.push({...cue,actualFrame:frame,timeMs});
    if (encoderInputError) throw encoderInputError;
    if (encoder.stdin.destroyed) throw new Error('FFmpeg input closed before all frames were delivered');
    if (!encoder.stdin.write(png)) await Promise.race([once(encoder.stdin,'drain'),encoderCompletion.then(() => {throw new Error('FFmpeg closed during frame capture');})]);
    if (errors.length) throw new Error(errors.join('\n'));
    if (frame % 30 === 0) console.log(JSON.stringify({frame,total:frameCount}));
  }
  encoder.stdin.end();
  const exit = await encoderCompletion;
  if (encoderInputError) throw encoderInputError;
  if (exit.error || exit.code !== 0) throw new Error(`FFmpeg failed: ${JSON.stringify(exit)}; see ${output}.ffmpeg.log`);
  telemetry.pageCueLog = await page.evaluate(() => window.__SC_CUE_LOG);
  telemetry.status = 'CAPTURED';
  telemetry.frameCount = frameCount;
  const intervals = telemetry.frames.slice(1);
  telemetry.motionFractionAbove1 = intervals.filter(frame => frame.mad > 1).length / intervals.length;
  fs.writeFileSync(telemetryPath,JSON.stringify(telemetry,null,2));
  console.log(JSON.stringify({output,frames:frameCount,motionFractionAbove1:telemetry.motionFractionAbove1}));
} catch (error) {
  telemetry.status = 'FAILED'; telemetry.error = String(error.stack || error);
  fs.writeFileSync(telemetryPath + '.failed.json',JSON.stringify(telemetry,null,2));
  if (encoder && encoder.exitCode === null) { encoder.stdin.destroy(); encoder.kill('SIGTERM'); }
  if (encoderCompletion) console.error('FFmpeg termination:', JSON.stringify(await encoderCompletion));
  throw error;
} finally {
  if (browser) await browser.close();
  fs.rmSync(profile,{recursive:true});
}
