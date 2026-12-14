import assert from 'node:assert/strict';
import test from 'node:test';
import {Counter,Metrics,buffered,initializationCodec} from '../go2rtc_eval/metrics.mjs';

test('native counters accumulate deltas and observed resource resets',()=>{
 const c=new Counter();for(const n of [3,5,5,0,2,4])c.observe(n);
 assert.equal(c.total,9);assert.equal(c.resets,1);assert.equal(c.observe(undefined),null);
});
test('startup, native waiting and callback gaps remain separate',()=>{
 const m=new Metrics(100);m.waitingAt(200,false);m.frame(300,{presentedFrames:2});
 m.frame(333,{presentedFrames:3});m.waitingAt(350,false);m.playingAt(450);
 const r=m.snapshot(500);assert.equal(r.startupDelayMs,200);assert.equal(r.nativeStalls,1);
 assert.equal(r.nativeStallDurationMs,100);assert.equal(r.maxPresentationInterruptionMs,33);
 assert.equal(r.presentedFrames,3);assert.equal(r.droppedFrames,null);
});
test('quality totals are independent from callback totals',()=>{
 const m=new Metrics(0);m.quality({totalVideoFrames:15,droppedVideoFrames:3});m.frame(500,{presentedFrames:10});
 assert.equal(m.snapshot(500).droppedFrames,3);assert.equal(m.callbacks,1);assert.equal(m.presented.total,10);
 m.quality({totalVideoFrames:0,droppedVideoFrames:0});m.quality({totalVideoFrames:4,droppedVideoFrames:1});
 assert.equal(m.snapshot(600).nativeTotalFrames,19);assert.equal(m.snapshot(600).droppedFrames,4);
});
test('old buffered presentation during reconnect is not counted as blackout',()=>{
 const m=new Metrics(0);m.frame(100,{presentedFrames:1});m.closed(200);
 m.frame(300,{presentedFrames:2});assert.equal(m.recoverySuccesses,0);
 m.replacement(500);m.frame(800,{presentedFrames:1});const r=m.snapshot(900);
 assert.equal(r.recoveryAttempts,1);assert.equal(r.recoverySuccesses,1);
 assert.equal(r.replacementBlackoutMs,300);assert.equal(r.maxRecoveryPresentationGapMs,500);
 assert.equal(r.presentationCallbacks,3);assert.equal(r.presentedFrames,3);
});
test('pending recovery and diagnostic storage remain bounded',()=>{
 const m=new Metrics(0);m.frame(1,{presentedFrames:1});m.closed(10);m.replacement(20);
 for(let i=0;i<100;i++)m.event('fixture',i);assert.equal(m.events.length,24);
 assert.equal(m.snapshot(120).replacementBlackoutMs,100);assert.equal(m.snapshot(120).pendingRecovery,true);
});
test('buffered ranges and unavailable received edge',()=>{
 const v={currentTime:3,buffered:{length:2,start:i=>[0,4][i],end:i=>[2,6][i]}};
 assert.deepEqual(buffered(v),{bufferedDuration:4,receivedEdgeDistance:3});
 v.buffered.length=0;assert.deepEqual(buffered(v),{bufferedDuration:0,receivedEdgeDistance:null});
});
test('initialization reports actual avcC separately from sanitized MIME',()=>{
 const bytes=new Uint8Array([0,0,0,12,97,118,99,67,1,0x42,0xc0,0x1f]);
 assert.equal(initializationCodec(bytes.buffer),'avc1.42C01F');
 assert.equal(initializationCodec(bytes.buffer.slice(0,11)),null);
 bytes[3]=99;assert.equal(initializationCodec(bytes.buffer),null);
});
