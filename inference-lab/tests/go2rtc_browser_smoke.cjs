// Short actual RTSP/go2rtc/native-MSE instrument validation, never a Wi-Fi test.
// Existing Node CDP + Chromium only; no package installation or player patching.
'use strict';
const {spawn,execFileSync}=require('node:child_process');
const {readFile,writeFile,mkdir,mkdtemp,rm,readdir}=require('node:fs/promises');
const {join}=require('node:path');
const {tmpdir}=require('node:os');
const net=require('node:net');
const assert=require('node:assert/strict');
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn,ms=20000){const end=Date.now()+ms;while(Date.now()<end){const value=await fn();if(value)return value;await pause(100);}throw Error('finite smoke deadline');}
async function waitExit(child,ms){if(child.exitCode!==null||child.signalCode)return;await Promise.race([new Promise(r=>child.once('exit',r)),pause(ms)]);}
async function reapBrowser(child){if(!child?.pid)return;
 const kill=sig=>{try{process.kill(-child.pid,sig);}catch(e){if(e.code!=='ESRCH')throw e;}};
 kill('SIGTERM');await waitExit(child,2000);kill('SIGKILL');await waitExit(child,2000);
}
(async()=>{
 let harness,browser,ws,run,inspect;const profile=await mkdtemp(join(tmpdir(),'wamf-go2rtc-smoke-'));
 let stdout='',stderr='';const exceptions=[],responses=[],websockets=[],forwards=[],forwardSockets=new Set();
 const port=(name,fallback)=>{const i=process.argv.indexOf(name),p=i<0?fallback:Number(process.argv[i+1]);
  if(!Number.isInteger(p)||p<1024||p>65535)throw Error('invalid smoke port: '+name);return p;};
 // Test-only bounded raw TCP relays exercise actual unequal port routing, not
 // just fabricated Origin headers. No HTTP/media parsing or payload rewriting.
 const forward=async(local,remote)=>{
  if(local===remote)return;
  const server=net.createServer(input=>{
   if(forwardSockets.size>30){input.destroy();return;}
   const output=net.connect({host:'127.0.0.1',port:remote});
   for(const [socket,peer] of [[input,output],[output,input]]){
    forwardSockets.add(socket);socket.setTimeout(30000,()=>socket.destroy());
    socket.on('error',()=>socket.destroy());socket.on('close',()=>{forwardSockets.delete(socket);peer.destroy();});
   }
   input.pipe(output);output.pipe(input);
  });
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(local,'127.0.0.1',resolve);});
  forwards.push(server);
 };
 try{
  const mode=process.argv.includes('--direct-lan')?'lan':'ssh';
  const clientAPI=port('--client-api-port',11984),clientControl=port('--client-control-port',11985);
  const delivery=mode==='lan'?['--mode','lan','--allowed-client','192.168.1.58']:
   ['--client-api-port',String(clientAPI),'--client-control-port',String(clientControl)];
  harness=spawn('.runtime-lab/venvs/coral-e1-py314/bin/python',['-B','inference-lab/go2rtc_preview.py','--smoke-seconds','18','--setup-seconds','90',...delivery],
   {env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'},stdio:['ignore','pipe','pipe']});
  harness.stdout.on('data',b=>{stdout=(stdout+b).slice(-65536);});harness.stderr.on('data',b=>{stderr=(stderr+b).slice(-65536);});
  run=await until(()=>{if(harness.exitCode!==null)throw Error('harness exited: '+stdout+stderr);return stdout.match(/Private evidence: ([^\n]+)/)?.[1];},30000);
  const config=JSON.parse(await readFile(join(run,'go2rtc.yaml'),'utf8'));
  assert.equal(config.api.username,undefined);assert.equal(config.api.password,undefined);
  const ready=JSON.parse(await readFile(join(run,'ready.json'),'utf8'));
  assert.equal(ready.endpoints.client_api_port,clientAPI);assert.equal(ready.endpoints.client_control_port,clientControl);
  const publicConfig=JSON.parse((await readFile(join(run,'public/run-config.js'),'utf8')).match(/^export const config=(.*);\n$/)[1]);
  assert.equal(publicConfig.browserOrigin,ready.endpoints.browser_origin);assert.equal(publicConfig.control,ready.endpoints.control_origin);
  assert.equal(ready.endpoints.mode,mode);
  if(mode==='ssh'){
   assert(stdout.includes('SSH: '+ready.endpoints.ssh_command));
   await forward(clientAPI,ready.api_port);await forward(clientControl,ready.control_port);
  }else{
   assert.equal(config.api.listen,'192.168.1.98:11984');assert.equal(ready.endpoints.ssh_command,null);
   assert.equal(ready.browser_url,'http://192.168.1.98:11984/');assert(!stdout.includes('SSH: '));
   const exposure=JSON.parse(await readFile(join(run,'exposure.json'),'utf8'));
   assert.deepEqual(exposure.control_allowed_clients,['192.168.1.58','192.168.1.98']);
   assert(exposure.control_listener.some(s=>s.local[0]==='192.168.1.98'&&s.local[1]===11985));
   assert.equal(exposure.firewall_changes,false);
  }
  assert(stdout.includes('Browser: '+ready.browser_url));
  const downloads=join(run,'browser-downloads');await mkdir(downloads);
  const chrome=process.env.INFERENCE_LAB_CHROME||'/home/ian/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
  browser=spawn(chrome,['--no-sandbox','--disable-gpu','--no-proxy-server','--no-first-run','--remote-debugging-port=0',`--user-data-dir=${profile}`,'about:blank'],
   {detached:true,stdio:['ignore','ignore','pipe']});
  let browserLog='';browser.stderr.on('data',b=>{browserLog=(browserLog+b).slice(-65536);});
  const address=await until(()=>browserLog.match(/DevTools listening on (ws:\/\/\S+)/)?.[1]);
  const targets=await(await fetch(`http://${new URL(address).host}/json/list`)).json();
  ws=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.addEventListener('open',r,{once:true});ws.addEventListener('error',j,{once:true});});
  let seq=0;const pending=new Map();
  ws.addEventListener('message',event=>{const d=JSON.parse(event.data);if(d.id){const p=pending.get(d.id);if(p){clearTimeout(p.timer);pending.delete(d.id);d.error?p.reject(Error(d.error.message)):p.resolve(d.result);}}
   if(d.method==='Runtime.exceptionThrown'&&exceptions.length<24)exceptions.push(d.params);
   if(d.method==='Network.responseReceived'&&responses.length<32){const r=d.params.response;responses.push({path:new URL(r.url).pathname,status:r.status,mime:r.mimeType});}
   if(d.method==='Network.webSocketCreated'&&websockets.length<4)websockets.push(d.params.url);
  });
  const command=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP deadline'));},5000);
   pending.set(id,{resolve,reject,timer});ws.send(JSON.stringify({id,method,params}));});
  const evaluate=async expression=>{const d=await command('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(d.exceptionDetails)throw Error(JSON.stringify(d.exceptionDetails));return d.result.value;};
  inspect=evaluate;
  await command('Runtime.enable');await command('Network.enable');
  await command('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:downloads});
  await command('Page.navigate',{url:ready.browser_url});
  await until(()=>evaluate('typeof document.querySelector("#start")?.onclick==="function"'));
  await evaluate('document.querySelector("#start").click()');
  const result=await until(()=>evaluate('window.qaResult||null'),24000);
  await until(async()=>{try{return JSON.parse(await readFile(join(run,'browser-final.json'),'utf8'));}catch{return null;}},5000);
  assert.equal(result.reason,'completed_deadline');assert(result.elapsedMs>=18000&&result.elapsedMs<20000);
  assert.equal(result.codec,'video/mp4; codecs="avc1.42001F"');assert.equal(result.initializationCodec,'avc1.42C01F');assert.deepEqual(result.dimensions,[1280,720]);
  assert(result.presentationCallbacks>300);assert.equal(result.presentedFrames,result.lastCallbackPresentedFrames);
  assert.equal(result.droppedFrames,result.nativeQuality.dropped);assert.equal(result.nativeTotalFrames,result.nativeQuality.total);
  assert.equal(result.nativeMSE,true);assert.equal(result.initializationFtypVerified,true);assert.equal(result.mediaMoofVerified,true);
  assert.equal(result.connectionAttempts,1);assert.equal(result.recoveryAttempts,0);assert.equal(result.mediaErrors,0);
  assert.equal(result.pendingAppendBytes,null);assert.equal(exceptions.length,0);assert(result.receivedMediaBytes>100000);
  assert.equal(result.controlFailures,0);assert.equal(result.endpoints.browserOrigin,ready.endpoints.browser_origin);
  assert.equal(result.endpoints.controlOrigin,ready.endpoints.control_origin);
  assert.equal(result.endpoints.websocket,ready.endpoints.websocket_url);assert.deepEqual(websockets,[ready.endpoints.websocket_url]);
  assert(result.transport.includes(mode==='lan'?'direct LAN':'SSH'));
  const estimate={...result,samples:Array.from({length:610},()=>result.samples.at(-1))};
  assert(Buffer.byteLength(JSON.stringify(estimate))<1024*1024,'600-second browser evidence must fit the server bound');
  assert.equal(await evaluate('document.querySelector("qa-go2rtc-video")===null'),true);
  await until(async()=>{const names=await readdir(downloads);return names.some(n=>n.endsWith('.json'));},5000);
  await waitExit(harness,12000);assert.equal(harness.exitCode,0,stdout+stderr);
  const cleanup=JSON.parse(await readFile(join(run,'cleanup.json'),'utf8'));assert.equal(cleanup.passed,true);
  const resources=(await readFile(join(run,'resource-samples.jsonl'),'utf8')).trim().split('\n').map(JSON.parse);
  assert(resources.some(r=>r.camera_connections===1));assert(resources.every(r=>r.camera_connections<=1&&r.process_count===1&&r.unexpected_subprocesses.length===0));
  const summary={kind:'18-second local headless RTSP instrument validation; not Wi-Fi or physical-screen proof',
   headlessFlags:['--no-sandbox','--disable-gpu','--no-proxy-server'],elapsedMs:result.elapsedMs,codec:result.codec,initializationCodec:result.initializationCodec,dimensions:result.dimensions,
   presentationCallbacks:result.presentationCallbacks,presentedFrames:result.presentedFrames,droppedFrames:result.droppedFrames,
   receivedMediaBytes:result.receivedMediaBytes,startupDelayMs:result.startupDelayMs,maxPresentationInterruptionMs:result.maxPresentationInterruptionMs,
   browserCountersMatchNative:true,automaticExportVerified:true,resourceSamples:resources.length,
   maxCameraConnections:Math.max(...resources.map(r=>r.camera_connections)),cleanupVerified:cleanup.passed,
   endpoints:ready.endpoints,controlFailures:result.controlFailures,websockets,
   portRoutingValidation:mode==='lan'?'host-local connection to actual LAN IP; no SSH, forwarder or proxy; not remote Wi-Fi':
    'bounded loopback TCP forwards; models SSH port mapping, not encryption or Wi-Fi',exceptions};
  await writeFile(join(run,'instrument-validation.json'),JSON.stringify(summary,null,2));console.log(JSON.stringify({run,...summary}));
 }catch(error){if(!run)run=stdout.match(/Evidence: ([^\n]+)/)?.[1];
  let page;try{page=await inspect?.('({title:document.title,body:document.body?.textContent.slice(0,6000),diagnostics:window.qaDiagnostics})');}catch{}
  if(run)await writeFile(join(run,'smoke-failure.json'),JSON.stringify({error:error.stack,stdout,stderr,exceptions,responses,page},null,2));throw error;
 }finally{
  ws?.close();await reapBrowser(browser);
  for(const socket of forwardSockets)socket.destroy();
  await Promise.all(forwards.map(server=>new Promise(resolve=>server.close(resolve))));
  if(harness?.exitCode===null&&!harness.signalCode){harness.kill('SIGINT');await waitExit(harness,14000);}
  if(harness?.exitCode===null&&!harness.signalCode){
   if(run){const {unit}=JSON.parse(await readFile(join(run,'supervision.json'),'utf8'));execFileSync('systemctl',['--user','stop',unit],{timeout:10000});}
   harness.kill('SIGKILL');await waitExit(harness,3000);
  }
  for(const pid of await readdir('/proc')){if(!/^\d+$/.test(pid))continue;let cmd;try{cmd=await readFile(`/proc/${pid}/cmdline`,'utf8');}catch{continue;}
   if(cmd.includes(`--user-data-dir=${profile}`))throw Error('owned Chromium remains after cleanup');}
  await rm(profile,{recursive:true,force:true});
 }
})().catch(error=>{console.error(error.message);process.exitCode=1;});
