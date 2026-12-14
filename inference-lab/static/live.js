'use strict';
(() => {
 const el=id=>document.getElementById(id),ns='http://www.w3.org/2000/svg';
 let region=null,active=false,displayed=null,drag=null,session=null,statusData=null,hydrated=false;
 let version=0,controller=null,lastFrame=0,lastMode='',lastSession=null;
 let canvas=el('live-canvas');
 if(!canvas){canvas=document.createElement('canvas');canvas.id='live-canvas';canvas.hidden=true;el('live-frame').insertBefore(canvas,el('live-overlay'));}
 el('live-image').hidden=true;
 const context=canvas.getContext('2d',{alpha:false});
 let previewTimes=[],displayedAt=0,frameAge=0,overlayAge=0,fetchMs=0,decodeMs=0;
 const stats=window.labPreviewStats={displayed:0,requests:0,fps:0,mode:'live',previewAgeMs:null,overlayAgeMs:null};
 async function call(path,data){const r=await fetch('/api/live/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const d=await r.json();if(!r.ok)throw Error(d.error?.message||r.status);return d;}
 function report(e){el('live-error').textContent=e.message;}
 function classSummary(){const n=el('live-classes').selectedOptions.length;el('class-summary').textContent=`Target classes · ${n===el('live-classes').options.length?'all':n} selected`;}
 function values(){return {fps:Number(el('live-fps').value),threshold:Number(el('live-threshold').value),classes:Array.from(el('live-classes').selectedOptions,o=>Number(o.value)),region:el('live-region-mode').value==='region'?region:null,preview_fps:Number(el('preview-fps').value),nms_iou:el('nms-mode').value==='on'?Number(el('nms-iou').value):null};}
 function shape(tag,attrs,text){const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text)e.textContent=text;return e;}
 function draw(){const s=el('live-overlay');s.replaceChildren();if(!displayed)return;const w=displayed.width,h=displayed.height;s.setAttribute('viewBox',`0 0 ${w} ${h}`);s.setAttribute('preserveAspectRatio','none');
  const age=overlayAge+performance.now()-displayedAt,valid=displayed.overlay_exact||age<=displayed.overlay_max_age_ms;
  for(const d of valid?displayed.detections:[]){const b=d.box_pixels;s.append(shape('rect',b));s.append(shape('text',{x:b.x+3,y:Math.max(h/30,b.y+h/30),'font-size':w/45},`${d.label} ${(d.confidence*100).toFixed(2)}%`));}
  const r=drag?[Math.min(drag[0],drag[2]),Math.min(drag[1],drag[3]),Math.max(drag[0],drag[2]),Math.max(drag[1],drag[3])]:region;
  if(r&&el('live-region-mode').value==='region')s.append(shape('rect',{x:r[0]*w,y:r[1]*h,width:(r[2]-r[0])*w,height:(r[3]-r[1])*h,class:'region','stroke-dasharray':'10 5'}));
 }
 function clear(){version++;controller?.abort();displayed=null;lastFrame=0;canvas.hidden=true;canvas.width=1;canvas.height=1;el('live-image').removeAttribute('src');draw();}
 function point(e){const b=el('live-overlay').getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-b.left)/b.width)),Math.max(0,Math.min(1,(e.clientY-b.top)/b.height))];}
 el('live-overlay').addEventListener('pointerdown',e=>{if(el('live-region-mode').value!=='region'||!displayed)return;e.preventDefault();drag=[...point(e),...point(e)];el('live-overlay').setPointerCapture(e.pointerId);draw();});
 el('live-overlay').addEventListener('pointermove',e=>{if(drag){drag=[drag[0],drag[1],...point(e)];draw();}});
 el('live-overlay').addEventListener('pointerup',async()=>{if(!drag)return;const r=[Math.min(drag[0],drag[2]),Math.min(drag[1],drag[3]),Math.max(drag[0],drag[2]),Math.max(drag[1],drag[3])];drag=null;if((r[2]-r[0])*displayed.width<8||(r[3]-r[1])*displayed.height<8){report(Error('Select at least 8 × 8 source pixels'));draw();return;}region=r;draw();if(active)try{await call('update',{region});}catch(e){report(e);}});
 el('live-overlay').addEventListener('pointercancel',()=>{drag=null;draw();});
 el('static-tab').onclick=()=>{el('static-mode').hidden=false;el('live-mode').hidden=true;clear();};
 el('live-tab').onclick=()=>{el('static-mode').hidden=true;el('live-mode').hidden=false;lastFrame=0;};
 el('classes-all').onclick=()=>{for(const o of el('live-classes').options)o.selected=true;classSummary();};
 el('classes-clear').onclick=()=>{for(const o of el('live-classes').options)o.selected=false;classSummary();};
 el('live-classes').onchange=classSummary;
 el('class-search').oninput=()=>{const q=el('class-search').value.toLowerCase();for(const o of el('live-classes').options)o.hidden=!o.textContent.toLowerCase().includes(q);};
 el('live-start').onclick=async()=>{try{el('live-error').textContent='';const d=await call('start',{...values(),source:el('live-source').value==='manual'?el('live-address').value:el('live-source').value,backend:el('live-backend').value,model:el('live-model').value});session=d.session_id;active=true;clear();previewTimes=[];}catch(e){report(e);}};
 el('live-stop').onclick=async()=>{try{clear();await call('stop',{});active=false;}catch(e){report(e);}};
 el('live-apply').onclick=async()=>{try{if(el('live-region-mode').value==='region'&&!region)throw Error('Drag a region first');await call('update',values());el('live-error').textContent='';classSummary();}catch(e){report(e);}};
 el('region-reset').onclick=async()=>{region=null;el('live-region-mode').value='full';draw();if(active)try{await call('update',{region:null});}catch(e){report(e);}};
 el('live-region-mode').onchange=draw;
 el('preview-mode').onchange=()=>{clear();previewTimes=[];};
 el('preview-fps').onchange=async()=>{if(active)try{await call('update',{preview_fps:Number(el('preview-fps').value)});}catch(e){report(e);}};
 function hydrate(c){el('live-backend').value=c.backend;el('live-model').value=c.model;el('live-fps').value=c.fps;el('live-threshold').value=c.threshold;el('preview-fps').value=c.preview_fps||15;el('nms-mode').value=c.nms_iou?'on':'off';el('nms-iou').value=c.nms_iou||.5;const preset=Array.from(el('live-source').options).some(o=>o.value===c.source);el('live-source').value=preset?c.source:'manual';el('live-address').value=preset?'':c.source;region=c.region;el('live-region-mode').value=region?'region':'full';for(const o of el('live-classes').options)o.selected=c.classes===null||c.classes.includes(Number(o.value));classSummary();}
 async function poll(){try{const d=await call('status');statusData=d;active=d.active;
  if(session!==d.session_id){clear();session=d.session_id;hydrated=false;}
  if(!hydrated&&active&&d.settings){hydrate(d.settings);hydrated=true;}
  el('live-start').disabled=active;el('live-stop').disabled=!active;for(const id of ['live-source','live-address','live-backend','live-model'])el(id).disabled=active;
  if(d.error)report(Error(d.error));else if(active)el('live-error').textContent='';
  if(!active||d.connection!=='connected')clear();
  el('live-diagnostics').textContent=JSON.stringify({...d,browser_preview:stats},null,2);
 }catch(e){report(e);}finally{setTimeout(poll,1000);}}
 function metrics(){const now=performance.now();previewTimes=previewTimes.filter(t=>now-t<5000);stats.fps=previewTimes.length>1?(previewTimes.length-1)/(previewTimes.at(-1)-previewTimes[0])*1000:0;stats.mode=el('preview-mode').value;
  stats.previewAgeMs=displayed?frameAge+now-displayedAt:null;stats.overlayAgeMs=displayed&&displayed.detection_frame_id!==null?(displayed.overlay_exact?0:overlayAge+now-displayedAt):null;
  const d=statusData;el('live-state').textContent=`${d?.state||'stopped'} · ${d?.connection||'stopped'} · video frame ${displayed?.frame_id??'—'} · detection frame ${displayed?.detection_frame_id??'—'} · ${displayed?.overlay_exact?'exact frame':'earlier detection; no tracking'}`;
  el('live-summary').textContent=`${d?.settings?.backend??'—'} · ${d?.settings?.source??'no source'} · preview ${stats.fps.toFixed(2)} / ${el('preview-fps').value} FPS · detection ${d?.recent_detection_fps?.toFixed(2)??'—'} / ${d?.settings?.fps??5} FPS · emitted ${d?.emitted_fps?.toFixed(2)??'—'} FPS (includes startup) · source declared ${d?.source?.r_frame_rate??'unknown'} FPS · preview age ${stats.previewAgeMs?.toFixed(0)??'—'} ms · overlay age ${stats.overlayAgeMs?.toFixed(0)??'—'} ms (live expiry 600 ms) · preprocess median ${d?.rolling?.preprocessing_ms?.median.toFixed(2)??'—'} ms · invoke median/P95 ${d?.rolling?.invoke_ms?.median.toFixed(2)??'—'}/${d?.rolling?.invoke_ms?.p95.toFixed(2)??'—'} ms · total median ${d?.rolling?.total_ms?.median.toFixed(2)??'—'} ms · fetch ${fetchMs.toFixed(1)} / JPEG decode ${decodeMs.toFixed(1)} ms · replaced ${d?.replaced_frames??0}`;
  draw();setTimeout(metrics,100);
 }
 async function video(){const start=performance.now(),fps=Number(el('preview-fps').value),mode=el('preview-mode').value;
  try{if(!active||!session||el('live-mode').hidden)return;
   if(mode!==lastMode||session!==lastSession){lastFrame=0;lastMode=mode;lastSession=session;}
   const current=version,wantedSession=session;controller=new AbortController();const timer=setTimeout(()=>controller?.abort(),2500);
   let response,metadata,blob;try{stats.requests++;response=await fetch(`/api/live/preview?mode=${mode}&session=${encodeURIComponent(session)}&after=${lastFrame}`,{signal:controller.signal});if(response.status===204)return;if(!response.ok)return;metadata=JSON.parse(response.headers.get('X-Lab-Frame'));blob=await response.blob();}finally{clearTimeout(timer);}
   fetchMs=performance.now()-start;const decoding=performance.now(),bitmap=await createImageBitmap(blob);
   try{decodeMs=performance.now()-decoding;
    if(current!==version||wantedSession!==session||metadata.session_id!==session||metadata.connection_generation!==statusData?.connection_generation||mode!==el('preview-mode').value||!active)return;
    if(canvas.width!==metadata.width||canvas.height!==metadata.height){canvas.width=metadata.width;canvas.height=metadata.height;}
    context.clearRect(0,0,canvas.width,canvas.height);context.drawImage(bitmap,0,0);canvas.hidden=false;displayed=metadata;displayedAt=performance.now();frameAge=metadata.preview_age_ms+(displayedAt-start);overlayAge=(metadata.overlay_age_ms??Infinity)+(displayedAt-start);lastFrame=metadata.frame_id;el('live-image').dataset.frameId=String(lastFrame);el('live-image').dataset.detectionFrameId=String(metadata.detection_frame_id);el('live-image').dataset.regionWidth=String(metadata.region_dimensions?.width??0);el('live-image').dataset.session=metadata.session_id;draw();previewTimes.push(performance.now());stats.displayed++;
   }finally{bitmap.close();}
  }catch(e){if(e.name!=='AbortError')report(e);}finally{setTimeout(video,Math.max(0,1000/fps-(performance.now()-start)));}}
 call('catalog').then(d=>{for(const [id,label] of Object.entries(d.labels)){const o=document.createElement('option');o.value=id;o.textContent=label;o.selected=true;el('live-classes').append(o);}classSummary();poll();metrics();video();}).catch(report);
})();
