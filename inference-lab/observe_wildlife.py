"""Matched timestamp sampling of familiar footage, no model tuning or tracking.
10 Hz observations and nested 5 Hz selections; not an annotated accuracy dataset.
"""
import json,subprocess,tempfile
from pathlib import Path
from PIL import Image,ImageDraw
from lab.config import ROOT,STATE,MODEL_ID
from lab.controller import Laboratory
from lab.preprocess import prepare_rgb
from lab.geometry import filter_classes
out=ROOT/'.runtime-lab/evidence/s3d2b4/wildlife';out.mkdir()
lab=Laboratory();rows=[]
# Arrival/brief visit, familiar Blue Tit, Great Tit and two-magpie intervals.
windows=[('birdtest',97,8,1280,720),('birdtest',237,6,1280,720),('birdtest',297,6,1280,720),('birdtest4',1138,4,854,480)]
try:
 with tempfile.TemporaryDirectory(dir=STATE) as folder:
  tensor_path=Path(folder)/'input.rgb'
  for clip,start,duration,w,h in windows:
   command=['ffmpeg','-nostdin','-v','error','-ss',str(start),'-i',f'/home/ian/frigate-test-videos/{clip}.mp4','-t',str(duration),'-vf','fps=10','-threads','2','-pix_fmt','rgb24','-f','rawvideo','pipe:1']
   p=subprocess.Popen(command,stdout=subprocess.PIPE);size=w*h*3;i=0;contact=Image.new('RGB',(320*5,180*((duration*2+4)//5)))
   while True:
    data=p.stdout.read(size)
    if not data:break
    if len(data)!=size:raise RuntimeError('Partial offline frame')
    full=Image.frombytes('RGB',(w,h),data)
    if i%5==0:
     thumb=full.resize((320,180));ImageDraw.Draw(thumb).text((3,3),f'{clip} {start+i/10:.1f}s',fill='white');contact.paste(thumb,((i//5%5)*320,(i//5//5)*180));thumb.close()
    for region in [None,[.25,.2,.75,.85]]:
     tensor,box,timing=prepare_rgb(data,w,h,region,as_array=True);tensor_path.write_bytes(tensor.tobytes());pair={}
     for backend in ['cpu','coral']:
      r=lab.workers[backend].request('detect',path=str(tensor_path),prepared=dict(width=w,height=h,crop_box=box),region=region,threshold=.3,model=MODEL_ID)
      pair[backend]=dict(input_sha256=r['image']['input_tensor_sha256'],detections=r['detections'],raw_outputs=r['raw_outputs'])
     assert pair['cpu']['input_sha256']==pair['coral']['input_sha256']
     rows.append(dict(clip=clip,requested_seconds=start+i/10,frame_index=i,selected_at_5fps=i%2==0,region=region,backends=pair))
    full.close();i+=1
   p.stdout.close();p.wait(timeout=10);assert p.returncode==0
   contact.save(out/f'{clip}-{start}-contact.png');contact.close()
   (out/'observations.json').write_text(json.dumps(rows));print(clip,start,i,'matched 10Hz frames',flush=True)
finally:lab.close()
