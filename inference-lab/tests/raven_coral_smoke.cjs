// Explicit, short hardware opt-in. Starts only QA-owned Coral/go2rtc components.
'use strict';
const assert=require('node:assert/strict');
const {spawn,execFileSync}=require('node:child_process');
const {mkdtemp,readFile,writeFile,rm}=require('node:fs/promises');
const {join}=require('node:path');const {tmpdir}=require('node:os');
const {createHash}=require('node:crypto');
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn,ms){const end=Date.now()+ms;while(Date.now()<end){const r=await fn();if(r)return r;await pause(150);}throw Error('Short integrated smoke deadline');}
async function wait(child,ms){if(child.exitCode!==null||child.signalCode)return;await new Promise(resolve=>{
 const done=()=>{clearTimeout(timer);child.removeListener('exit',done);resolve();};
 const timer=setTimeout(done,ms);child.once('exit',done);
});}
(async()=>{
 const cuda=process.env.RAVEN_CUDA_SMOKE==='1',backend=cuda?'cuda':'coral';
 if(!cuda&&process.env.RAVEN_CORAL_SMOKE!=='1')throw Error('Set RAVEN_CORAL_SMOKE=1 or RAVEN_CUDA_SMOKE=1 for the authorised hardware smoke');
 let parent,browser,ws,run,stdout='',stderr='';const profile=await mkdtemp(join(tmpdir(),'raven-coral-smoke-'));
 const identities=new Map();
 try{
  parent=spawn(cuda?'.runtime-lab/venvs/cuda-py314/bin/python':'.runtime-lab/venvs/coral-e1-py314/bin/python',['-B',`inference-lab/raven_${backend}.py`,'--seconds','150'],{stdio:['ignore','pipe','pipe']});
  parent.stdout.on('data',x=>stdout=(stdout+x).slice(-65536));parent.stderr.on('data',x=>stderr=(stderr+x).slice(-65536));
  run=await until(()=>{if(parent.exitCode!==null)throw Error(stdout+stderr);return stdout.match(/Private evidence: ([^\n]+)/)?.[1];},25000);
  const status=async()=>{const r=await fetch('http://192.168.1.98:11985/api/status');if(!r.ok)throw Error('Status '+r.status);return r.json();};
  const noBrowser=await until(async()=>{const s=await status();if(s.state==='failed')throw Error(s.error);return s.processed_frames>=8?s:null;},35000);
  await writeFile(join(run,'smoke-before-browser.json'),JSON.stringify(noBrowser,null,2));
  assert.equal(noBrowser.worker_identity.backend,backend);
  if(cuda){
   assert.equal(noBrowser.worker_identity.model_sha256,'a79551df90c79834bcd3bb3845ef9d966b5449a3a9b2833ae8404778ca5d65d2');
   assert.equal(noBrowser.worker_identity.torch,'2.10.0+cu126');assert.equal(noBrowser.worker_identity.device,'cuda:0');
   assert(noBrowser.latest.hardware.input_cuda&&noBrowser.latest.hardware.outputs_cuda&&noBrowser.latest.hardware.model_parameters_cuda);
  }else{
   assert.equal(noBrowser.worker_identity.model_sha256,'4a2be2bbb614e576d56dcb914fa52752bf0f13411512710d355d97faa1b35641');
   assert(noBrowser.worker_identity.operation_names.includes('edgetpu-custom-op'));assert(noBrowser.latest.hardware.own_device_fds.length>0);
   assert.equal(noBrowser.latest.hardware.device.owned,true);
  }
  assert.equal(noBrowser.preview_encoded_frames,0);assert.equal(noBrowser.jpeg_preview_enabled,false);
  for(const pid of [noBrowser.worker_pid,noBrowser.decoder_pid])identities.set(pid,(await readFile(`/proc/${pid}/stat`,'utf8')).split(') ').at(-1).split(' ')[19]);
  const snapshot=await fetch('http://192.168.1.98:11985/snapshot.jpg');assert.equal(snapshot.status,200);
  assert.equal(snapshot.headers.get('content-type'),'image/jpeg');const sourceJPEG=Buffer.from(await snapshot.arrayBuffer());assert(sourceJPEG.length>1000);
  await writeFile(join(run,'smoke-processed-snapshot.jpg'),sourceJPEG);
  const positive=await until(async()=>{const s=await status();return s.recent_detections.length>0?s:null;},cuda?70000:20000);
  const card=positive.recent_detections[0];assert(card);assert.equal(card.backend,backend);
  assert(card.detections.length>0&&card.detections.every(d=>d.label==='bird'));
  assert(card.invocation_number<=positive.latest.invocation_number);
  assert.equal(card.classification.identity.python,'3.14.11');assert.equal(card.classification.identity.litert,'2.4.1');
  assert.equal(card.classification.identity.runtime,'LiteRT CPU');assert.equal(card.classification.identity.model_sha256,'95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093');
  assert.equal(card.classification.tensor_sha256,card.classification.crop.tensor_sha256);
  assert.deepEqual(card.classification.crop.input_shape,[1,224,224,3]);
  assert.equal(positive.classification.cooldown_seconds,30);assert(positive.classification.completed_events>0);
  identities.set(positive.classification.worker_pid,(await readFile(`/proc/${positive.classification.worker_pid}/stat`,'utf8')).split(') ').at(-1).split(' ')[19]);
  await writeFile(join(run,'classified-before-browser.json'),JSON.stringify(positive,null,2));
  const cardResponse=await fetch('http://192.168.1.98:11985'+card.image_url);assert.equal(cardResponse.status,200);
  assert.equal(Number(cardResponse.headers.get('x-detection-frame')),card.frame_id);
  const cardJPEG=Buffer.from(await cardResponse.arrayBuffer());assert.equal(createHash('sha256').update(cardJPEG).digest('hex'),card.jpeg_sha256);
  await writeFile(join(run,'visual-detection-card.json'),JSON.stringify(card,null,2));
  await writeFile(join(run,'visual-detection-card.jpg'),cardJPEG);
  const chrome=process.env.INFERENCE_LAB_CHROME||'/home/ian/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
  browser=spawn(chrome,['--no-sandbox','--disable-gpu','--no-proxy-server','--remote-debugging-port=0',`--user-data-dir=${profile}`,'http://192.168.1.98:11985/'],{detached:true,stdio:['ignore','ignore','pipe']});
  let log='';browser.stderr.on('data',b=>log=(log+b).slice(-65536));
  const address=await until(()=>log.match(/DevTools listening on (ws:\/\/\S+)/)?.[1],10000);
  const targets=await(await fetch(`http://${new URL(address).host}/json/list`)).json();ws=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.addEventListener('open',r,{once:true});ws.addEventListener('error',j,{once:true});});
  let seq=0;const pending=new Map();ws.addEventListener('message',e=>{const d=JSON.parse(e.data);if(d.id){const p=pending.get(d.id);if(p){clearTimeout(p.timer);pending.delete(d.id);d.error?p.reject(Error(d.error.message)):p.resolve(d.result);}}});
  const command=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP deadline'));},4000);pending.set(id,{resolve,reject,timer});ws.send(JSON.stringify({id,method,params}));});
  const evaluate=async expression=>{const d=await command('Runtime.evaluate',{expression,returnByValue:true});if(d.exceptionDetails)throw Error(JSON.stringify(d.exceptionDetails));return d.result.value;};
  await until(()=>evaluate('document.querySelector("#state")?.textContent==="Running"&&[...document.querySelectorAll("article img")].some(i=>i.complete&&i.naturalWidth===1280)'),7000);
  const ui=await evaluate('({state:document.querySelector("#state").textContent,backend:document.querySelector("#backend").textContent,fps:document.querySelector("#fps").textContent,count:document.querySelector("#count").textContent,cards:document.querySelectorAll("article").length,details:[...document.querySelectorAll("article p")].map(p=>p.textContent)})');
  assert.equal(ui.backend,backend);assert(Number(ui.count)>0);assert(ui.cards<=12);assert(ui.details.some(t=>t.includes('Bird detection')&&t.includes('Species')&&t.includes('Backend '+backend)));
  await writeFile(join(run,'visual-page.json'),JSON.stringify(ui,null,2));
  const screenshot=await command('Page.captureScreenshot',{format:'png'});await writeFile(join(run,'visual-page.png'),Buffer.from(screenshot.data,'base64'));
  await command('Page.navigate',{url:'http://192.168.1.98:11984/live.html'});
  await until(()=>evaluate('typeof document.querySelector("#play")?.onclick==="function"'),5000);
  await evaluate('document.querySelector("#play").click()');
  await until(()=>evaluate('document.querySelector("raven-live")?.video?.readyState>=2'),10000);
  await evaluate('window.framesSeen=0;function frame(){window.framesSeen++;document.querySelector("raven-live").video.requestVideoFrameCallback(frame)};document.querySelector("raven-live").video.requestVideoFrameCallback(frame)');
  const frames=await until(()=>evaluate('window.framesSeen>60?window.framesSeen:0'),7000);
  const during=await status();assert(during.processed_frames>noBrowser.processed_frames);assert.equal(during.decoder_pid,noBrowser.decoder_pid);assert.equal(during.worker_pid,noBrowser.worker_pid);
  await evaluate('document.querySelector("#stop").click()');await command('Page.navigate',{url:'about:blank'});
  const after=await until(async()=>{const s=await status();return s.processed_frames>=during.processed_frames+10?s:null;},7000);
  assert.equal(after.connection_generation,noBrowser.connection_generation);assert.equal(after.decoder_pid,noBrowser.decoder_pid);assert.equal(after.worker_pid,noBrowser.worker_pid);
  assert.equal(after.connection_attempts,1);assert.equal(after.preview_encoded_frames,0);
  // Browser is now blank: wait for a second classified event on the unchanged source.
  const unattended=await until(async()=>{const s=await status();if(s.classification.error)throw Error(s.classification.error);return s.classification.completed_events>=2&&s.classification.suppressed_bird_results>0?s:null;},75000);
  assert(unattended.processed_frames>after.processed_frames);assert.equal(unattended.classification.failed_events,0);
  const events=[...unattended.recent_detections].reverse();
  for(let i=1;i<events.length;i++)assert(Date.parse(events[i].timestamp)-Date.parse(events[i-1].timestamp)>=29900);
  await writeFile(join(run,'classified-without-browser.json'),JSON.stringify(unattended,null,2));
  const proof={unattended,kind:`short real ${backend}/live RTSP integration; no performance/endurance claim`,noBrowser,during,after,browserPresentationCallbacks:frames,diagnosticSnapshot:true};
  await writeFile(join(run,'integration-smoke.json'),JSON.stringify(proof,null,2));
  parent.kill('SIGINT');await wait(parent,50000);assert.equal(parent.exitCode,0,stdout+stderr);
  const cleanup=JSON.parse(await readFile(join(run,`${backend}-cleanup.json`),'utf8'));assert.equal(cleanup.passed,true);assert.equal(cleanup.device_after.owned,false);
  const samples=(await readFile(join(run,`${backend}-samples.jsonl`),'utf8')).trim().split('\n').map(JSON.parse);
  const connected=samples.filter(x=>x.status.processed_frames>0);assert(connected.length>0);assert(connected.every(x=>x.go2rtc.camera_connections===1&&x.go2rtc.process_count===1));
  if(cuda){assert(connected.some(x=>x.go2rtc.gpu.compute_processes.some(p=>p.pid===noBrowser.worker_pid&&p.memory_mib>0)));
   assert(connected.some(x=>x.go2rtc.gpu.gpu_utilization_percent>0));}
  console.log(JSON.stringify({run,noBrowserProcessed:noBrowser.processed_frames,duringProcessed:during.processed_frames,afterProcessed:after.processed_frames,
   birdResults:after.observed_bird_results,browserPresentationCallbacks:frames,maxCameraConnections:Math.max(...samples.map(x=>x.go2rtc.camera_connections)),decoderStable:true,workerStable:true,hardwareReleased:true,cleanupVerified:true}));
 }catch(error){if(!run)run=stdout.match(/Evidence: ([^\n]+)/)?.[1];if(run)await writeFile(join(run,'integration-smoke-failure.json'),JSON.stringify({error:error.stack,stdout,stderr},null,2));throw error;
 }finally{
  ws?.close();if(browser?.pid){for(const signal of ['SIGTERM','SIGKILL']){try{process.kill(-browser.pid,signal);}catch(e){if(e.code!=='ESRCH')throw e;}await wait(browser,1000);}}
  if(parent?.exitCode===null&&!parent.signalCode){parent.kill('SIGINT');await wait(parent,50000);}
  if(parent?.exitCode===null&&!parent.signalCode){
   for(const [pid,ticks] of identities){try{if((await readFile(`/proc/${pid}/stat`,'utf8')).split(') ').at(-1).split(' ')[19]===ticks)process.kill(pid,'SIGKILL');}catch(e){if(e.code!=='ENOENT'&&e.code!=='ESRCH')throw e;}}
   if(run){const {unit}=JSON.parse(await readFile(join(run,'supervision.json'),'utf8'));execFileSync('systemctl',['--user','stop',unit],{timeout:10000});}
   parent.kill('SIGKILL');await wait(parent,3000);
  }
  await rm(profile,{recursive:true,force:true});
 }
})().catch(e=>{console.error(e.message);process.exitCode=1;});
