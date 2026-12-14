// Optional desktop check using an already installed Chromium and Node built-ins.
import {spawn,execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=resolve(fileURLToPath(new URL('../..',import.meta.url)));
const run=process.env.INFERENCE_LAB_BROWSER_RUN||'browser';
if(!/^[a-z0-9-]+$/.test(run))throw new Error('Invalid browser run identifier');
const evidence=resolve(root,'.runtime-lab/evidence/s3d2b4',run);
await mkdir(evidence,{recursive:false});
const chrome=process.env.INFERENCE_LAB_CHROME||'/home/ian/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
const browser=spawn(chrome,['--no-sandbox','--disable-gpu','--no-first-run','--remote-debugging-port=0','--remote-debugging-address=127.0.0.1',`--user-data-dir=${evidence}/profile`,'http://127.0.0.1:8090'],{detached:true,stdio:['ignore','ignore','pipe']});
let stderr='';browser.stderr.on('data',data=>{stderr+=data;});
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(test,timeout=30000){const deadline=Date.now()+timeout;while(Date.now()<deadline){const value=await test();if(value)return value;await pause(100);}throw new Error('Browser condition timed out');}
let ws;
try{
 const address=await until(()=>stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/)?.[1],10000);
 const endpoint=new URL(address);const targets=await (await fetch(`http://${endpoint.host}/json/list`)).json();const target=targets.find(x=>x.type==='page');
 ws=new WebSocket(target.webSocketDebuggerUrl);await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
 let sequence=0;const pending=new Map();const errors=[];
 ws.addEventListener('message',event=>{const data=JSON.parse(event.data);if(data.method==='Runtime.exceptionThrown')errors.push(data.params);if(data.id&&pending.has(data.id)){const {resolve,reject}=pending.get(data.id);pending.delete(data.id);data.error?reject(new Error(data.error.message)):resolve(data.result);}});
 const command=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
 const evaluate=async expression=>{const data=await command('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(data.exceptionDetails)throw new Error(JSON.stringify(data.exceptionDetails));return data.result.value;};
 const transportRequests=new Map(), transportSamples=[];
 ws.addEventListener('message',event=>{const data=JSON.parse(event.data),p=data.params;if(data.method==='Network.requestWillBeSent'&&p.request.url.includes('/api/live/frame/'))transportRequests.set(p.requestId,p.timestamp);if(data.method==='Network.loadingFinished'&&transportRequests.has(p.requestId)){transportSamples.push({ms:(p.timestamp-transportRequests.get(p.requestId))*1000,bytes:p.encodedDataLength});transportRequests.delete(p.requestId);}});
 await command('Network.enable');await command('Runtime.enable');await command('Page.enable');await command('Emulation.setDeviceMetricsOverride',{width:1500,height:1100,deviceScaleFactor:1,mobile:false});
 await until(()=>evaluate('document.querySelector("#state")?.textContent === "Ready"'));

 const E=expression=>evaluate(expression);
 const live=()=>E('fetch("/api/live/status").then(r=>r.json())');
 const choose=async(id,value)=>E(`document.getElementById(${JSON.stringify(id)}).value=${JSON.stringify(value)};document.getElementById(${JSON.stringify(id)}).dispatchEvent(new Event('change'))`);
 await E('document.getElementById("live-tab").click();document.getElementById("live-backend").value="coral";document.getElementById("live-start").click()');
 await until(async()=>{const d=await live();return d.processed_frames>10;},45000);
 await until(()=>E('window.labPreviewStats.fps>10'));
 const commandFile=promisify(execFile);
 const resources=async()=>{const code=`import json,sys,time;sys.path.insert(0,'inference-lab');from measure_pipeline import process,descendants;from pathlib import Path;server=int(Path('.runtime-lab/inference-lab/server.pid').read_text());pids=descendants(server)|descendants(${browser.pid});print(json.dumps(dict(at=time.monotonic(),server_pid=server,processes=[p for pid in sorted(pids) if (p:=process(pid))])))`;const r=await commandFile('python3',['-B','-c',code],{cwd:root});return JSON.parse(r.stdout);};
 const rates=[];
 for(const fps of [5,10,15,25]){await choose('preview-fps',String(fps));const resourceBefore=await resources();await pause(7000);const resourceAfter=await resources();const stats=await E('({...window.labPreviewStats})');rates.push({target:fps,...stats,resourceBefore,resourceAfter});if(stats.fps<fps*.8||stats.fps>fps*1.15)throw Error('Independent preview rate outside tolerance '+JSON.stringify(stats));}
 await choose('preview-fps','15');
 const before=await E('window.labPreviewStats.displayed');
 await E('document.getElementById("classes-clear").click();document.getElementById("live-apply").click()');
 await until(async()=>{const d=await live();return d.result?.settings.classes?.length===0&&d.result.detection_count===0;});
 await pause(800);if(await E('document.querySelectorAll("#live-overlay rect:not(.region)").length')!==0)throw Error('Empty result did not clear overlay');
 await pause(2000);if(await E('window.labPreviewStats.displayed')-before<20)throw Error('Preview stopped with no detections');
 await E('for(const o of document.getElementById("live-classes").options)o.selected=o.value==="15";document.getElementById("live-fps").value="10";document.getElementById("live-apply").click()');
 await until(async()=>{const d=await live();return d.result?.settings.fps===10;});await pause(4000);
 const ten=await live();if(ten.recent_detection_fps<6)throw Error('Detection FPS did not increase');
 await choose('preview-mode','inference');
 await until(()=>E('document.getElementById("live-image").dataset.frameId===document.getElementById("live-image").dataset.detectionFrameId&&document.querySelector("#live-state").textContent.includes("exact frame")'));
 const exact=await E('({...window.labPreviewStats})');
 await choose('preview-mode','live');await pause(1000);
 const first=await live();
 await command('Network.emulateNetworkConditions',{offline:false,latency:200,downloadThroughput:30000,uploadThroughput:30000});
 await pause(5500);await command('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});
 const after=await live();if(after.processed_frames-first.processed_frames<35)throw Error('Slow browser interfered with inference');
 await pause(2000);
 await E('document.getElementById("live-stop").click()');await until(async()=>!(await live()).active);
 if(errors.length)throw Error('JavaScript exception');
 await writeFile(resolve(evidence,'results.json'),JSON.stringify({passed:true,rates,emptyPreviewContinued:true,exact,tenDetectionRate:ten.recent_detection_fps,slowBrowserDidNotBlockInference:true,errors},null,2));
 console.log('Independent rates, empty clearing, exact mode, 10 FPS detection and slow client passed');
}finally{
 await writeFile(resolve(evidence,'chromium.stderr'),stderr);
 if(ws)ws.close();
 try{process.kill(-browser.pid,'SIGTERM');}catch{}
 await Promise.race([new Promise(resolve=>browser.once('exit',resolve)),pause(3000)]);
 try{process.kill(-browser.pid,'SIGKILL');}catch{}
}
