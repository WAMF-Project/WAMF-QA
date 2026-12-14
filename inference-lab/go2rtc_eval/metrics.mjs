// Passive measurement only. No changes to upstream append/catch-up/recovery.
export class Counter {
 constructor(){this.last=0;this.total=0;this.resets=0;}
 observe(value){if(!Number.isFinite(value)||value<0)return null;
  if(value<this.last){this.resets++;this.total+=value;}else this.total+=value-this.last;
  this.last=value;return this.total;}
}
export class Metrics {
 constructor(begin=performance.now()){
  this.begin=begin;this.presented=new Counter();this.dropped=new Counter();this.nativeTotal=new Counter();
  this.callbacks=0;this.first=null;this.last=null;this.maxGap=0;this.stalls=0;this.stallMs=0;
  this.waiting=null;this.attempt=null;this.recoveryAttempts=0;this.recoverySuccesses=0;
  this.blackoutMs=0;this.maxRecoveryGapMs=0;this.events=[];this.outcomes=[];
  this.mediaBytes=0;this.initBytes=0;this.codec=null;this.qualityAvailable=false;
 }
 event(type,now,context={}){this.events.push({type,elapsedMs:now-this.begin,...context});if(this.events.length>24)this.events.shift();}
 quality(q){if(!q)return;this.qualityAvailable=true;this.dropped.observe(q.droppedVideoFrames);this.nativeTotal.observe(q.totalVideoFrames);}
 frame(now,m){this.callbacks++;this.presented.observe(m.presentedFrames);
  if(this.first===null)this.first=now;
  if(this.last!==null)this.maxGap=Math.max(this.maxGap,now-this.last);
  if(this.attempt?.replacementAt!==undefined){
   const r={closeToPresentationMs:now-this.attempt.closedAt,replacementToPresentationMs:now-this.attempt.replacementAt,
    presentationGapMs:this.last===null?null:now-this.last};
   this.blackoutMs+=r.replacementToPresentationMs;this.maxRecoveryGapMs=Math.max(this.maxRecoveryGapMs,r.presentationGapMs??0);
   this.recoverySuccesses++;this.outcomes.push(r);if(this.outcomes.length>24)this.outcomes.shift();
   this.event('recovery_presented',now,r);this.attempt=null;
  }this.last=now;
 }
 closed(now){if(!this.attempt){this.recoveryAttempts++;this.attempt={closedAt:now};}this.event('connection_closed',now);}
 replacement(now){if(this.attempt){this.attempt.replacementAt=now;this.event('media_replacement',now);}}
 waitingAt(now,paused){if(this.first!==null&&!paused&&this.waiting===null){this.stalls++;this.waiting=now;}}
 playingAt(now){if(this.waiting!==null){this.stallMs+=now-this.waiting;this.waiting=null;}}
 snapshot(now){return {elapsedMs:now-this.begin,presentationCallbacks:this.callbacks,presentedFrames:this.presented.total,
  droppedFrames:this.qualityAvailable?this.dropped.total:null,nativeTotalFrames:this.qualityAvailable?this.nativeTotal.total:null,
  nativeCounterResets:this.qualityAvailable?this.dropped.resets+this.nativeTotal.resets:null,
  startupDelayMs:this.first===null?null:this.first-this.begin,maxPresentationInterruptionMs:this.maxGap,
  nativeStalls:this.stalls,nativeStallDurationMs:this.stallMs+(this.waiting===null?0:now-this.waiting),
  recoveryAttempts:this.recoveryAttempts,recoverySuccesses:this.recoverySuccesses,pendingRecovery:this.attempt!==null,
  replacementBlackoutMs:this.blackoutMs+(this.attempt?.replacementAt===undefined?0:now-this.attempt.replacementAt),
  maxRecoveryPresentationGapMs:this.maxRecoveryGapMs,receivedMediaBytes:this.mediaBytes,initializationBytes:this.initBytes,
  codec:this.codec,events:this.events.slice(),recoveryOutcomes:this.outcomes.slice()};}
}
export function buffered(video){let duration=0,edge=null;for(let i=0;i<video.buffered.length;i++){
 duration+=video.buffered.end(i)-video.buffered.start(i);edge=video.buffered.end(i);}
 return {bufferedDuration:duration,receivedEdgeDistance:edge===null?null:edge-video.currentTime};}

// Passive initialization diagnostic, not a media fragment parser or muxer.
// Require one bounded avcC candidate, configurationVersion=1, and valid box size.
export function initializationCodec(buffer){
 const bytes=new Uint8Array(buffer),view=new DataView(buffer),found=[];
 if(bytes.length>1024*1024)return null;
 for(let i=4;i+8<=bytes.length;i++){
  if(bytes[i]!==97||bytes[i+1]!==118||bytes[i+2]!==99||bytes[i+3]!==67||bytes[i+4]!==1)continue;
  const size=view.getUint32(i-4);if(size<12||i-4+size>bytes.length)continue;
  found.push('avc1.'+Array.from(bytes.subarray(i+5,i+8),b=>b.toString(16).padStart(2,'0')).join('').toUpperCase());
 }return found.length===1?found[0]:null;
}
