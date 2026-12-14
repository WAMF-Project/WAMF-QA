// Optional desktop check using an already installed Chromium and Node built-ins.
import {spawn} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=resolve(fileURLToPath(new URL('../..',import.meta.url)));
const run=process.env.INFERENCE_LAB_BROWSER_RUN||'browser';
if(!/^[a-z0-9-]+$/.test(run))throw new Error('Invalid browser run identifier');
const evidence=resolve(root,'.runtime-lab/evidence/s3d2b2',run);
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
 await command('Runtime.enable');await command('Page.enable');await command('Emulation.setDeviceMetricsOverride',{width:1500,height:1100,deviceScaleFactor:1,mobile:false});
 await until(()=>evaluate('document.querySelector("#state")?.textContent === "Ready"'));
 await evaluate('document.querySelector("#image").value="blue-tit-crop"; document.querySelector("#image").dispatchEvent(new Event("change")); document.querySelector("#compare").click();');
 await until(()=>evaluate('document.querySelector("#state").textContent.startsWith("Completed") && !document.querySelector("#detect").disabled'));
 const result=await evaluate('JSON.parse(document.querySelector("#raw").textContent)');
 if(!result.results.coral.hardware.own_device_fds.length||result.errors&&Object.keys(result.errors).length)throw new Error('Real comparison failed');
 const aligned=await evaluate('Array.from(document.querySelectorAll(".image-frame")).every(f=>Math.abs(f.querySelector("img").getBoundingClientRect().width-f.querySelector("svg").getBoundingClientRect().width)<1 && Math.abs(f.querySelector("img").getBoundingClientRect().height-f.querySelector("svg").getBoundingClientRect().height)<1)');
 if(!aligned)throw new Error('Overlay geometry mismatch');
 const screenshot=await command('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(resolve(evidence,'comparison.png'),Buffer.from(screenshot.data,'base64'));
 await evaluate('document.querySelector("#image").value="multiple-magpies-full";document.querySelector("#image").dispatchEvent(new Event("change"));document.querySelector("#compare").click();');
 await until(()=>evaluate('document.querySelector("#state").textContent.startsWith("Completed") && !document.querySelector("#detect").disabled'));
 const multiple=await evaluate('JSON.parse(document.querySelector("#raw").textContent)');
 const secondScreenshot=await command('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(resolve(evidence,'multiple-magpies.png'),Buffer.from(secondScreenshot.data,'base64'));

 await command('Emulation.setDeviceMetricsOverride',{width:900,height:1100,deviceScaleFactor:1,mobile:false});
 await pause(200);
 const resized=await evaluate('Array.from(document.querySelectorAll(".image-frame")).every(f=>Math.abs(f.querySelector("img").getBoundingClientRect().height-f.querySelector("svg").getBoundingClientRect().height)<1)');
 if(!resized)throw new Error('Resized overlay geometry mismatch');
 const document=await command('DOM.getDocument');const input=await command('DOM.querySelector',{nodeId:document.root.nodeId,selector:'#upload'});
 await command('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[resolve(root,'.runtime-lab/fixtures/black.png')]});
 await until(()=>evaluate('document.querySelector("#state").textContent === "Image uploaded and validated"'));
 await evaluate('document.querySelector("#backend").value="cpu";document.querySelector("#detect").click();');
 await until(()=>evaluate('document.querySelector("#state").textContent.startsWith("Completed") && !document.querySelector("#detect").disabled'));
 const invalid=resolve(evidence,'invalid.png');await writeFile(invalid,'invalid PNG');
 await command('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[invalid]});
 await until(()=>evaluate('!document.querySelector("#error").hidden'));
 await evaluate('document.querySelector("#release").click();');
 await until(()=>evaluate('document.querySelector("#state").textContent === "Workers stopped; Coral released"'));
 const status=await evaluate('fetch("/api/status").then(r=>r.json())');
 if(status.device.owned)throw new Error('Device not released');
 if(errors.length)throw new Error('Browser JavaScript exception');
 await writeFile(resolve(evidence,'results.json'),JSON.stringify({passed:true,actualCpuCoralComparison:true,desktopOverlayAligned:aligned,resizedOverlayAligned:resized,validUploadDetected:true,invalidUploadRejected:true,releaseVerified:true,javascriptExceptions:errors,coralDetections:result.results.coral.detections,multipleMagpiesResult:multiple.results},null,2));
 console.log('Browser UI comparison, overlays, uploads and release passed.');
}finally{
 await writeFile(resolve(evidence,'chromium.stderr'),stderr);
 if(ws)ws.close();
 try{process.kill(-browser.pid,'SIGTERM');}catch{}
 await Promise.race([new Promise(resolve=>browser.once('exit',resolve)),pause(3000)]);
 try{process.kill(-browser.pid,'SIGKILL');}catch{}
}
