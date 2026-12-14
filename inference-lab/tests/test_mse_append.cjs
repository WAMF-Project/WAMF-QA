'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {MSEWriter,historyCutoff}=require('../mse_poc/append.js');
class Buffer extends EventTarget{
 updating=false;calls=[];
 appendBuffer(data){this.calls.push(['append',data.byteLength]);this.updating=true;}
 remove(a,b){this.calls.push(['remove',a,b]);this.updating=true;}
 done(){this.updating=false;this.dispatchEvent(new Event('updateend'));}
}
test('append then remove are sequenced with no pending queue',async()=>{
 const b=new Buffer(),w=new MSEWriter(b);const first=w.append(new Uint8Array(10));
 assert.equal(w.pending,10);await assert.rejects(w.append(new Uint8Array(1)),/Concurrent/);
 b.done();await first;assert.equal(w.pending,0);
 const second=w.remove(0,2);b.done();await second;
 assert.deepEqual(b.calls,[['append',10],['remove',0,2]]);
});
test('byte limit rejects before append',async()=>{
 const b=new Buffer(),w=new MSEWriter(b,8);await assert.rejects(w.append(new Uint8Array(9)),/limit/);assert.equal(b.calls.length,0);
});
test('asynchronous append error rejects and detaches listeners',async()=>{
 const b=new Buffer(),w=new MSEWriter(b);const p=w.append(new Uint8Array(1));
 b.dispatchEvent(new Event('error'));await assert.rejects(p,/failed/);assert.equal(w.pending,0);assert.equal(w.cancel,null);
});
test('synchronous quota error is explicit',async()=>{
 const b=new Buffer();b.appendBuffer=()=>{throw Error('QuotaExceededError');};
 const w=new MSEWriter(b);await assert.rejects(w.append(new Uint8Array(1)),/Quota/);assert.equal(w.pending,0);
});
test('close cancels pending operation and prevents future appends',async()=>{
 const b=new Buffer(),w=new MSEWriter(b);const p=w.append(new Uint8Array(1));w.close();
 await assert.rejects(p,/cancelled/);await assert.rejects(w.append(new Uint8Array(1)),/closed/);assert.equal(w.pending,0);
});
test('missing updateend is bounded',async()=>{
 const w=new MSEWriter(new Buffer(),8,10);await assert.rejects(w.append(new Uint8Array(1)),/deadline/);assert.equal(w.pending,0);
});
test('history eviction waits for a usable appended random-access point',()=>{
 assert.equal(historyCutoff([0],4),null);
 assert.equal(historyCutoff([0,6],6.2),null);
 assert.equal(historyCutoff([0,6],6.6),6);
 assert.equal(historyCutoff([0,6,12],12.6),12);
});
