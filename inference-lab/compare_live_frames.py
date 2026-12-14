"""Same-source-time decoded RGB comparison, separate from sustained live timing."""
import json
import argparse
from pathlib import Path
import subprocess
import sys
import time
from lab.config import ROOT, MODEL_ID
from lab.controller import Laboratory

parser=argparse.ArgumentParser()
parser.add_argument('--run-id',default='matched-frames')
parser.add_argument('--times',type=float,nargs='+',default=[10,30,60])
args=parser.parse_args()
if not args.run_id.replace('-','').isalnum() or any(t<0 or t>86400 for t in args.times):raise ValueError('Invalid run ID or source time')
out=ROOT/'.runtime-lab/evidence/s3d2b3'/args.run_id
out.mkdir()
lab=Laboratory();rows=[]
try:
    for name in ['birdtest','birdtest2']:
        for seconds in args.times:
            path=out/f'{name}-{seconds}.rgb'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-ss',str(seconds),'-i',f'/home/ian/frigate-test-videos/{name}.mp4',
                '-frames:v','1','-threads','2','-pix_fmt','rgb24','-f','rawvideo',str(path)],check=True,timeout=30)
            for region in [None,[.25,.2,.75,.85]]:
                result={}
                for backend in ['cpu','coral']:
                    result[backend]=lab.workers[backend].request('detect',path=str(path),raw_size=[1280,720],threshold=.3,model=MODEL_ID,region=region)
                assert result['cpu']['image']['input_tensor_sha256']==result['coral']['image']['input_tensor_sha256']
                rows.append(dict(clip=name,requested_source_seconds=seconds,region=region,results=result))
                (out/'results.json').write_text(json.dumps(rows,indent=2))
                print(name,seconds,region,[(k,[(d['label'],round(d['confidence'],3)) for d in v['detections']]) for k,v in result.items()],flush=True)
finally:lab.close()
