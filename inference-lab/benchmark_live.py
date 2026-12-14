"""Opt-in RTSP/hardware experiment against the running laboratory.
Writes private raw samples; never changes media or installs dependencies.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]

def request(path,data=None,port=8090):
    req=urllib.request.Request(f'http://127.0.0.1:{port}/api/{path}',
        data=json.dumps(data).encode() if data is not None else None,
        headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=45) as r:return json.load(r)

def proc(pid):
    try:
        fields=Path(f'/proc/{pid}/stat').read_text().split()
        status=Path(f'/proc/{pid}/status').read_text().splitlines()
        return dict(pid=pid,cpu_s=(int(fields[13])+int(fields[14]))/os.sysconf('SC_CLK_TCK'),
            rss_kib=int(next(l.split()[1] for l in status if l.startswith('VmRSS:'))),
            fds=len(list(Path(f'/proc/{pid}/fd').iterdir())),threads=int(fields[19]))
    except (OSError,StopIteration):return None

def wait_running(timeout=30):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        d=request('live/status')
        if d['state']=='failed':raise RuntimeError(d['error'])
        if d['processed_frames']>2:return d
        time.sleep(.2)
    raise RuntimeError(json.dumps(d))

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run-id',required=True);parser.add_argument('--duration',type=float,default=120);args=parser.parse_args()
    if not args.run_id.replace('-','').isalnum():raise ValueError('Invalid run ID')
    output=ROOT/'.runtime-lab/evidence/s3d2b3'/args.run_id;output.mkdir()
    summaries=[]
    for region in [None,[.25,.2,.75,.85]]:
      for backend in ['cpu','coral']:
        name=f'{backend}-'+('region' if region else 'full')
        request('live/stop',{})
        request('streams/birdtest/start',dict(filename='birdtest.mp4',loop=True),8080)
        request('live/start',dict(source='rtsp://bird-lab:8555/birdtest',backend=backend,fps=5,threshold=.5,classes=None,region=region))
        d=wait_running();start=time.monotonic();samples=[];resources=[];seen=set()
        with (output/(name+'.jsonl')).open('w') as f:
          while time.monotonic()-start<args.duration:
            d=request('live/status');r=d['result']
            if d['state']=='failed':raise RuntimeError(d['error'])
            if r and r['frame_id'] not in seen:
                seen.add(r['frame_id']);samples.append(r);f.write(json.dumps(r)+'\n')
            server=int((ROOT/'.runtime-lab/inference-lab/server.pid').read_text())
            children=Path(f'/proc/{server}/task/{server}/children')
            # Workers are created by the persistent owner thread.
            pids={server,d['decoder_pid']}
            for task in Path(f'/proc/{server}/task').iterdir():
                try:pids.update(map(int,(task/'children').read_text().split()))
                except OSError:pass
            resources.append(dict(at=time.monotonic(),processes=[p for pid in pids if pid and (p:=proc(pid))],
                load=list(os.getloadavg()),meminfo=Path('/proc/meminfo').read_text(),
                temperature=Path('/sys/class/apex/apex_0/temp').read_text().strip()))
            time.sleep(.12)
        elapsed=time.monotonic()-start
        (output/(name+'-resources.json')).write_text(json.dumps(resources))
        summary=dict(name=name,measured_s=elapsed,unique_collected=len(samples),status=d,
            resource_start=resources[0],resource_end=resources[-1],timings={})
        warm=[s for s in samples if not s['first_invocation']]
        for key in ['invoke_ms','preprocessing_ms','postprocessing_ms','total_ms']:
            values=sorted(s['timing'][key] for s in warm)
            summary['timings'][key]=dict(median=statistics.median(values),p95=values[int((len(values)-1)*.95)])
        summaries.append(summary);(output/'summary.json').write_text(json.dumps(summaries,indent=2))
        print(name,elapsed,d['processed_frames'],d['recent_detection_fps'],summary['timings'],flush=True)
    request('live/stop',{})

if __name__=='__main__':main()
