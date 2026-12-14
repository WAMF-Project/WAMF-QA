'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const {SessionMetrics,closeLease}=require('../mse_poc/session.js');
test('startup, native stalls, recovery blackout and cross-generation gaps stay distinct',()=>{
 let now=0;const m=new SessionMetrics(()=>now);
 now=100;m.presentation();now=200;m.nativeWaiting();now=300;m.nativePlaying();
 now=400;m.presentation();now=500;m.recovery('cursor_expired');
 now=900;assert.equal(m.snapshot().timeWithoutPresentationDuringRecoveryMs,400);
 now=1000;m.presentation();const d=m.snapshot();
 assert.equal(d.startupDelayMs,100);assert.equal(d.stalls,1);assert.equal(d.stallDurationSeconds,.1);
 assert.equal(d.recoveryAttempts,1);assert.equal(d.recoverySuccesses,1);
 assert.equal(d.recoveryDurationMs,500);assert.equal(d.cumulativeRecoveryBlackoutMs,500);
 assert.equal(d.maxPresentationInterruptionMs,600);
});
test('failed attempt followed by success counts one continuous blackout',()=>{
 let now=0;const m=new SessionMetrics(()=>now);m.presentation();now=100;m.recovery('transport_error');
 now=600;m.recovery('request_timeout');now=1000;m.presentation();
 const d=m.snapshot();assert.equal(d.recoveryAttempts,2);assert.equal(d.recoveryFailures,1);
 assert.equal(d.recoverySuccesses,1);assert.equal(d.cumulativeRecoveryBlackoutMs,900);assert.equal(d.maxPresentationInterruptionMs,1000);
});
test('final failure ends recovery blackout; Stop freezes durations',()=>{
 let now=0;const m=new SessionMetrics(()=>now);m.presentation();now=100;m.recovery('transport_error');
 now=500;m.fail();now=1500;let d=m.snapshot();
 assert.equal(d.cumulativeRecoveryBlackoutMs,400);assert.equal(d.finalFailureDurationMs,1000);
 m.end();now=9000;assert.equal(m.snapshot().elapsedMs,1500);
 assert.equal(m.snapshot().finalFailureDurationMs,1000);
});
test('bounded recovery history and cancelled outcome',()=>{
 let now=0;const m=new SessionMetrics(()=>now);
 for(let i=0;i<30;i++){now++;m.recovery('fixture');now++;m.presentation();}
 m.recovery('fixture');m.end();assert.equal(m.snapshot().recoveryCancelled,1);assert.equal(m.events.length,12);
});
test('Stop retains ownership until delayed close acknowledgement',async()=>{
 const s={token:'private',recoveryGeneration:3};let complete;
 const promise=closeLease(s,async(path,options)=>{
  assert.equal(path,'/api/close');assert.equal(options.headers['X-MSE-Generation'],'3');
  return new Promise(r=>{complete=r;});
 });
 assert.equal(s.token,'private');complete({ok:true});await promise;assert.equal(s.token,null);
});
test('close timeout keeps ownership available for explicit retry',async()=>{
 const s={token:'private',recoveryGeneration:1};
 await assert.rejects(closeLease(s,async(_,options)=>new Promise((resolve,reject)=>{
  options.signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true});
 }),10),/aborted/);assert.equal(s.token,'private');
});
test('Stop reconciles a pending resync under the same lease and close deadline',async()=>{
 const s={token:'private',recoveryGeneration:0};const generations=[];
 await closeLease(s,async(_,options)=>{
  generations.push(options.headers['X-MSE-Generation']);
  if(generations.length===1)return {ok:false,status:409,async json(){return {error:{code:'stale_generation',recovery_generation:1}};}};
  return {ok:true};
 });
 assert.deepEqual(generations,['0','1']);assert.equal(s.token,null);
});

test('Stop preserves a growing interruption when recovery is cancelled',()=>{
 let now=0;const m=new SessionMetrics(()=>now);m.presentation();now=100;m.recovery('transport_error');
 now=1000;assert.equal(m.snapshot().maxPresentationInterruptionMs,1000);m.end();now=5000;
 const d=m.snapshot();assert.equal(d.maxPresentationInterruptionMs,1000);
 assert.equal(d.cumulativeRecoveryBlackoutMs,900);assert.equal(d.recoveryCancelled,1);
});
