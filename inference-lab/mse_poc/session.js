'use strict';
// Constant-space session measurements. All times are browser monotonic milliseconds.
class SessionMetrics {
 constructor(clock=()=>performance.now()) {
  this.clock=clock;this.begin=clock();this.first=null;this.last=null;this.ended=null;
  this.attempt=null;this.blackout=null;this.blackoutMs=0;this.maxInterruptionMs=0;
  this.attempts=0;this.succeeded=0;this.failed=0;this.cancelled=0;this.recoveryMs=0;this.events=[];
  this.nativeAt=null;this.nativeMs=0;this.stalls=0;this.failureAt=null;
 }
 event(value){this.events.push(value);if(this.events.length>12)this.events.shift();}
 nativeWaiting(){if(this.nativeAt===null&&!this.attempt){this.nativeAt=this.clock();this.stalls++;}}
 nativePlaying(){if(this.nativeAt!==null){this.nativeMs+=this.clock()-this.nativeAt;this.nativeAt=null;}}
 recovery(code){
  this.nativePlaying();this.finishAttempt('failed');this.attempts++;
  this.attempt={at:this.clock(),code};this.blackout??=this.clock();
 }
 finishAttempt(outcome){
  if(!this.attempt)return;
  const durationMs=this.clock()-this.attempt.at;this.recoveryMs+=durationMs;
  if(outcome==='success')this.succeeded++;else if(outcome==='cancelled')this.cancelled++;else this.failed++;
  this.event({type:'recovery',code:this.attempt.code,outcome,durationMs,elapsedMs:this.clock()-this.begin});
  this.attempt=null;
 }
 presentation(){
  const now=this.clock();this.first??=now;
  if(this.last!==null)this.maxInterruptionMs=Math.max(this.maxInterruptionMs,now-this.last);
  this.last=now;
  if(this.attempt)this.finishAttempt('success');
  if(this.blackout!==null){this.blackoutMs+=now-this.blackout;this.blackout=null;}
 }
 fail(){
  this.nativePlaying();this.finishAttempt('failed');this.failureAt??=this.clock();
  if(this.blackout!==null){
   this.blackoutMs+=this.clock()-this.blackout;this.blackout=null;
   if(this.last!==null)this.maxInterruptionMs=Math.max(this.maxInterruptionMs,this.clock()-this.last);
  }
 }
 end(){
  if(this.ended!==null)return;
  this.nativePlaying();this.finishAttempt('cancelled');
  if(this.blackout!==null){
   this.blackoutMs+=this.clock()-this.blackout;this.blackout=null;
   if(this.last!==null)this.maxInterruptionMs=Math.max(this.maxInterruptionMs,this.clock()-this.last);
  }
  this.ended=this.clock();
 }
 snapshot(){
  const now=this.ended??this.clock();
  return {elapsedMs:now-this.begin,startupDelayMs:this.first===null?null:this.first-this.begin,
   startupWaitingMs:this.first===null?(this.failureAt??now)-this.begin:0,recoveryAttempts:this.attempts,
   recoverySuccesses:this.succeeded,recoveryFailures:this.failed,recoveryCancelled:this.cancelled,
   recoveryDurationMs:this.recoveryMs+(this.attempt?now-this.attempt.at:0),
   timeWithoutPresentationDuringRecoveryMs:this.blackout===null?0:now-this.blackout,
   cumulativeRecoveryBlackoutMs:this.blackoutMs+(this.blackout===null?0:now-this.blackout),
   maxPresentationInterruptionMs:Math.max(this.maxInterruptionMs,
    this.last!==null&&this.blackout!==null?now-this.last:0),
   stalls:this.stalls,stallDurationSeconds:(this.nativeMs+(this.nativeAt===null?0:now-this.nativeAt))/1000,
   finalFailureDurationMs:this.failureAt===null?0:now-this.failureAt,recoveryEvents:this.events.slice()};
 }
}
async function closeLease(session,fetcher=fetch,timeoutMs=2000) {
 if(!session.token)return true;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeoutMs);
 try{
  for(let attempt=0;attempt<2;attempt++){
   const response=await fetcher('/api/close',{method:'POST',headers:{'X-MSE-Viewer':session.token,
    'X-MSE-Generation':String(session.recoveryGeneration)},signal:controller.signal,cache:'no-store'});
   if(response.ok){session.token=null;return true;}
   // Stop may race an already accepted resync. Reconcile only this same lease,
   // under the same total two-second deadline; never acquire a different lease.
   if(attempt===0&&response.status===409){
    const info=(await response.json()).error;
    if(info?.code==='stale_generation'&&Number.isSafeInteger(info.recovery_generation)
       &&info.recovery_generation>session.recoveryGeneration){session.recoveryGeneration=info.recovery_generation;continue;}
   }
   throw Error('Close acknowledgement rejected');
  }
 }finally{clearTimeout(timer);}
}
if(typeof module!=='undefined')module.exports={SessionMetrics,closeLease};
else {window.SessionMetrics=SessionMetrics;window.closeMSELease=closeLease;}
