"""Ordinary tests: no accelerator or network required."""
import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

from lab.config import settings
from lab.controller import Laboratory, WorkerError
from lab.geometry import validate_region, region_pixels, remap, filter_classes
from lab.live import LatestFrame, LiveSession, validate_source, options
from lab.web import create_app


class LiveTests(unittest.TestCase):
    def test_source(self):
        for url in ['rtsp://bird-lab:8555/birdtest', 'rtsp://127.0.0.1/a', 'rtsp://user:pass@host:8555/a']:
            self.assertEqual(validate_source(url), url)
        for url in ['', None, 'http://host/a', '-rtsp_transport', 'rtsp:///a', 'rtsp://host:bad/a', 'rtsp://host/a\n', 'rtsp://host/a#x']:
            with self.assertRaises(ValueError): validate_source(url)

    def test_region(self):
        self.assertIsNone(validate_region(None))
        self.assertEqual(region_pixels([.1,.2,.8,.9],100,200), (10,40,80,180))
        self.assertEqual(region_pixels(None,100,200), (0,0,100,200))
        for region in [[1,0,0,1],[0,0,0,1],[0,0,2,1],[0,0,float('nan'),1],[False,0,1,1]]:
            with self.assertRaises(ValueError): validate_region(region)
        with self.assertRaises(ValueError): region_pixels([0,0,.001,.001],100,100)

    def test_mapping_filter(self):
        detections=[dict(class_id=15,box_pixels=dict(x=3,y=4,width=5,height=6))]
        result=remap(detections,(10,20,80,90))
        self.assertEqual(result[0]['box_pixels'],dict(x=13,y=24,width=5,height=6))
        self.assertEqual(detections[0]['box_pixels']['x'],3)
        self.assertEqual(filter_classes(result,None),result)
        self.assertEqual(filter_classes(result,[15,16]),result)
        self.assertEqual(filter_classes(result,[]),[])
        self.assertEqual(filter_classes(result,[17]),[])

    def test_single_slot(self):
        buffer=LatestFrame()
        for i in range(1000): buffer.put(i)
        self.assertEqual(buffer.replaced,999)
        self.assertEqual(buffer.take(),999)
        self.assertIsNone(buffer.take())

    def test_settings(self):
        data=dict(source='rtsp://host/a')
        cfg=settings()
        self.assertEqual(options(data,cfg)['fps'],5)
        self.assertIsNone(options(data,cfg)['classes'])
        for field,value in [('fps',0),('fps',float('nan')),('fps',True),('threshold',2),('backend','cuda'),('classes',[999])]:
            with self.assertRaises(ValueError): options(dict(data,**{field:value}),cfg)

    def test_even_sample_rolling_median(self):
        lab=Laboratory();live=LiveSession(lab)
        keys=['invoke_ms','preprocessing_ms','postprocessing_ms','total_ms',
              'acquisition_to_processing_ms','acquisition_to_result_ms','preview_encode_ms','worker_roundtrip_ms']
        for value in [1,3]:live.samples.append(dict(at=time.monotonic(),**{k:value for k in keys}))
        self.assertEqual(live.snapshot()['rolling']['invoke_ms'],dict(median=2,p95=3))
        lab.close()

    def test_frame_expiry_and_static_exclusion(self):
        lab=Laboratory();app=create_app(lab);client=app.test_client();live=lab.live
        live.frames.append((123,b'jpeg',{'frame_id':123}))
        self.assertEqual(client.get('/api/live/frame/123').data,b'jpeg')
        self.assertEqual(client.get('/api/live/frame/124').status_code,410)
        with patch.object(LiveSession,'active',new=property(lambda _:True)):
            self.assertEqual(client.post('/api/detect',json={}).status_code,409)
            self.assertEqual(client.post('/api/compare',json={}).status_code,409)
            self.assertEqual(client.post('/api/load',json={}).status_code,409)
        lab.close()

    def test_worker_failure_cleanup(self):
        lab=Laboratory();live=LiveSession(lab);lab.live=live
        with patch.object(lab.workers['cpu'],'request',side_effect=WorkerError('test','broken worker')):
            live.start(dict(source='rtsp://host/a'))
            live.thread.join(3)
            self.assertFalse(live.active)
            self.assertEqual(live.state,'failed')
            self.assertIn('broken worker',live.error)
            self.assertFalse((Path('.runtime-lab/inference-lab/live-frame.rgb')).exists())
        live.stop();live.stop();lab.close()

    def test_crop_real_pixels(self):
        from PIL import Image
        image=Image.new('RGB',(100,200));image.putpixel((10,40),(123,45,67))
        crop=image.crop(region_pixels([.1,.2,.8,.9],100,200))
        self.assertEqual(crop.size,(70,140));self.assertEqual(crop.getpixel((0,0)),(123,45,67))


if __name__=='__main__': unittest.main()

class LiveLifecycleTests(unittest.TestCase):
    def test_reconnect_backoff_and_stop(self):
        lab=Laboratory();live=LiveSession(lab);lab.live=live
        live.settings=options(dict(source='rtsp://host/a'),lab.config)
        live.started=time.monotonic()
        with patch.object(live,'_communicate',side_effect=RuntimeError('offline')) as probe:
            thread=threading.Thread(target=live._decode);thread.start()
            time.sleep(.12)
            self.assertEqual(probe.call_count,1)
            self.assertEqual(live.connection,'reconnecting')
            self.assertIn('offline',live.error)
            live.stop_event.set();thread.join(.5)
            self.assertFalse(thread.is_alive())
        lab.close()

    def test_sampling_latest_and_clean_release(self):
        from unittest.mock import Mock
        lab=Laboratory();live=LiveSession(lab);lab.live=live
        worker=lab.workers['cpu'];worker.process=Mock();worker.process.poll.return_value=None
        calls=[]
        def request(action,**kw):
            if action=='load':return {}
            if action=='detect':
                calls.append(time.monotonic())
                return dict(detections=[],timing={k:0 for k in ['invoke_ms','preprocessing_ms','postprocessing_ms','total_ms']},image=dict(width=8,height=8))
        def decode():
            i=0
            while not live.stop_event.wait(.005):
                i+=1;live.buffer.put((i,time.monotonic(),8,8,bytes(8*8*3)))
        with patch.object(worker,'request',side_effect=request),patch.object(lab,'close_workers'),patch.object(live,'_decode',side_effect=decode):
            live.start(dict(source='rtsp://host/a',fps=5))
            time.sleep(.75);live.stop()
            self.assertGreaterEqual(len(calls),3);self.assertLessEqual(len(calls),5)
            self.assertTrue(all(b-a>=.18 for a,b in zip(calls,calls[1:])))
            self.assertGreater(live.buffer.replaced,0)
            self.assertFalse(live.active)
            self.assertFalse(live.decoder_thread.is_alive())
        worker.process=None;lab.close()
