// Finite real MSE browser smoke; existing Chromium and Node CDP, no packages.
'use strict';
const {spawn}=require('node:child_process');
const {mkdtemp,rm,readdir,readFile}=require('node:fs/promises');
const {tmpdir}=require('node:os');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn,ms=10000){const end=Date.now()+ms;while(Date.now()<end){const r=await fn();if(r)return r;await pause(100);}throw Error('Browser smoke deadline');}
async function reap(child){
 if(!child?.pid)return;
 const kill=signal=>{try{process.kill(-child.pid,signal);}catch(e){if(e.code!=='ESRCH')throw e;}};
 kill('SIGTERM');
 if(child.exitCode===null&&!child.signalCode)await Promise.race([new Promise(r=>child.once('exit',r)),pause(2000)]);
 kill('SIGKILL');
 if(child.exitCode===null&&!child.signalCode)await new Promise(r=>child.once('exit',r));
}
(async()=>{
 const profile=await mkdtemp(join(tmpdir(),'wamf-mse-smoke-'));let fixture,browser,ws;
 try{
  fixture=spawn('.runtime-lab/venvs/coral-e1-py314/bin/python',['-B','inference-lab/tests/mse_browser_fixture.py'],{detached:true,env:{...process.env,PYTHONPATH:'inference-lab'},stdio:['ignore','pipe','inherit']});
  let ready='';fixture.stdout.on('data',b=>ready+=b);
  const url=await until(()=>ready.match(/http:\/\/127\.0\.0\.1:\d+\//)?.[0]);
  const chrome=process.env.INFERENCE_LAB_CHROME||'/home/ian/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
  browser=spawn(chrome,['--no-sandbox','--disable-gpu','--no-first-run','--remote-debugging-port=0',`--user-data-dir=${profile}`,url],{detached:true,stdio:['ignore','ignore','pipe']});
  let stderr='';browser.stderr.on('data',b=>stderr+=b);
  const address=await until(()=>stderr.match(/DevTools listening on (ws:\/\/\S+)/)?.[1]);
  const targets=await(await fetch(`http://${new URL(address).host}/json/list`)).json();
  ws=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.addEventListener('open',r,{once:true});ws.addEventListener('error',j,{once:true});});
  let seq=0;const pending=new Map(),exceptions=[];
  ws.addEventListener('message',e=>{const d=JSON.parse(e.data);if(d.id){const p=pending.get(d.id);if(p){clearTimeout(p.timer);pending.delete(d.id);d.error?p.reject(Error(d.error.message)):p.resolve(d.result);}}if(d.method==='Runtime.exceptionThrown')exceptions.push(d.params);});
  const command=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;
   const timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP command deadline'));},3000);
   pending.set(id,{resolve,reject,timer});ws.send(JSON.stringify({id,method,params}));});
  const evaluate=async expression=>{const d=await command('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(d.exceptionDetails)throw Error(JSON.stringify(d.exceptionDetails));return d.result.value;};
  await command('Runtime.enable');await until(()=>evaluate('document.readyState==="complete" && typeof document.getElementById("start")?.onclick==="function"'));
  await evaluate('document.getElementById("start").click()');
  let latest;
  const diag=await until(async()=>{const d=await evaluate('JSON.parse(document.getElementById("diagnostics").textContent||"{}")');latest=d;if(d.connection?.startsWith('failed'))throw Error(JSON.stringify(d));return d.presentationCallbacks>250&&d.currentMediaTime>6.6&&d.bufferedDuration<3?d:null;},15000).catch(error=>{throw Error(`${error.message}: ${JSON.stringify(latest)}`);});
  assert.equal(diag.codec,'avc1.640020');assert.deepEqual(diag.dimensions,[1280,720]);if(process.env.MSE_SMOKE_RESYNC==='1'){
   assert.equal(diag.mediaErrors.length,1);assert.equal(diag.mediaErrors[0].code,'cursor_expired');
   assert.equal(diag.recoveryAttempts,1);assert.equal(diag.recoverySuccesses,1);assert.equal(diag.recoveryGeneration,1);
   assert(diag.cumulativeRecoveryBlackoutMs>0);
  }else assert.equal(diag.mediaErrors.length,0);assert(diag.receivedMediaBytes>0);
  await evaluate('document.getElementById("stop").click()');
  const status=await until(async()=>{const state=await(await fetch(new URL('api/status',url))).json();return state.viewer?null:state;},2000);assert.equal(status.viewer,false);
  assert.equal(await evaluate('document.getElementById("video").hasAttribute("src")'),false);
  assert.equal(exceptions.length,0);
  console.log(JSON.stringify({kind:'original-file MSE smoke, not RTSP or Wi-Fi',codec:diag.codec,dimensions:diag.dimensions,presentationCallbacks:diag.presentationCallbacks,droppedFrames:diag.droppedFrames,receivedMediaBytes:diag.receivedMediaBytes,currentMediaTime:diag.currentMediaTime,bufferedDuration:diag.bufferedDuration,stalls:diag.stalls,recoveryAttempts:diag.recoveryAttempts,recoverySuccesses:diag.recoverySuccesses,recoveryBlackoutMs:diag.cumulativeRecoveryBlackoutMs,maxPresentationInterruptionMs:diag.maxPresentationInterruptionMs,mediaErrors:diag.mediaErrors,viewerReleased:!status.viewer}));
 }finally{
  ws?.close();await reap(browser);await reap(fixture);
  for(const pid of await readdir('/proc')){if(!/^\d+$/.test(pid))continue;
   let command;try{command=await readFile(`/proc/${pid}/cmdline`,'utf8');}catch{continue;}
   if(command.includes(`--user-data-dir=${profile}`))throw Error('Owned Chromium process remains after cleanup');
  }
  await rm(profile,{recursive:true,force:true});
 }
})().catch(e=>{console.error(e.message);process.exitCode=1;});
