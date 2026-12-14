// Read-only real Chromium preview/resource probe. No browser dependencies.
import {spawn} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const root=process.cwd(),run=process.env.LAB_PROBE_RUN;
if(!run||!/^[a-z0-9-]+$/.test(run))throw Error('Set a fresh LAB_PROBE_RUN');
const out=resolve(root,'.runtime-lab/evidence/s3d2b4',run);await mkdir(out);
const duration=Number(process.env.LAB_PROBE_SECONDS||120);
const chrome=process.env.INFERENCE_LAB_CHROME||'/home/ian/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
const browser=spawn(chrome,['--no-sandbox','--disable-gpu','--no-first-run','--remote-debugging-port=0',`--user-data-dir=${out}/profile`,'http://127.0.0.1:8090'],{detached:true,stdio:['ignore','ignore','pipe']});
let stderr='',ws;browser.stderr.on('data',b=>stderr+=b);
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn,seconds=30){const end=Date.now()+seconds*1000;while(Date.now()<end){const r=await fn();if(r)return r;await pause(100);}throw Error('Probe timeout');}
try{
 const address=await until(()=>stderr.match(/DevTools listening on (ws:\/\/\S+)/)?.[1]);const targets=await(await fetch(`http://${new URL(address).host}/json/list`)).json();
 ws=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);await new Promise(r=>ws.addEventListener('open',r,{once:true}));
 let seq=0;const pending=new Map(),errors=[],network=[],requests=new Map();
 ws.addEventListener('message',e=>{const d=JSON.parse(e.data),p=d.params;if(d.id){const v=pending.get(d.id);pending.delete(d.id);d.error?v.reject(Error(d.error.message)):v.resolve(d.result);}if(d.method==='Runtime.exceptionThrown')errors.push(p);if(d.method==='Network.requestWillBeSent'&&/\/api\/live\/(frame\/|preview)/.test(p.request.url))requests.set(p.requestId,p.timestamp);if(d.method==='Network.loadingFinished'&&requests.has(p.requestId)){network.push({at:p.timestamp,ms:(p.timestamp-requests.get(p.requestId))*1000,bytes:p.encodedDataLength});if(network.length>3000)network.shift();requests.delete(p.requestId);}});
 const command=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
 const evaluate=async expression=>{const d=await command('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(d.exceptionDetails)throw Error(JSON.stringify(d.exceptionDetails));return d.result.value;};
 await command('Runtime.enable');await command('Network.enable');await command('Performance.enable');await command('Page.enable');
 await command('Emulation.setDeviceMetricsOverride',{width:1400,height:1100,deviceScaleFactor:1,mobile:false});
 const url=process.env.LAB_WEBRTC_URL||'http://172.20.0.4:8889/birdtest?autoplay=true&muted=true';
 await command('Page.navigate',{url});
 const samples=[],start=Date.now();
 while(Date.now()-start<30000){const value=await evaluate('({body:document.body?.innerText,video:Array.from(document.querySelectorAll("video")).map(v=>({width:v.videoWidth,height:v.videoHeight,ready:v.readyState,time:v.currentTime,quality:v.getVideoPlaybackQuality?.()}))})');samples.push(value);await pause(1000);}
 const shot=await command('Page.captureScreenshot',{format:'png'});await writeFile(resolve(out,'webrtc.png'),Buffer.from(shot.data,'base64'));
 await writeFile(resolve(out,'webrtc.json'),JSON.stringify({url,samples,errors},null,2));console.log(JSON.stringify(samples.at(-1)));

}finally{await writeFile(resolve(out,'chromium.stderr'),stderr);ws?.close();try{process.kill(-browser.pid,'SIGTERM');}catch{}await pause(1000);try{process.kill(-browser.pid,'SIGKILL');}catch{}}
