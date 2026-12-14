'use strict';
// One operation at a time; no append queue. Also usable in Node's built-in tests.
class MSEWriter {
 constructor(buffer, maxBytes=4*1024*1024, timeoutMs=5000) {
  this.buffer=buffer; this.maxBytes=maxBytes; this.timeoutMs=timeoutMs;
  this.pending=0; this.cancel=null; this.closed=false;
 }
 operation(action, bytes=0) {
  if(this.closed) return Promise.reject(Error('Writer closed'));
  if(this.cancel || this.buffer.updating) return Promise.reject(Error('Concurrent SourceBuffer operation'));
  if(bytes>this.maxBytes) return Promise.reject(Error('Pending append byte limit exceeded'));
  this.pending=bytes;
  return new Promise((resolve,reject)=>{
   let timer;
   const clean=()=>{clearTimeout(timer); for(const [name,fn] of [['updateend',done],['error',fail],['abort',fail]])this.buffer.removeEventListener(name,fn);this.pending=0;this.cancel=null;};
   const done=()=>{clean();resolve();};
   const fail=()=>{clean();reject(Error('SourceBuffer operation failed or aborted'));};
   this.cancel=()=>{clean();reject(Error('SourceBuffer operation cancelled'));};
   for(const [name,fn] of [['updateend',done],['error',fail],['abort',fail]])this.buffer.addEventListener(name,fn);
   timer=setTimeout(()=>{clean();reject(Error('SourceBuffer operation deadline exceeded'));},this.timeoutMs);
   try{action();}catch(error){clean();reject(error);}
  });
 }
 append(data){return this.operation(()=>this.buffer.appendBuffer(data),data.byteLength);}
 remove(start,end){return this.operation(()=>this.buffer.remove(start,end));}
 close(){this.closed=true;this.cancel?.();}
}
// Removing inside a long GOP can evict dependent frames through the NEXT RAP.
// Only trim at an already appended recovery point behind the playhead.
function historyCutoff(points,time){return points.filter(p=>p>0&&p<=time-.5).at(-1)??null;}
if(typeof module!=='undefined')module.exports={MSEWriter,historyCutoff};
else {window.MSEWriter=MSEWriter;window.mseHistoryCutoff=historyCutoff;}
