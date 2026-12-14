'use strict';
(() => {
 const video=document.getElementById('video'),output=document.getElementById('diagnostics');
 const startButton=document.getElementById('start'),stopButton=document.getElementById('stop');
 const MAX_BYTES=4*1024*1024,MAX_HISTORY=8,MAX_DURATION=600000;
 let session=null,serial=0,starting=false;
 const record=(list,value)=>{list.push(value);if(list.length>12)list.shift();};
 const error=(code,endpoint=null,cursor=null)=>Object.assign(Error(code),{code,endpoint,requested_cursor:cursor});
 function pause(ms,signal){return new Promise((resolve,reject)=>{
  const clean=()=>{clearTimeout(timer);signal.removeEventListener('abort',abort);};
  const abort=()=>{clean();reject(error('cancelled'));};
  const timer=setTimeout(()=>{clean();resolve();},ms);
  signal.addEventListener('abort',abort,{once:true});if(signal.aborted)abort();
 });}
 function bounds(){let first=null,end=null,duration=0;
  for(let i=0;i<video.buffered.length;i++){first??=video.buffered.start(i);end=video.buffered.end(i);duration+=end-video.buffered.start(i);}
  return {first,end,duration};
 }
 function active(s){if(session!==s||s.abort.signal.aborted)throw error('cancelled');}
 async function request(s,path,{method='GET',ctx=null,limit=MAX_BYTES,control=false}={}){
  const endpoint=path.split('?')[0],cursor=ctx?.after??null,began=performance.now();
  // Pressure retries retain the same cursor/generation; they never rebuild MSE.
  while(true){
   if(!control)active(s);if(ctx?.abort.signal.aborted)throw error('cancelled');
   const controller=new AbortController(),abort=()=>controller.abort();
   if(!control)s.abort.signal.addEventListener('abort',abort,{once:true});ctx?.abort.signal.addEventListener('abort',abort,{once:true});
   const timer=setTimeout(abort,Math.max(1,5000-(performance.now()-began)));
   let reader,result,retry=false;
   try{
    const headers=s.token?{'X-MSE-Viewer':s.token,'X-MSE-Generation':String(ctx?.generation??s.recoveryGeneration)}:{};
    const response=await fetch(path,{method,headers,signal:controller.signal,cache:'no-store'});
    const declared=response.headers.get('Content-Length'),max=response.ok?limit:8192;
    if(declared===null||!/^\d+$/.test(declared)||Number(declared)>max)throw error('invalid_response',endpoint,cursor);
    const size=Number(declared),data=new Uint8Array(size);let at=0;
    if(response.body){reader=response.body.getReader();while(true){const {value,done}=await reader.read();if(done)break;if(at+value.length>size)throw error('invalid_response',endpoint,cursor);data.set(value,at);at+=value.length;}}
    if(at!==size)throw error('invalid_response',endpoint,cursor);
    if(!control)active(s);
    if(ctx&&(s.ctx!==ctx||ctx.abort.signal.aborted||ctx.generation!==s.recoveryGeneration))throw error('cancelled');
    if(!response.ok){
     let info;try{info=JSON.parse(new TextDecoder().decode(data)).error;}catch{throw error('invalid_response',endpoint,cursor);}
     // Whitelist context; never retain arbitrary server text, URL queries or tokens.
     const problem=error(typeof info?.code==='string'?info.code:'http_error',endpoint,cursor);
     for(const key of ['retained_first','retained_last','recovery_generation','elapsed_ms'])problem[key]=info?.[key]??null;
     problem.status=response.status;
     if(problem.code==='request_in_progress'&&performance.now()-began<4900){s.stats.requestPressureRetries++;record(s.stats.requestEvents,diagnostic(s,problem));retry=true;}
     else throw problem;
    }else{
     if(ctx&&response.headers.get('X-MSE-Generation')!==String(ctx.generation))throw error('stale_response',endpoint,cursor);
     result={response,data};
    }
   }catch(problem){
    if(problem.name==='AbortError')throw error('request_timeout',endpoint,cursor);
    if(problem instanceof TypeError)throw error('transport_error',endpoint,cursor);
    throw problem;
   }finally{
    if(reader){try{await reader.cancel();}catch{}reader.releaseLock();}
    clearTimeout(timer);s.abort.signal.removeEventListener('abort',abort);ctx?.abort.signal.removeEventListener('abort',abort);
   }
   if(!retry)return result;
   await pause(75,s.abort.signal);
   if(performance.now()-began>=5000)throw error('request_in_progress',endpoint,cursor);
  }
 }
 async function json(s,path,method='POST',control=false){const {data}=await request(s,path,{method,limit:8192,control});return JSON.parse(new TextDecoder().decode(data));}
 function quality(ctx){const q=video.getVideoPlaybackQuality?.();if(!q)return;
  ctx.s.stats.droppedFrames+=Math.max(0,q.droppedVideoFrames-ctx.dropped);ctx.dropped=q.droppedVideoFrames;
  if(!video.requestVideoFrameCallback){const count=q.totalVideoFrames-q.droppedVideoFrames;ctx.s.stats.presentedFrames+=Math.max(0,count-ctx.presented);ctx.presented=count;}
 }
 function dispose(ctx){
  if(!ctx||ctx.disposed)return;ctx.disposed=true;quality(ctx);ctx.s.metrics.nativePlaying();
  ctx.abort.abort();ctx.writer?.close();ctx.cancelOpen?.();
  if(ctx.callbackId!==undefined&&video.cancelVideoFrameCallback)video.cancelVideoFrameCallback(ctx.callbackId);
  for(const [name,fn]of ctx.events)video.removeEventListener(name,fn);
  video.pause();video.removeAttribute('src');video.load();
  if(ctx.url)URL.revokeObjectURL(ctx.url);
  if(ctx.ms?.readyState==='open'){try{if(ctx.sb?.updating)ctx.sb.abort();ctx.ms.removeSourceBuffer(ctx.sb);}catch{}}
  ctx.sb=null;ctx.ms=null;ctx.writer=null;
 }
 async function stop(){
  const s=session;if(!s)return true;
  s.abort.abort();dispose(s.ctx);s.ctx=null;s.metrics.end();s.stats.connection='closing';
  startButton.disabled=true;stopButton.disabled=true;
  try{
   // An initial claim already sent must resolve before close: aborting it could
   // leave an unidentifiable lease, then falsely report successful Stop.
   if(s.opening)await s.opening.catch(()=>{});
   if(s.openUnknownAt!==undefined&&!s.token&&performance.now()-s.openUnknownAt<15000)throw error('open_ownership_unknown');
   await window.closeMSELease(s);s.stats.connection='stopped';if(session===s)startButton.disabled=false;return true;
  }
  catch(problem){record(s.stats.mediaErrors,{code:problem.code??'close_unacknowledged',endpoint:problem.code==='open_ownership_unknown'?'/api/open':'/api/close',elapsedMs:performance.now()-s.begin});
   s.stats.connection='close unacknowledged; press Stop to retry';if(session===s)stopButton.disabled=false;return false;}
 }
 function observe(ctx){const s=ctx.s;
  const event=(name,fn)=>{ctx.events.push([name,fn]);video.addEventListener(name,fn);};
  event('waiting',()=>{if(ctx.started&&!video.paused)s.metrics.nativeWaiting();});
  event('playing',()=>{ctx.started=true;s.metrics.nativePlaying();if(!video.requestVideoFrameCallback)s.metrics.presentation();});
  event('error',()=>{ctx.mediaFailed=true;ctx.nativeErrorCode=video.error?.code??null;});
  if(video.requestVideoFrameCallback){const frame=(now,metadata)=>{
   if(session!==s||s.ctx!==ctx||ctx.abort.signal.aborted||ctx.generation!==s.recoveryGeneration)return;
   s.stats.presentationCallbacks++;s.stats.presentedFrames+=Math.max(0,metadata.presentedFrames-ctx.presented);ctx.presented=metadata.presentedFrames;
   if(ctx.lastPresentation!==null)s.stats.callbackGapMaxMs=Math.max(s.stats.callbackGapMaxMs,now-ctx.lastPresentation);
   ctx.lastPresentation=now;s.metrics.presentation();
   ctx.callbackId=video.requestVideoFrameCallback(frame);
  };ctx.callbackId=video.requestVideoFrameCallback(frame);}
 }
 async function play(s,info){
  active(s);
  const ctx={s,generation:s.recoveryGeneration,after:info.after,abort:new AbortController(),events:[],
   randomAccess:[],first:true,started:false,stallAt:null,lastSeek:-Infinity,presented:0,dropped:0,lastPresentation:null};s.ctx=ctx;
  s.stats.codec=info.codec;s.stats.serverLiveEdge=info.live_edge;
  const type=`video/mp4; codecs="${info.codec}"`;
  if(!window.MediaSource||!MediaSource.isTypeSupported(type))throw error('unsupported_codec');
  ctx.ms=new MediaSource();ctx.url=URL.createObjectURL(ctx.ms);
  await new Promise((resolve,reject)=>{
   const clean=()=>{clearTimeout(timer);ctx.ms?.removeEventListener('sourceopen',opened);ctx.cancelOpen=null;};
   const opened=()=>{clean();resolve();};ctx.cancelOpen=()=>{clean();reject(error('cancelled'));};
   const timer=setTimeout(()=>{clean();reject(error('media_open_timeout'));},5000);
   ctx.ms.addEventListener('sourceopen',opened,{once:true});video.src=ctx.url;
  });
  active(s);if(ctx.abort.signal.aborted)throw error('cancelled');
  ctx.sb=ctx.ms.addSourceBuffer(type);ctx.sb.mode='segments';ctx.writer=new window.MSEWriter(ctx.sb);observe(ctx);
  const init=await request(s,'/api/init',{ctx,limit:1024*1024});s.stats.receivedInitBytes+=init.data.length;await ctx.writer.append(init.data);
  s.stats.connection=s.metrics.attempt?'recovering':'receiving';
  while(true){
   active(s);if(ctx.mediaFailed)throw Object.assign(error('native_media_error'),{nativeCode:ctx.nativeErrorCode});
   if(performance.now()-s.begin>MAX_DURATION)throw error('session_deadline');
   const b=bounds();
   if(b.first!==null&&video.currentTime-b.first>3.5){const cut=window.mseHistoryCutoff(ctx.randomAccess,video.currentTime);
    if(cut!==null&&cut>b.first){await ctx.writer.remove(b.first,cut);ctx.randomAccess=ctx.randomAccess.filter(p=>p>=cut);}}
   const item=await request(s,`/api/fragment?after=${ctx.after}`,{ctx});
   if(item.response.status===204){await pause(75,s.abort.signal);continue;}
   const seq=Number(item.response.headers.get('X-MSE-Sequence')),edge=Number(item.response.headers.get('X-MSE-Live-Edge')),pts=Number(item.response.headers.get('X-MSE-Start-PTS'));
   if(!Number.isSafeInteger(seq)||seq!==ctx.after+1||!Number.isFinite(edge)||!Number.isFinite(pts))throw error('invalid_fragment_metadata');
   if(ctx.first&&item.response.headers.get('X-MSE-Random-Access')!=='1')throw error('missing_random_access');
   ctx.first=false;s.stats.serverLiveEdge=edge;s.stats.receivedMediaBytes+=item.data.length;
   await ctx.writer.append(item.data);ctx.after=seq;
   if(item.response.headers.get('X-MSE-Random-Access')==='1'){ctx.randomAccess.push(pts);if(ctx.randomAccess.length>120)throw error('recovery_point_limit');}
   const appended=bounds();if(appended.duration>MAX_HISTORY)throw error('playback_history_limit');
   if(!ctx.started&&appended.end!==null&&edge-appended.end<.5&&appended.duration>.25){
    video.currentTime=Math.max(appended.first,appended.end-.35);
    let timer;try{await Promise.race([video.play(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(error('play_start_timeout')),5000);})]);}finally{clearTimeout(timer);}ctx.started=true;
   }
   if(ctx.started&&appended.end-video.currentTime>2){
    if(performance.now()-ctx.lastSeek<3000)throw error('playback_behind');
    video.currentTime=Math.max(appended.first,appended.end-.35);ctx.lastSeek=performance.now();record(s.stats.recoveries,{type:'seek',elapsedMs:performance.now()-s.begin});
   }
   if(ctx.started&&edge-(appended.end??0)>3)throw error('playback_behind');
   s.stats.connection=s.metrics.attempt?'recovering':ctx.started?'playing':'catching up from IDR';
  }
 }
 function diagnostic(s,problem){const d={code:problem.code??'media_operation_failed',endpoint:problem.endpoint??null,
  requested_cursor:problem.requested_cursor??null,recovery_generation:s.recoveryGeneration,server_recovery_generation:problem.recovery_generation??null,elapsedMs:performance.now()-s.begin};
  for(const key of ['status','retained_first','retained_last','elapsed_ms','nativeCode'])if(problem[key]!==undefined)d[key]=problem[key];
  return d;
 }
 async function run(s){
  let info;
  try{
   s.opening=json(s,'/api/open','POST',true).then(result=>{
    s.token=result.token;s.recoveryGeneration=result.recovery_generation;return result;
   }).catch(problem=>{
    if(['request_timeout','transport_error'].includes(problem.code))s.openUnknownAt=performance.now();
    throw problem;
   });
   info=await s.opening;active(s);
  }
  catch(problem){if(session===s&&!s.abort.signal.aborted){record(s.stats.mediaErrors,diagnostic(s,problem));s.metrics.fail();s.stats.connection='failed';startButton.disabled=false;stopButton.disabled=false;}return;}
  let resync=false;
  while(!s.abort.signal.aborted){
   try{
    if(resync){info=await json(s,'/api/resync');active(s);if(info.recovery_generation!==s.recoveryGeneration+1)throw error('invalid_recovery_generation');s.recoveryGeneration=info.recovery_generation;}
    await play(s,info);return;
   }catch(problem){
    if(session!==s||s.abort.signal.aborted)return;
    if(problem.code==='session_deadline'){
     record(s.stats.recoveries,{type:'session_deadline',elapsedMs:performance.now()-s.begin});
     if(await stop())s.stats.connection='completed deadline';return;
    }
    record(s.stats.mediaErrors,diagnostic(s,problem));
    const recoverable=['cursor_expired','transport_error','request_timeout','playback_behind'].includes(problem.code);
    if(!recoverable||s.metrics.attempts>=2||performance.now()-s.begin>=MAX_DURATION){dispose(s.ctx);s.ctx=null;s.metrics.fail();s.stats.connection='failed';startButton.disabled=true;stopButton.disabled=false;return;}
    s.metrics.recovery(problem.code);dispose(s.ctx);s.ctx=null;s.stats.connection='recovering';resync=true;
    record(s.stats.recoveries,{type:'atomic_resync',code:problem.code,generation:s.recoveryGeneration,elapsedMs:performance.now()-s.begin});
    await pause(500,s.abort.signal).catch(()=>{});
   }
  }
 }
 async function start(){
  if(starting)return;starting=true;
  try{
   if(session&&!await stop())return;
   const begin=performance.now();session={id:++serial,begin,token:null,recoveryGeneration:0,abort:new AbortController(),ctx:null,
    metrics:new window.SessionMetrics(),stats:{connection:'opening',codec:null,receivedMediaBytes:0,receivedInitBytes:0,presentationCallbacks:0,
     presentedFrames:0,droppedFrames:0,callbackGapMaxMs:0,mediaErrors:[],recoveries:[],serverLiveEdge:null,requestPressureRetries:0,requestEvents:[]},lastBytes:0,lastFrames:0,lastSample:begin};
   startButton.disabled=true;stopButton.disabled=false;const own=session;run(own).catch(()=>{
    if(session===own&&!own.abort.signal.aborted){dispose(own.ctx);own.ctx=null;own.metrics.fail();
     record(own.stats.mediaErrors,{code:'unexpected_player_error',elapsedMs:performance.now()-own.begin});
     own.stats.connection='failed';startButton.disabled=true;stopButton.disabled=false;}
   });
  }finally{starting=false;}
 }
 const display=setInterval(()=>{
  const s=session;if(!s){output.textContent=JSON.stringify({connection:'stopped'});return;}
  if(s.ctx)quality(s.ctx);
  const now=performance.now(),b=bounds(),seconds=Math.max(.001,(now-s.lastSample)/1000);
  output.textContent=JSON.stringify({...s.stats,...s.metrics.snapshot(),recoveryGeneration:s.recoveryGeneration,
   dimensions:[video.videoWidth,video.videoHeight],playback:{paused:video.paused,ended:video.ended,readyState:video.readyState,networkState:video.networkState},
   currentMediaTime:video.currentTime,bufferedDuration:b.duration,receivedLiveEdgeDistance:b.end===null?null:b.end-video.currentTime,
   serverMediaEdgeDistance:s.stats.serverLiveEdge===null?null:s.stats.serverLiveEdge-video.currentTime,
   estimatedMediaMbitPerSecond:(s.stats.receivedMediaBytes-s.lastBytes)*8/seconds/1e6,
   presentationCallbackFPS:video.requestVideoFrameCallback?(s.stats.presentationCallbacks-s.lastFrames)/seconds:null,
   pendingAppendBytes:s.ctx?.writer?.pending??0,presentationTimingMethod:video.requestVideoFrameCallback?'requestVideoFrameCallback':'playing event proxy',presentationCallbackSupported:!!video.requestVideoFrameCallback},null,2);
  s.lastBytes=s.stats.receivedMediaBytes;s.lastFrames=s.stats.presentationCallbacks;s.lastSample=now;
 },1000);
 startButton.onclick=start;stopButton.onclick=()=>{stop();};
 window.addEventListener('pagehide',()=>{
  const s=session;if(!s)return;s.abort.abort();dispose(s.ctx);s.metrics.end();clearInterval(display);
  if(s.token)fetch('/api/close',{method:'POST',headers:{'X-MSE-Viewer':s.token,'X-MSE-Generation':String(s.recoveryGeneration)},keepalive:true}).catch(()=>{});
 },{once:true});
})();
