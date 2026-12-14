"""Opt-in running-server measurement. Operates publishers explicitly, outside lab.
No publisher management is implemented in the laboratory itself.
"""
import argparse,json,os,subprocess,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def api(path,data=None,port=8090):
 req=urllib.request.Request(f'http://127.0.0.1:{port}/api/{path}',data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=50) as r:return json.load(r)

def process(pid):
 try:
  status={l.split(':',1)[0]:l.split(':',1)[1].strip() for l in Path(f'/proc/{pid}/status').read_text().splitlines() if ':' in l}
  fields=Path(f'/proc/{pid}/stat').read_text().split();smaps={}
  try:smaps={l.split(':')[0]:int(l.split()[1]) for l in Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines()[1:]}
  except (OSError,ValueError):pass
  thread_cpu=[]
  if b'inference-lab/serve.py' in Path(f'/proc/{pid}/cmdline').read_bytes():
   for task in Path(f'/proc/{pid}/task').iterdir():
    try:
     raw=(task/'stat').read_text();tail=raw[raw.rfind(')')+2:].split()
     thread_cpu.append(dict(tid=int(task.name),name=(task/'comm').read_text().strip(),cpu_s=(int(tail[11])+int(tail[12]))/os.sysconf('SC_CLK_TCK')))
    except OSError:pass
  return dict(thread_cpu=thread_cpu,pid=pid,name=status['Name'],rss_kib=int(status.get('VmRSS','0 kB').split()[0]),peak_rss_kib=int(status.get('VmHWM','0 kB').split()[0]),pss_kib=smaps.get('Pss'),uss_kib=sum(smaps.get(k,0) for k in ['Private_Clean','Private_Dirty','Private_Hugetlb']),cpu_s=(int(fields[13])+int(fields[14]))/os.sysconf('SC_CLK_TCK'),threads=int(fields[19]),fds=len(list(Path(f'/proc/{pid}/fd').iterdir())))
 except (OSError,KeyError):return None

def descendants(pid):
 found={pid}
 for task in Path(f'/proc/{pid}/task').glob('*'):
  try:
   for child in map(int,(task/'children').read_text().split()):
    if child not in found:found.update(descendants(child))
  except OSError:pass
 return found

def main():
 p=argparse.ArgumentParser();p.add_argument('--run-id',required=True);p.add_argument('--seconds',type=int,default=120);p.add_argument('--backend',default='coral');p.add_argument('--preview-fps',type=int,default=15);p.add_argument('--detection-fps',type=int,default=5);p.add_argument('--region',action='store_true');p.add_argument('--bird',action='store_true');p.add_argument('--browser-seconds',type=int,default=0);p.add_argument('--existing',action='store_true');p.add_argument('--interval',type=float,default=5);args=p.parse_args()
 if not args.run_id.replace('-','').isalnum():raise ValueError('Invalid run id')
 out=ROOT/'.runtime-lab/evidence/s3d2b4'/args.run_id;out.mkdir()
 # Explicit test orchestration; preserve both selectable RTSP endpoints.
 api('streams/birdtest2/stop',{},8080)
 feeds=api('streams',port=8080)
 if feeds['streams']['birdtest']['state']!='streaming':api('streams/birdtest/start',dict(filename='birdtest.mp4',loop=True),8080)
 if not args.existing:
  api('live/stop',{})
  api('live/start',dict(source='rtsp://bird-lab:8555/birdtest',backend=args.backend,fps=args.detection_fps,threshold=.5,classes=[15] if args.bird else None,region=[.25,.2,.75,.85] if args.region else None,preview_fps=args.preview_fps))
 browser=None
 if args.browser_seconds:
  log=(out/'browser.log').open('wb')
  browser=subprocess.Popen(['node','inference-lab/tests/preview_probe.mjs'],cwd=ROOT,env=dict(os.environ,LAB_PROBE_RUN=args.run_id+'-browser',LAB_PROBE_SECONDS=str(args.browser_seconds)),stdout=log,stderr=log);log.close()
 start=time.monotonic();server=int((ROOT/'.runtime-lab/inference-lab/server.pid').read_text())
 with (out/'samples.jsonl').open('w') as f:
  while time.monotonic()-start<args.seconds:
   begin=time.monotonic();live=api('live/status')
   pids=descendants(server)
   if browser and browser.poll() is None:pids.update(descendants(browser.pid))
   sample=dict(elapsed_s=begin-start,wall_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),live=live,processes=[v for pid in sorted(pids) if (v:=process(pid))],host_stat=Path('/proc/stat').read_text().splitlines()[0],host_meminfo=Path('/proc/meminfo').read_text(),host_load=list(os.getloadavg()),temperature_c=int(Path('/sys/class/apex/apex_0/temp').read_text())/1000,owned=Path('/sys/class/apex/apex_0/is_device_owned').read_text().strip())
   f.write(json.dumps(sample)+'\n');f.flush()
   if live['state']=='failed':raise RuntimeError(live['error'])
   if int(begin-start)//60!=int(time.monotonic()-start+args.interval)//60:print(args.run_id,round(begin-start,1),live['processed_frames'],live['recent_detection_fps'],flush=True)
   time.sleep(max(0,args.interval-(time.monotonic()-begin)))
 if browser:
  browser.wait(timeout=max(30,args.browser_seconds-args.seconds+30))
  if browser.returncode:raise RuntimeError('Browser probe failed')
 (out/'completed.json').write_text(json.dumps(dict(elapsed_s=time.monotonic()-start,final=api('live/status'),feeds=api('streams',port=8080)),indent=2))
 print('COMPLETED',args.run_id,time.monotonic()-start,flush=True)
if __name__=='__main__':main()
