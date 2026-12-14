"""Stage timings and exact equivalence using accepted private RGB fixtures."""
import json,time,statistics
from pathlib import Path
import numpy as np
from PIL import Image,ImageOps,ImageDraw
from lab.geometry import region_pixels,suppress,box_iou
from lab.preprocess import prepare_rgb
from lab.config import ROOT
out=ROOT/'.runtime-lab/evidence/s3d2b4';rows=[]
for name in ['birdtest-240.0','birdtest-300.0']:
 path=ROOT/'.runtime-lab/evidence/s3d2b3/matched-wildlife'/(name+'.rgb');data=path.read_bytes()
 for region in [None,[.25,.2,.75,.85]]:
  samples=[]
  for _ in range(24):
   now=time.perf_counter_ns;start=now();payload=path.read_bytes();read=now()
   with Image.frombytes('RGB',(1280,720),payload) as source:
    made=now()
    with ImageOps.exif_transpose(source) as oriented:
     exif=now()
     with oriented.convert('RGB') as rgb:
      converted=now();box=region_pixels(region,1280,720)
      with rgb.crop(box) as crop:
       cropped=now()
       with crop.resize((320,320)) as scaled:
        resized=now();old=np.ascontiguousarray(np.asarray(scaled,dtype=np.uint8)[None,...]);array=now()
   tensor,box,new=prepare_rgb(data,1280,720,region,as_array=True);np.testing.assert_array_equal(tensor,old)
   samples.append(dict(old=dict(read_ms=(read-start)/1e6,image_ms=(made-read)/1e6,exif_ms=(exif-made)/1e6,convert_ms=(converted-exif)/1e6,crop_ms=(cropped-converted)/1e6,resize_ms=(resized-cropped)/1e6,array_ms=(array-resized)/1e6,total_ms=(array-start)/1e6),new=new))
  row=dict(image=name,region=region,samples=samples);rows.append(row)
(out/'preprocess-profile.json').write_text(json.dumps(rows,indent=2))
# Retain actual model duplicate example, before/after optional class-aware NMS.
example=next(r for r in json.loads((ROOT/'.runtime-lab/evidence/s3d2b3/matched-wildlife/results.json').read_text()) if r['clip']=='birdtest' and r['requested_source_seconds']==240 and r['region'])
detections=[d for d in example['results']['coral']['detections'] if d['class_id']==15 and d['confidence']>=.5]
kept,removed=suppress(detections,.5)
raw=(ROOT/'.runtime-lab/evidence/s3d2b3/matched-wildlife/birdtest-240.0.rgb').read_bytes()
for name,boxes in [('duplicates-model',detections),('duplicates-nms-05',kept)]:
 with Image.frombytes('RGB',(1280,720),raw) as image:
  draw=ImageDraw.Draw(image)
  for i,d in enumerate(boxes):
   b=d['box_pixels'];colour=['lime','red','yellow'][i%3];draw.rectangle((b['x'],b['y'],b['x']+b['width'],b['y']+b['height']),outline=colour,width=3);draw.text((b['x'],b['y']-14),f"{d['label']} {d['confidence']:.6f}",fill=colour)
  image.save(out/(name+'.png'))
(out/'duplicates.json').write_text(json.dumps(dict(raw_result=example['results']['coral'],threshold=.5,classes=[15],nms_iou=.5,model_boxes=detections,retained=kept,suppressed=removed,pair_iou=box_iou(detections[0]['box_pixels'],detections[1]['box_pixels'])),indent=2))
print('Profile/equivalence and duplicate evidence recorded')
