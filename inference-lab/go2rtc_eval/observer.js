import {VideoRTC} from './video-rtc.js';
import {Metrics,buffered,initializationCodec} from './metrics.mjs';
import {config} from './run-config.js';

const start=document.querySelector('#start'),stop=document.querySelector('#stop');
const output=document.querySelector('#diagnostics'),download=document.querySelector('#download');
let player=null,metrics=null,frameID=null,timer=null,deadline=null,finishing=false;
let connection='ready',connections=0,opens=0,mediaErrors=0,initValid=null,fragmentValid=null;
let initCodec=null;
let lastBytes=0,lastCallbacks=0,lastSample=0,unpresentedMetadata=null,networkFailures=0;
const samples=[],now=()=>performance.now();
async function control(path,body){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),4000);
 try{const response=await fetch(config.control+path,{method:'POST',mode:'cors',cache:'no-store',
  headers:{'Content-Type':'application/json','X-QA-Session':config.token},body:JSON.stringify(body),signal:controller.signal});
  const value=await response.json();if(!response.ok)throw Error(value.code||'control_failure');return value;
 }finally{clearTimeout(timeout);}
}
function quality(){metrics?.quality(player?.video.getVideoPlaybackQuality?.());}
function observeFrame(){frameID=player.video.requestVideoFrameCallback((time,metadata)=>{
 if(finishing)return;quality();metrics.frame(time,metadata);unpresentedMetadata=metadata.presentedFrames;observeFrame();
});}
class Observed extends VideoRTC {
 oninit(){super.oninit();this.video.muted=true;
  this.video.addEventListener('waiting',()=>metrics.waitingAt(now(),this.video.paused));
  this.video.addEventListener('playing',()=>metrics.playingAt(now()));
  this.video.addEventListener('loadstart',()=>{quality();metrics.event('native_loadstart',now());});
  this.video.addEventListener('error',()=>{mediaErrors++;metrics.event('native_error',now(),{code:this.video.error?.code??null});});
 }
 onconnect(){const connected=super.onconnect();if(connected){
  connections++;connection=connections>1?'reconnecting':'connecting';metrics.event('connection_attempt',now(),{attempt:connections});
  const ws=this.ws;let init=true;
  ws.addEventListener('open',()=>{opens++;connection='receiving';metrics.event('connection_open',now());});
  ws.addEventListener('message',event=>{
   if(finishing||this.ws!==ws)return;
   if(typeof event.data==='string'){
    try{const message=JSON.parse(event.data);if(message.type==='mse')metrics.codec=message.value;
     if(message.type==='error'){mediaErrors++;metrics.event('upstream_error',now());}
    }catch{mediaErrors++;metrics.event('invalid_control_json',now());}
   }else{
    const data=new Uint8Array(event.data),type=data.length>=8?String.fromCharCode(...data.subarray(4,8)):'';
    if(init){init=false;initValid=type==='ftyp';metrics.initBytes+=data.length;initCodec=initializationCodec(event.data);
     if(!initValid){mediaErrors++;metrics.event('unexpected_initialization',now());}
    }else{metrics.mediaBytes+=data.length;if(fragmentValid===null)fragmentValid=type==='moof';}
   }
  });
 }return connected;}
 onopen(){quality();metrics.replacement(now());return super.onopen();}
 onclose(){if(!finishing){quality();connection='reconnecting';metrics.closed(now());}return super.onclose();}
}
customElements.define('qa-go2rtc-video',Observed);
function snapshot(){
 quality();const t=now(),video=player?.video;
 const q=video?.getVideoPlaybackQuality?.();
 return {...metrics.snapshot(t),connection,connectionAttempts:connections,connectionsOpened:opens,mediaErrors,
  dimensions:video?[video.videoWidth,video.videoHeight]:null,currentMediaTime:video?.currentTime??null,
  ...(video?buffered(video):{bufferedDuration:null,receivedEdgeDistance:null}),playbackRate:video?.playbackRate??null,
  playbackState:video?{paused:video.paused,ended:video.ended,readyState:video.readyState}:null,
  nativeQuality:q?{total:q.totalVideoFrames,dropped:q.droppedVideoFrames}:null,
  lastCallbackPresentedFrames:unpresentedMetadata,pendingAppendBytes:null,
  nativeMSE:video?video.currentSrc.startsWith('blob:')&&video.srcObject===null&&player.pc===null:false,
  initializationFtypVerified:initValid,mediaMoofVerified:fragmentValid,
  initializationCodec:initCodec,totalNetworkBandwidth:null,hardwareDecoding:null,
  controlFailures:networkFailures,measurementKind:config.kind,sessionSeconds:config.duration,
  endpoints:{browserOrigin:location.origin,controlOrigin:config.control,
   websocket:new URL('/api/ws?src=qa_preview',location.href).href.replace(/^http/,'ws')},
  transport:config.transport};
}
function sample(){
 if(finishing)return;const value=snapshot(),t=now(),dt=(t-lastSample)/1000;
 value.presentationFPS=(value.presentationCallbacks-lastCallbacks)/dt;
 value.estimatedMediaMbps=(value.receivedMediaBytes-lastBytes)*8/dt/1e6;
 lastBytes=value.receivedMediaBytes;lastCallbacks=value.presentationCallbacks;lastSample=t;
 // Full bounded event history lives once in the final record, not in every row.
 const {events,recoveryOutcomes,...row}=value;samples.push(row);if(samples.length>610)samples.shift();
 window.qaDiagnostics=value;output.textContent=JSON.stringify(value,null,2);
 if(samples.length%5===0)control('/heartbeat',row).catch(()=>{networkFailures++;});
}
function save(result){const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
 const link=document.createElement('a');link.href=url;link.download='go2rtc-'+config.runID+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),2000);}
async function finish(reason){
 if(finishing||!metrics)return;finishing=true;clearInterval(timer);clearTimeout(deadline);
 if(frameID!==null)player.video.cancelVideoFrameCallback(frameID);
 quality();const final=snapshot();metrics.event(reason,now());connection=reason;
 const result={schemaVersion:1,runID:config.runID,startUTC:window.qaStartUTC,kind:config.kind,reason,
  upstreamPlayerSHA256:config.playerSHA256,definitions:{presentation:'requestVideoFrameCallback; not physical-screen proof',
   edge:'received buffered edge minus media time; not source-to-screen latency',
   bitrate:'binary fMP4 media payload excluding init, WS/TCP/SSH overhead',
   recovery:'close to next presentation includes playable old buffer; replacement blackout measured separately',
   unknown:'null means unavailable; private pending append queue is not observable'},
  ...final,connection:reason,events:metrics.events.slice(),samples};
 player.ondisconnect();clearTimeout(player.reconnectTID);player.remove();
 stop.disabled=true;window.qaResult=result;window.qaDiagnostics=result;
 output.textContent=JSON.stringify(result,null,2);save(result);
 download.hidden=false;download.href='#';download.onclick=event=>{event.preventDefault();save(result);};
 try{await control('/evidence',result);output.textContent+='\nServer acknowledged evidence; cleanup underway. Save download, then close this tab.';}
 catch{output.textContent+='\nServer acknowledgement unavailable. Keep the downloaded evidence; server deadline still applies.';}
}
start.onclick=async()=>{
 start.disabled=true;
 try{if(location.origin!==config.browserOrigin)throw Error('browser_origin_mismatch: use '+config.browserOrigin+'/');
  if(!('requestVideoFrameCallback' in HTMLVideoElement.prototype))throw Error('presentation_callbacks_unavailable');
  const permission=await control('/start',{});if(permission.duration!==config.duration)throw Error('duration_mismatch');
  const begin=now();lastSample=begin;metrics=new Metrics(begin);window.qaStartUTC=new Date().toISOString();
  metrics.event('start',begin);player=document.createElement('qa-go2rtc-video');
  player.mode='mse';player.media='video';player.background=false;
  player.src=new URL('/api/ws?src=qa_preview',location.href);document.querySelector('#player').appendChild(player);
  observeFrame();stop.disabled=false;timer=setInterval(sample,1000);deadline=setTimeout(()=>finish('completed_deadline'),config.duration*1000);
 }catch(error){connection='failed_start';output.textContent='Start failed: '+error.message;}
};
stop.onclick=()=>finish('operator_stop');
document.querySelector('#transport').textContent=config.transport;
output.textContent='Ready. Expected page origin: '+config.browserOrigin+'; control endpoint: '+config.control+'. Start begins the full configured measurement.';
window.addEventListener('pagehide',()=>{
 if(!metrics||finishing)return;
 fetch(config.control+'/abandon',{method:'POST',mode:'cors',keepalive:true,
  headers:{'Content-Type':'application/json','X-QA-Session':config.token},body:'{}'}).catch(()=>{});
});
