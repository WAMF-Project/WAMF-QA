"""Sanitized results from completed experiments. Never infer missing measurements."""
import json,math,re,statistics
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'.runtime-lab/evidence/s3d2b4'

def percentiles(values):
 values=sorted(v for v in values if v is not None)
 return dict(median=statistics.median(values),p95=values[max(0,math.ceil(len(values)*.95)-1)],min=values[0],max=values[-1]) if values else None

def summarize(path):
 rows=[json.loads(l) for l in (path/'samples.jsonl').read_text().splitlines()];done=json.loads((path/'completed.json').read_text());last=done['final'];server=min(p['pid'] for p in rows[0]['processes'] if p['name']=='python')
 def kind(p):
  if p['pid']==server:return 'web_acquisition_encoders'
  if p['name']=='python':return 'inference_worker'
  if p['name']=='ffmpeg':return 'decoder'
  if p['name'].startswith('chrome'):return 'browser'
  return 'probe'
 components={}
 for name in ['web_acquisition_encoders','inference_worker','decoder','browser']:
  points=[];pids=set();cpu=0;previous={}
  for r in rows:
   members=[p for p in r['processes'] if kind(p)==name]
   if not members:continue
   for p in members:
    pids.add(p['pid'])
    if p['pid'] in previous:cpu+=max(0,p['cpu_s']-previous[p['pid']])
    previous[p['pid']]=p['cpu_s']
   points.append(dict(at=r['elapsed_s'],rss=sum(p['rss_kib'] for p in members),pss=sum(p['pss_kib'] or 0 for p in members),uss=sum(p['uss_kib'] for p in members),peak=sum(p['peak_rss_kib'] for p in members),fds=sum(p['fds'] for p in members),threads=sum(p['threads'] for p in members),processes=len(members)))
  if not points:continue
  warmup=min(600,rows[-1]['elapsed_s']*.2);warm=[p for p in points if p['at']>=warmup]
  if len(warm)>1:
   xs=[p['at']/60 for p in warm];ys=[p['pss'] for p in warm];mx=statistics.mean(xs);my=statistics.mean(ys);slope=sum((x-mx)*(y-my) for x,y in zip(xs,ys))/sum((x-mx)**2 for x in xs)
  else:slope=None
  components[name]=dict(pids=sorted(pids),sampled_duration_s=points[-1]['at']-points[0]['at'],cpu_percent_one_core=cpu/(points[-1]['at']-points[0]['at'])*100 if len(points)>1 else None,
   rss_kib=percentiles([p['rss'] for p in points]),peak_rss_kib=max(p['peak'] for p in points),pss_kib=percentiles([p['pss'] for p in points]),uss_kib=percentiles([p['uss'] for p in points]),
   warmed_pss_kib=percentiles([p['pss'] for p in warm]),warmed_pss_slope_kib_per_min=slope,
   rss_start_end_kib=[points[0]['rss'],points[-1]['rss']],pss_start_end_kib=[points[0]['pss'],points[-1]['pss']],fd_range=[min(p['fds'] for p in points),max(p['fds'] for p in points)],thread_range=[min(p['threads'] for p in points),max(p['threads'] for p in points)],process_count_range=[min(p['processes'] for p in points),max(p['processes'] for p in points)],
   ten_minute_bins=[dict(start_minute=start,pss_kib=percentiles([p['pss'] for p in points if start*60<=p['at']<(start+10)*60])) for start in range(0,int(points[-1]['at']//600)*10+1,10)])
 firstcpu=list(map(int,rows[0]['host_stat'].split()[1:9]));lastcpu=list(map(int,rows[-1]['host_stat'].split()[1:9]));delta=[b-a for a,b in zip(firstcpu,lastcpu)];hostcpu=(sum(delta)-delta[3]-delta[4])/sum(delta)*100
 bpath=BASE/(path.name+'-browser')/'samples.json';browser=None
 if bpath.exists():
  b=json.loads(bpath.read_text());samples=[s for s in b['samples'] if s['elapsed_s']>10];stats=[s['stats'] for s in samples if s['stats']]
  oldfps=[]
  for s in samples:
   m=re.search(r'browser ([\d.]+) FPS',s['summary'])
   if m:oldfps.append(float(m[1]))
  heap=[{m['name']:m['value'] for m in s['metrics']} for s in samples]
  browser=dict(duration_s=b['duration_s'],js_heap_used_kib=percentiles([m['JSHeapUsedSize']/1024 for m in heap if 'JSHeapUsedSize' in m]),dom_nodes=percentiles([m['Nodes'] for m in heap if 'Nodes' in m]),documents=percentiles([m['Documents'] for m in heap if 'Documents' in m]),fps=percentiles([s['fps'] for s in stats] or oldfps),preview_age_ms=percentiles([s['previewAgeMs'] for s in stats]),overlay_age_ms=percentiles([s['overlayAgeMs'] for s in stats]),exceptions=len(b['errors']),network_ms=percentiles([n['ms'] for n in b['network']]),bytes_per_response=percentiles([n['bytes'] for n in b['network']]))
 thread_groups={}
 for r in rows:
  for p in r['processes']:
   if p['pid']==server:
    for t in p.get('thread_cpu',[]):
     if t['name'] in ['preview-encoder','rtsp-decoder','live-inference']:
      thread_groups.setdefault(t['name'],[]).append((r['elapsed_s'],t['tid'],t['cpu_s']))
 thread_cpu={}
 for name,points in thread_groups.items():
  if len({p[1] for p in points})==1 and len(points)>1:thread_cpu[name]=(points[-1][2]-points[0][2])/(points[-1][0]-points[0][0])*100
 return dict(run=path.name,duration_s=done['elapsed_s'],steady_after_first_detection_s=done['elapsed_s']-(last['first_detection_ms'] or 0)/1000,
  settings=last['settings'],processed_frames=last['processed_frames'],recent_detection_fps=last['recent_detection_fps'],invocations_not_restarted=len(components.get('inference_worker',{}).get('pids',[]))==1,
  timings=last['rolling'],emitted_fps_session_average=last.get('emitted_fps',last['decoded_fps']),emission_target_fps=last.get('decoder_emission_target_fps'),actual_h264_decode_fps=None,connection_attempts=last['connection_attempts'],replaced=last['replaced_frames'],
  buffers=last.get('buffers'),components=components,server_thread_cpu_percent=thread_cpu,host_cpu_percent=hostcpu,temperature_c=percentiles([r['temperature_c'] for r in rows]),device_owned_samples=sum(r['owned']=='1' for r in rows),total_samples=len(rows),browser=browser,
  publishers=done['feeds'],errors=sorted({r['live']['error'] for r in rows if r['live']['error']}))

if __name__=='__main__':
 summaries=[summarize(p) for p in sorted(BASE.iterdir()) if p.is_dir() and (p/'completed.json').exists() and (p/'samples.jsonl').exists()]
 (ROOT/'inference-lab/reports/s3d2b4-measurements.json').write_text(json.dumps(summaries,indent=2))
 for r in summaries:print(r['run'],r['duration_s'],r['recent_detection_fps'],r['browser']['fps']['median'] if r['browser'] and r['browser']['fps'] else None)
