"""No network/hardware. Tests policies and tensor identity, not model accuracy."""
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageOps
from lab.config import ROOT
from lab.controller import Laboratory
from lab.live import LiveSession,options
from lab.geometry import box_iou,suppress
from lab.presentation import overlay_for
from lab.preprocess import prepare_rgb
from lab.web import create_app


def detection(index=0,cls=15,x=0,y=0,w=100,h=100,score=.9):
 return dict(index=index,class_id=cls,confidence=score,label='bird',box_pixels=dict(x=x,y=y,width=w,height=h))

def result(frame,at,objects,session='s',generation=1):
 return dict(frame_id=frame,acquired_monotonic=at,detections=objects,session_id=session,connection_generation=generation)


class Stabilisation(unittest.TestCase):
 def test_overlay_age_empty_and_future(self):
  rows=[result(1,10,[detection()]),result(2,10.2,[])]
  self.assertEqual(len(overlay_for(1,10.1,rows,10.3,'s',1)['detections']),1)
  self.assertEqual(overlay_for(3,10.4,rows,10.4,'s',1)['detections'],[])
  self.assertTrue(overlay_for(1,10.1,rows,10.7,'s',1)['overlay_expired'])
  self.assertEqual(overlay_for(0,9.9,rows,10,'s',1)['detections'],[])

 def test_session_connection_isolation(self):
  rows=[result(1,10,[detection()])]
  self.assertEqual(overlay_for(2,10.2,rows,10.2,'new',1)['detections'],[])
  self.assertEqual(overlay_for(2,10.2,rows,10.2,'s',2)['detections'],[])

 def test_nms_class_aware_and_optional(self):
  a=detection();b=detection(1,x=5,score=.8);c=detection(2,cls=16,x=5,score=.7)
  self.assertEqual(len(suppress([a,b,c],None)[0]),3)
  kept,removed=suppress([a,b,c],.5)
  self.assertEqual([d['index'] for d in kept],[0,2]);self.assertEqual(removed[0]['index'],1)
  self.assertAlmostEqual(box_iou(a['box_pixels'],a['box_pixels']),1)
  self.assertEqual(len([a,b,c]),3)

 def test_separate_overlapping_animals(self):
  # Two genuine nearby animal boxes may overlap. Moderate IoU is retained.
  a=detection();b=detection(1,x=40,score=.8)
  self.assertGreater(box_iou(a['box_pixels'],b['box_pixels']),0)
  self.assertEqual(len(suppress([a,b],.5)[0]),2)
  # High overlap can represent two animals too: default-off preserves both.
  c=detection(2,x=10)
  self.assertEqual(len(suppress([a,c],None)[0]),2)
  self.assertEqual(len(suppress([a,c],.5)[0]),1)

 def test_preprocessing_exact_equivalence(self):
  rng=np.random.default_rng(24)
  for w,h in [(1280,720),(854,480),(123,187)]:
   rgb=rng.integers(0,256,(h,w,3),dtype=np.uint8).tobytes()
   for region in [None,[.251,.19,.751,.853]]:
    tensor,box,timings=prepare_rgb(rgb,w,h,region,as_array=True)
    with Image.frombytes('RGB',(w,h),rgb) as source,ImageOps.exif_transpose(source) as oriented,oriented.convert('RGB') as old,old.crop(box) as crop,crop.resize((320,320)) as resized:
     expected=np.ascontiguousarray(np.asarray(resized,dtype=np.uint8)[None,...])
    np.testing.assert_array_equal(tensor,expected)
    direct,_,_=prepare_rgb(rgb,w,h,region)
    self.assertIsInstance(direct,bytes);self.assertEqual(direct,expected.tobytes())
    self.assertEqual(tensor.shape,(1,320,320,3));self.assertEqual(tensor.dtype,np.uint8)
    self.assertGreaterEqual(timings['resize_ms'],0)
  with self.assertRaises(ValueError):prepare_rgb(b'bad',100,100,None)

 def test_preview_no_detections_exact_and_bounded(self):
  lab=Laboratory();app=create_app(lab);live=lab.live;client=app.test_client()
  live.session_id='s';live.connection_generation=1;live.connection='connected';live.settings=options(dict(source='rtsp://host/a'),lab.config)
  now=time.monotonic()
  with patch.object(LiveSession,'active',new=property(lambda _:True)):
   for i in range(20):live.preview_frames.append((i,b'jpeg',dict(acquired_monotonic=now,width=100,height=100,generation=1)))
   self.assertEqual(len(live.preview_frames),2)
   response=client.get('/api/live/preview?session=s&mode=live')
   self.assertEqual(response.data,b'jpeg');meta=json.loads(response.headers['X-Lab-Frame'])
   self.assertEqual(meta['frame_id'],19);self.assertEqual(meta['detections'],[]);self.assertFalse(meta['overlay_exact'])
   self.assertEqual(client.get('/api/live/preview?session=s&after=19').status_code,204)
   self.assertEqual(client.get('/api/live/preview?session=old').status_code,400)
   r=result(7,now,[detection()]);r['image']=dict(width=100,height=100)
   live.frames.append((7,b'exact',r))
   response=client.get('/api/live/preview?session=s&mode=inference')
   meta=json.loads(response.headers['X-Lab-Frame']);self.assertEqual(response.data,b'exact');self.assertEqual(meta['frame_id'],meta['detection_frame_id']);self.assertTrue(meta['overlay_exact'])
  lab.close()

 def test_independent_encoder_without_browser_or_detections(self):
  import threading
  from unittest.mock import Mock
  lab=Laboratory();live=LiveSession(lab);lab.live=live
  worker=lab.workers['cpu'];worker.process=Mock();worker.process.poll.return_value=None
  def request(action,**kw):
   if action=='load':return {}
   return dict(detections=[],timing={k:0 for k in ['invoke_ms','preprocessing_ms','postprocessing_ms','total_ms']},image=dict(width=8,height=8))
  def decode():
   i=0;live.connection='connected'
   while not live.stop_event.wait(.01):
    i+=1;frame=(i,time.monotonic(),8,8,bytes(192));live.buffer.put(frame);live.preview_source.put(frame)
  with patch.object(worker,'request',side_effect=request),patch.object(lab,'close_workers'),patch.object(live,'_decode',side_effect=decode):
   live.start(dict(source='rtsp://host/a',fps=5,preview_fps=15));time.sleep(.85)
   self.assertGreater(live.preview_count,live.processed*1.7)
   self.assertLessEqual(len(live.preview_frames),2)
   live.stop();self.assertFalse(live.preview_thread.is_alive());self.assertFalse(live.decoder_thread.is_alive())
   self.assertIsNone(live.preview_source.value);self.assertIsNone(live.buffer.value)
  worker.process=None;lab.close()

 def test_preview_settings(self):
  from lab.config import settings
  cfg=settings()
  for fps in [5,10,15,25]:self.assertEqual(options(dict(source='rtsp://host/a',preview_fps=fps),cfg)['preview_fps'],fps)
  for value in [True,0,60,7]:
   with self.assertRaises(ValueError):options(dict(source='rtsp://host/a',preview_fps=value),cfg)
  with self.assertRaises(ValueError):options(dict(source='rtsp://host/a',nms_iou=0),cfg)

if __name__=='__main__':unittest.main()
