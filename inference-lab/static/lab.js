'use strict';
const $=id=>document.getElementById(id);
let latestStatus=null;
let busy=false;
async function api(path,options={}){
 const response=await fetch(path,options);const data=await response.json();
 if(!response.ok)throw new Error(`${data.error?.code||response.status}: ${data.error?.message||'Request failed'}${data.error?.details?.stderr_tail?'\n'+data.error.details.stderr_tail:''}`);
 return data;
}
function status(text){$('state').textContent=text;}
function error(text){$('error').hidden=!text;$('error').textContent=text||'';}
function setBusy(value){busy=value;for(const id of ['detect','compare','load','release','upload'])$(id).disabled=value;}
function selected(){return {backend:$('backend').value,model:$('model').value,image_id:$('image').value,threshold:Number($('threshold').value)};}
function preview(){for(const backend of ['cpu','coral']){$(backend+'-image').src='/images/'+encodeURIComponent($('image').value);$(backend+'-overlay').replaceChildren();$(backend+'-count').textContent='Source image';$(backend+'-timings').replaceChildren();$(backend+'-results').textContent='Run detection or comparison.';}}
function cell(tag,text){const el=document.createElement(tag);el.textContent=text;return el;}
function render(backend,result){
 const svg=$(backend+'-overlay');svg.replaceChildren();svg.setAttribute('viewBox',`0 0 ${result.image.width} ${result.image.height}`);svg.setAttribute('preserveAspectRatio','none');
 const font=result.image.width/45;
 for(const detection of result.detections){
  const b=detection.box_pixels;const rect=document.createElementNS('http://www.w3.org/2000/svg','rect');
  for(const [k,v] of Object.entries(b))rect.setAttribute(k,String(v));svg.append(rect);
  const text=document.createElementNS('http://www.w3.org/2000/svg','text');text.setAttribute('x',String(Math.max(0,b.x+4)));text.setAttribute('y',String(Math.min(result.image.height-font/4,Math.max(font,b.y+font))));text.setAttribute('font-size',String(font));text.style.strokeWidth=String(font/6);text.textContent=`${detection.label} ${(detection.confidence*100).toFixed(2)}%`;svg.append(text);
 }
 $(backend+'-count').textContent=`${result.detection_count} detections · ≥${result.threshold} · ${result.first_invocation?'first invocation':'warm invocation'}`;
 const timings=$(backend+'-timings');timings.replaceChildren();
 for(const [key,label] of [['preprocessing_ms','Preprocess'],['invoke_ms','Invoke'],['postprocessing_ms','Postprocess'],['total_ms','Total']]){const item=cell('div',label);item.append(cell('strong',result.timing[key].toFixed(2)+' ms'));timings.append(item);}
 const area=$(backend+'-results');area.replaceChildren();
 if(!result.detections.length){area.textContent='No objects at this threshold.';return;}
 const table=document.createElement('table');const head=document.createElement('tr');for(const text of ['Class','Confidence','Box x, y, w, h (px)'])head.append(cell('th',text));table.append(head);
 for(const d of result.detections){const row=document.createElement('tr');row.append(cell('td',`${d.label} [${d.class_id}]`),cell('td',(d.confidence*100).toFixed(2)+'%'),cell('td',[d.box_pixels.x,d.box_pixels.y,d.box_pixels.width,d.box_pixels.height].map(v=>v.toFixed(1)).join(', ')));table.append(row);}area.append(table);
}
async function refresh(){
 latestStatus=await api('/api/status');$('diagnostics').textContent=JSON.stringify(latestStatus,null,2);
 const loaded=Object.entries(latestStatus.workers).filter(([,v])=>v.diagnostics?.loaded).map(([k,v])=>`${k}: Python ${v.diagnostics.runtime?.python||'?'} · LiteRT ${v.diagnostics.runtime?.litert||'?'} · ${v.diagnostics.identity?.input?.shape.join('×')}`);
 $('runtime-summary').textContent=loaded.length?loaded.join(' | '):`UI Python ${latestStatus.ui_python}. Runtime workers start on demand; cold startup is recorded separately.`;
 const coral=latestStatus.backends.coral;$('availability').textContent=coral.available?'CPU and Coral are available. Coral selection never falls back to CPU.':`Coral unavailable: ${coral.reason}. CPU remains selectable.`;
 $('backend').querySelector('option[value="coral"]').textContent='Coral Edge TPU'+(coral.available?'':' (unavailable)');
}
async function run(comparison){
 setBusy(true);error('');preview();for(const b of ['cpu','coral'])$(b+'-count').textContent=comparison||b===$('backend').value?'Pending':'Not run';status(comparison?'Comparing CPU and Coral…':'Running detection…');
 try{const payload=selected();const data=await api(comparison?'/api/compare':'/api/detect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});$('raw').textContent=JSON.stringify(data,null,2);
 for(const [backend,result] of Object.entries(data.results))render(backend,result);
 for(const [backend,err] of Object.entries(data.errors||{})){$(backend+'-count').textContent='Failed';$(backend+'-results').textContent=err.code+': '+err.message;$(backend+'-overlay').replaceChildren();}
 if(Object.keys(data.errors||{}).length)error(Object.entries(data.errors).map(([k,v])=>`${k}: ${v.message}`).join('\n'));
 status(`Completed in ${data.request_wall_ms.toFixed(1)} ms including worker communication/startup`);await refresh();
 }catch(e){error(e.message);status('Detection failed');}finally{setBusy(false);}
}
$('detect').addEventListener('click',()=>run(false));$('compare').addEventListener('click',()=>run(true));$('image').addEventListener('change',preview);
$('load').addEventListener('click',async()=>{setBusy(true);error('');try{const d=await api('/api/load',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(selected())});$('raw').textContent=JSON.stringify(d,null,2);await refresh();status('Model loaded; no image invoked');}catch(e){error(e.message);status('Load failed');}finally{setBusy(false);}});
$('release').addEventListener('click',async()=>{setBusy(true);try{await api('/api/release',{method:'POST'});await refresh();status('Workers stopped; Coral released');}catch(e){error(e.message);}finally{setBusy(false);}});
$('upload').addEventListener('change',async()=>{if(!$('upload').files.length)return;setBusy(true);error('');try{const form=new FormData();form.append('image',$('upload').files[0]);const data=await api('/api/upload',{method:'POST',body:form});const option=cell('option',data.image.label);option.value=data.image.id;$('image').append(option);$('image').value=data.image.id;preview();status('Image uploaded and validated');}catch(e){error(e.message);}finally{setBusy(false);$('upload').value='';}});
(async()=>{try{const c=await api('/api/catalog');for(const m of c.models){const o=cell('option',m.label);o.value=m.id;$('model').append(o);}for(const image of c.images){const o=cell('option',image.label);o.value=image.id;$('image').append(o);}preview();await refresh();status('Ready');}catch(e){error(e.message);status('Initialisation failed');}})();
