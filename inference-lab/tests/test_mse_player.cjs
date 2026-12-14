'use strict';
// Unmodified page scripts in a deterministic DOM/network/clock fixture.
const {test}=require('node:test'),assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs');
const settle=async()=>{await new Promise(r=>setImmediate(r));await new Promise(r=>setImmediate(r));};
function fixture({firstError=null,pressure=false,deferOpen=false,loseResync=false}={}){
 let now=0,timerId=0,latestMS,display,frameId=0,serverGen=0,lease=false,afterFault=false;
 let pendingMedia,closeResolve,openResolve;const timers=new Map(),trace=[],frames=new Map(),events=new Map();
 let range=null,quality={totalVideoFrames:0,droppedVideoFrames:0};
 const elements={start:{disabled:false},stop:{disabled:true},diagnostics:{textContent:''}};
 const video={paused:true,currentTime:0,videoWidth:1280,videoHeight:720,readyState:4,networkState:1,ended:false,
  get buffered(){return {length:range?1:0,start:()=>range[0],end:()=>range[1]};},
  pause(){this.paused=true;},load(){range=null;quality={totalVideoFrames:0,droppedVideoFrames:0};},removeAttribute(){},
  getVideoPlaybackQuality(){return quality;},
  async play(){this.paused=false;events.get('playing')?.();},
  addEventListener(n,fn){events.set(n,fn);},removeEventListener(n,fn){if(events.get(n)===fn)events.delete(n);},
  requestVideoFrameCallback(fn){frames.set(++frameId,fn);return frameId;},cancelVideoFrameCallback(id){frames.delete(id);},
  set src(_){queueMicrotask(()=>latestMS.handlers.get('sourceopen')?.());}};
 elements.video=video;
 class MediaSource{constructor(){latestMS=this;this.handlers=new Map();this.readyState='open';}
  static isTypeSupported(){return true;}addEventListener(n,fn){this.handlers.set(n,fn);}removeEventListener(n){this.handlers.delete(n);}
  addSourceBuffer(){return {};}removeSourceBuffer(){} }
 class Writer{constructor(){this.pending=0;}async append(data){if(data[0]===2)range=[0,1];}async remove(){}close(){}}
 const response=(status,data,headers={})=>{
  const bytes=data===null?null:data instanceof Uint8Array?data:new TextEncoder().encode(JSON.stringify(data));
  return new Response(bytes,{status,headers:{'Content-Length':String(bytes?.length??0),...headers}});
 };
 const okMedia=(cursor,gen)=>response(200,new Uint8Array([2]),{'X-MSE-Generation':String(gen),
  'X-MSE-Sequence':String(cursor+1),'X-MSE-Live-Edge':'1','X-MSE-Start-PTS':'0','X-MSE-Random-Access':'1'});
 const errorResponse=code=>response(409,{error:{code,retained_first:1,retained_last:20,recovery_generation:serverGen,elapsed_ms:now}});
 const fetch=async(path,options={})=>{
  trace.push({path,generation:options.headers?.['X-MSE-Generation']});
  if(path==='/api/open'){assert.equal(lease,false);lease=true;const result=response(200,{token:'private',after:0,codec:'avc1.42C01F',live_edge:1,recovery_generation:0});
   if(deferOpen)return new Promise(resolve=>{openResolve=()=>resolve(result);});return result;}
  if(path==='/api/resync'){assert(lease);const expected=Number(options.headers['X-MSE-Generation']);assert(expected===serverGen||expected===serverGen-1);if(expected===serverGen)serverGen++;afterFault=true;
   if(loseResync){loseResync=false;return new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(new DOMException('timeout','AbortError')),{once:true}));}
   return response(200,{after:10,codec:'avc1.42C01F',live_edge:1,recovery_generation:serverGen});}
  if(path==='/api/close')return new Promise(resolve=>{closeResolve=()=>{lease=false;resolve(response(204,null));};options.signal?.addEventListener('abort',()=>resolve(response(503,{error:{code:'fixture_timeout'}})),{once:true});});
  if(path==='/api/init')return response(200,new Uint8Array([1]),{'X-MSE-Generation':String(serverGen)});
  if(path.startsWith('/api/fragment')){
   const cursor=Number(path.split('=')[1]);
   if(pressure){pressure=false;return errorResponse('request_in_progress');}
   if(firstError){const code=firstError;firstError=null;return errorResponse(code);}
   if(cursor===0||afterFault&&cursor===10)return okMedia(cursor,serverGen);
   return new Promise(resolve=>{pendingMedia={resolve,cursor,gen:serverGen};options.signal.addEventListener('abort',()=>resolve(response(204,null,{'X-MSE-Generation':String(serverGen)})),{once:true});});
  }
  throw Error('Unexpected request');
 };
 const window={MediaSource,MSEWriter:Writer,mseHistoryCutoff:()=>null,addEventListener(){}};
 const context={document:{getElementById:id=>elements[id]},window,MediaSource,fetch,AbortController,DOMException,
  Uint8Array,TextDecoder,performance:{now:()=>now},URL:{createObjectURL:()=> 'blob:fixture',revokeObjectURL(){}},
  setTimeout(fn,delay){const id=++timerId;timers.set(id,{fn,at:now+delay});return id;},clearTimeout(id){timers.delete(id);},
  setInterval(fn){display=fn;return 1;},clearInterval(){},console};
 vm.createContext(context);
 for(const name of ['session.js','player.js'])vm.runInContext(fs.readFileSync('inference-lab/mse_poc/'+name,'utf8'),context);
 return {elements,trace,async start(){await elements.start.onclick();await settle();},
  async advance(ms){now=ms;for(const[id,t]of [...timers])if(t.at<=now){timers.delete(id);t.fn();}await settle();},
  snapshot(){display();return JSON.parse(elements.diagnostics.textContent);},
  frame(ms){now=ms;const pair=[...frames][0];assert(pair);frames.delete(pair[0]);quality.totalVideoFrames++;pair[1](now,{presentedFrames:quality.totalVideoFrames});},
  oldCallback(){return [...frames.values()][0];},
  fault(code){assert(pendingMedia);pendingMedia.resolve(errorResponse(code));},
  resolveOpen(){assert(openResolve);openResolve();},resolveClose(){assert(closeResolve);closeResolve();},get lease(){return lease;}};
}
test('cursor recovery reuses lease; stale callbacks cannot count in new generation',async()=>{
 const f=fixture();await f.start();f.frame(100);const late=f.oldCallback();
 f.fault('cursor_expired');await settle();await f.advance(600);
 const before=f.snapshot().presentationCallbacks;late(700,{presentedFrames:999});assert.equal(f.snapshot().presentationCallbacks,before);
 f.frame(900);const d=f.snapshot();
 assert.equal(d.recoveryGeneration,1);assert.equal(d.recoveryAttempts,1);assert.equal(d.recoverySuccesses,1);
 assert.equal(d.presentationCallbacks,2);assert.equal(d.presentedFrames,2);
 assert.equal(d.cumulativeRecoveryBlackoutMs,800);assert.equal(d.maxPresentationInterruptionMs,800);
 assert.equal(f.trace.filter(x=>x.path==='/api/open').length,1);assert.equal(f.trace.filter(x=>x.path==='/api/close').length,0);
 assert.equal(f.trace.filter(x=>x.path==='/api/resync').length,1);
 const stop=f.elements.stop.onclick();await settle();assert(f.lease);assert.equal(f.elements.start.disabled,true);
 f.resolveClose();await settle();assert.equal(f.lease,false);assert.equal(f.snapshot().connection,'stopped');
});
test('request pressure retries same generation without MSE recovery',async()=>{
 const f=fixture({pressure:true});await f.start();await f.advance(75);f.frame(100);
 const d=f.snapshot();assert.equal(d.requestPressureRetries,1);assert.equal(d.recoveryAttempts,0);
 assert.equal(f.trace.filter(x=>x.path==='/api/resync').length,0);
});
test('cursor ahead is terminal with structured endpoint/cursor, not blind recovery',async()=>{
 const f=fixture({firstError:'cursor_ahead'});await f.start();const d=f.snapshot();
 assert.equal(d.connection,'failed');assert.equal(d.mediaErrors[0].code,'cursor_ahead');
 assert.equal(d.mediaErrors[0].endpoint,'/api/fragment');assert.equal(d.mediaErrors[0].requested_cursor,0);
 assert.equal(d.recoveryAttempts,0);assert(!JSON.stringify(d).includes('private'));
});
test('failed close prevents a new lease claim until acknowledged retry',async()=>{
 const f=fixture();await f.start();f.elements.stop.onclick();await settle();await f.advance(2000);
 assert(f.lease);assert.equal(f.elements.start.disabled,true);assert.match(f.snapshot().connection,/close unacknowledged/);
 // Programmatic Start also awaits close and cannot claim while it is unresolved.
 const start=f.elements.start.onclick();await settle();assert.equal(f.trace.filter(x=>x.path==='/api/open').length,1);
 f.resolveClose();await start;await settle();assert.equal(f.trace.filter(x=>x.path==='/api/open').length,2);
});

test('Stop during pending claim waits for ownership before closing',async()=>{
 const f=fixture({deferOpen:true});await f.start();f.elements.stop.onclick();await settle();
 assert(f.lease);assert.equal(f.trace.filter(x=>x.path==='/api/close').length,0);
 f.resolveOpen();await settle();assert.equal(f.trace.filter(x=>x.path==='/api/close').length,1);
 f.resolveClose();await settle();assert.equal(f.lease,false);assert.equal(f.snapshot().connection,'stopped');
});
test('lost resync response retries the same generation without a new lease',async()=>{
 const f=fixture({loseResync:true});await f.start();f.frame(100);f.fault('cursor_expired');await settle();
 await f.advance(600);await f.advance(5600);await f.advance(6100);f.frame(6200);
 const d=f.snapshot();assert.equal(d.recoveryAttempts,2);assert.equal(d.recoveryFailures,1);assert.equal(d.recoverySuccesses,1);
 assert.equal(d.recoveryGeneration,1);
 assert.deepEqual(f.trace.filter(x=>x.path==='/api/resync').map(x=>x.generation),['0','0']);
 assert.equal(f.trace.filter(x=>x.path==='/api/open').length,1);
});
