"""Opt-in isolated decoder emission experiment; stop lab inference first.
One existing publisher; no publisher/configuration changes, no GPU decoding.
"""
import json,re,subprocess,time
from pathlib import Path
from measure_pipeline import ROOT,api,process
out=ROOT/'.runtime-lab/evidence/s3d2b4/decoder-emission';out.mkdir()
if api('live/status')['active']:raise RuntimeError('Stop inference before isolated decoder measurement')
rows=[]
for fps in [5,15,30,60]:
 log_path=out/f'{fps}.stderr'
 with log_path.open('wb') as log:
  command=['ffmpeg','-nostdin','-hide_banner','-loglevel','info','-rtsp_transport','tcp','-timeout','4000000','-threads','2','-i','rtsp://bird-lab:8555/birdtest','-t','20','-map','0:v:0','-an','-sn','-threads','2','-vf',f'showinfo,fps={fps},format=rgb24,showinfo','-pix_fmt','rgb24','-f','rawvideo','pipe:1']
  p=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=log);start=time.monotonic();frames=0;times=[];samples=[];last=0
  while True:
   frame=p.stdout.read(1280*720*3)
   if not frame:break
   if len(frame)!=1280*720*3:raise RuntimeError('Partial decoder frame')
   now=time.monotonic();frames+=1;times.append(now)
   if now-last>=1:
    state=process(p.pid)
    if state:samples.append(dict(at=now,**state))
    last=now
  p.stdout.close();p.wait(timeout=10)
  if p.returncode:raise RuntimeError(f'Decoder failed at {fps}')
 text=log_path.read_text(errors='replace');input_frames=re.findall(r'\[Parsed_showinfo_0 @[^\]]+\]\s+n:\s*(\d+).*?pts_time:([\d.]+)',text)
 first,last=samples[0],samples[-1]
 rows.append(dict(emission_target_fps=fps,emitted_frames=frames,elapsed_s=time.monotonic()-start,arrival_fps=(frames-1)/(times[-1]-times[0]),input_frames_from_showinfo=len(input_frames),input_fps_from_pts=(int(input_frames[-1][0])-int(input_frames[0][0]))/(float(input_frames[-1][1])-float(input_frames[0][1])) if len(input_frames)>1 else None,
  decoder_cpu_percent_one_core=(last['cpu_s']-first['cpu_s'])/(last['at']-first['at'])*100,decoder_rss_range_kib=[min(s['rss_kib'] for s in samples),max(s['rss_kib'] for s in samples)],samples=samples))
 (out/'results.json').write_text(json.dumps(rows,indent=2));print(fps,frames,rows[-1]['decoder_cpu_percent_one_core'],rows[-1]['input_fps_from_pts'],flush=True)
