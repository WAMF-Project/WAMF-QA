// Optional desktop check using an already installed Chromium and Node built-ins.
import {spawn} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=resolve(fileURLToPath(new URL('../..',import.meta.url)));
const run=process.env.INFERENCE_LAB_BROWSER_RUN||'browser';
if(!/^[a-z0-9-]+$/.test(run))throw new Error('Invalid browser run identifier');
const evidence=resolve(root,'.runtime-lab/evidence/s3d2b3',run);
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
 const screenshot=async name=>{const shot=await command('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(resolve(evidence,name+'.png'),Buffer.from(shot.data,'base64'));};
 if(process.env.INFERENCE_LAB_BROWSER_ATTACH==='1'){
 await E('document.querySelector("#live-tab").click()');
 await until(()=>E('document.querySelector("#live-canvas").width===1280&&!document.querySelector("#live-canvas").hidden&&!!document.querySelector("#live-image").dataset.frameId'));
 const d=await live();
 const controls=await E('({backend:document.querySelector("#live-backend").value,source:document.querySelector("#live-source").value,disabled:document.querySelector("#live-backend").disabled,frame:document.querySelector("#live-image").dataset.frameId})');
 if(controls.backend!==d.settings.backend||controls.source!==d.settings.source||!controls.disabled)throw Error('Attached controls do not reflect active session');
 await screenshot('active-review');
 await writeFile(resolve(evidence,'results.json'),JSON.stringify({passed:true,controls,live:d,javascriptExceptions:errors,previewTransport:transportSamples},null,2));
 console.log('Attached browser controls reflect active Coral stream and show matched preview');
 }else{
 await E('document.querySelector("#live-tab").click();document.querySelector("#preview-mode").value="inference";document.querySelector("#preview-mode").dispatchEvent(new Event("change"));document.querySelector("#live-source").value="rtsp://bird-lab:8555/birdtest";document.querySelector("#live-start").click()');
 await until(async()=>{const d=await live();return d.processed_frames>5&&d.result?.backend==='cpu';},45000);
 await until(()=>E('document.querySelector("#live-canvas").width===1280&&!document.querySelector("#live-canvas").hidden'));
 await screenshot('cpu-full');
 const initial=await live();
 if(!initial.result.raw_outputs||initial.source.width!==1280)throw Error('Missing raw results or source metadata');
 // Static operations must clearly reject live accelerator ownership.
 const conflict=await E('fetch("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({image_id:"blue-tit-crop"})}).then(r=>r.status)');
 if(conflict!==409)throw Error('Static/live ownership conflict not rejected');
 await E('document.querySelector("#live-threshold").value="0.3";document.querySelector("#live-apply").click()');
 await until(async()=>{const d=await live();return d.result?.threshold===.3;});
 await E('document.querySelector("#classes-clear").click();for(const o of document.querySelector("#live-classes").options)o.selected=o.value==="15";document.querySelector("#live-apply").click()');
 await until(async()=>{const d=await live();return d.result?.settings.classes?.length===1;});
 const birdOnly=await live();if(birdOnly.result.detections.some(x=>x.class_id!==15))throw Error('Bird-only filter failed');
 await E('document.querySelector("#live-fps").value="10";document.querySelector("#live-apply").click()');
 await until(async()=>{const d=await live();return d.result?.settings.fps===10;});
 const rateStart=await live();const rateAt=Date.now();
 await until(async()=>{const d=await live();return d.processed_frames>=rateStart.processed_frames+25;});
 const tenFpsElapsedMs=Date.now()-rateAt;
 await E('document.querySelector("#live-fps").value="5";document.querySelector("#live-apply").click()');
 await E('document.querySelector("#classes-clear").click();for(const o of document.querySelector("#live-classes").options)o.selected=["15","16","17"].includes(o.value);document.querySelector("#live-apply").click()');
 await until(async()=>{const d=await live();return d.result?.settings.classes?.length===3;});
 const filtered=await live();if(filtered.result.detections.some(x=>![15,16,17].includes(x.class_id)))throw Error('Class filter failed');
 await E('document.querySelector("#live-region-mode").value="region";document.querySelector("#live-region-mode").dispatchEvent(new Event("change"));document.querySelector("#live-frame").scrollIntoView({block:"center"})');
 const rect=await E('JSON.stringify(document.querySelector("#live-overlay").getBoundingClientRect().toJSON())');const b=JSON.parse(rect);
 await command('Input.dispatchMouseEvent',{type:'mousePressed',x:b.x+b.width*.25,y:b.y+b.height*.2,button:'left',clickCount:1});
 await command('Input.dispatchMouseEvent',{type:'mouseMoved',x:b.x+b.width*.75,y:b.y+b.height*.85,button:'left',buttons:1});
 await command('Input.dispatchMouseEvent',{type:'mouseReleased',x:b.x+b.width*.75,y:b.y+b.height*.85,button:'left',clickCount:1});
 await until(async()=>{const d=await live();return d.result?.settings.region!==null;});
 const cropped=await live();if(cropped.result.region_pixels[0]<300||cropped.result.region_pixels[2]>970)throw Error('Drag coordinate mapping failed');
 await until(()=>E('document.querySelector("#live-image").dataset.regionWidth==="640"'));
 await screenshot('cpu-region');
 await command('Emulation.setDeviceMetricsOverride',{width:900,height:1100,deviceScaleFactor:1,mobile:false});await pause(300);
 const resized=await E('(()=>{const i=document.querySelector("#live-canvas").getBoundingClientRect(),s=document.querySelector("#live-overlay").getBoundingClientRect();return Math.abs(i.width-s.width)<1&&Math.abs(i.height-s.height)<1})()');if(!resized)throw Error('Overlay size differs after resize');
 await screenshot('resized-region');
 await E('document.querySelector("#region-reset").click()');await until(async()=>{const d=await live();return d.result?.settings.region===null;});
 await E('document.querySelector("#live-stop").click()');await until(async()=>!(await live()).active);
 await until(()=>E('!document.querySelector("#live-start").disabled'));
 await E('document.querySelector("#live-backend").value="coral";document.querySelector("#classes-all").click();document.querySelector("#live-threshold").value="0.5";document.querySelector("#live-start").click()');
 await until(async()=>{const d=await live();return d.processed_frames>5&&d.result?.backend==='coral';},45000);
 const coral=await live();if(!coral.result.hardware.own_device_fds.length)throw Error('No actual Coral ownership');
 await screenshot('coral-full');
 await fetch('http://127.0.0.1:8080/api/streams/birdtest/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
 await until(async()=>{const d=await live();return d.connection==='reconnecting'&&d.error;},30000);
 await until(()=>E('document.querySelector("#live-canvas").hidden'));
 await screenshot('interrupted');
 await fetch('http://127.0.0.1:8080/api/streams/birdtest/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:'birdtest.mp4',loop:true})});
 await until(async()=>{const d=await live();return d.connection==='connected'&&d.result?.frame_id>coral.result.frame_id;},45000);
 await screenshot('recovered');
 await E('document.querySelector("#live-stop").click()');await until(async()=>!(await live()).active);
 const released=await E('fetch("/api/status").then(r=>r.json())');if(released.device.owned)throw Error('Coral not released');
 await E('document.querySelector("#static-tab").click();document.querySelector("#image").value="blue-tit-crop";document.querySelector("#image").dispatchEvent(new Event("change"));document.querySelector("#compare").click()');
 await until(()=>E('document.querySelector("#state").textContent.startsWith("Completed")&&!document.querySelector("#detect").disabled'));
 const comparison=await E('JSON.parse(document.querySelector("#raw").textContent)');if(Object.keys(comparison.errors||{}).length)throw Error('Return to static comparison failed');
 // Check table x/y/w/h using deliberately scrambled JSON key order as supplied by Flask.
 const table=await E('document.querySelector("#cpu-results tr:nth-child(2) td:last-child").textContent');
 const box=comparison.results.cpu.detections[0].box_pixels;const expected=[box.x,box.y,box.width,box.height].map(v=>v.toFixed(1)).join(', ');if(table!==expected)throw Error('Bounding-box table order mismatch');
 await screenshot('returned-static');
 await E('document.querySelector("#release").click()');await until(()=>E('document.querySelector("#state").textContent==="Workers stopped; Coral released"'));
 if(errors.length)throw Error('Browser JavaScript exception');
 await writeFile(resolve(evidence,'results.json'),JSON.stringify({passed:true,initial,birdOnly,tenFpsElapsedMs,filtered,cropped,coral,resized,staticTable:table,expected,previewTransport:transportSamples,javascriptExceptions:errors},null,2));
 console.log('Live CPU/Coral, threshold, classes, real drag, resize, interruption/recovery, release and static return passed.');
 }
}finally{
 await writeFile(resolve(evidence,'chromium.stderr'),stderr);
 if(ws)ws.close();
 try{process.kill(-browser.pid,'SIGTERM');}catch{}
 await Promise.race([new Promise(resolve=>browser.once('exit',resolve)),pause(3000)]);
 try{process.kill(-browser.pid,'SIGKILL');}catch{}
}
