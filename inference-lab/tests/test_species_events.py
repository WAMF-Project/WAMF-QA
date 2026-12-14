"""Crop geometry, WAMF confidence semantics, and nonblocking event suppression."""
import hashlib
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from go2rtc_eval.classified_events import ClassifiedEvents, crop_box, prepare_crop
from lab.species import SpeciesClassifier, SpeciesClient


class SpeciesTests(unittest.TestCase):
    def test_fractional_clipped_crop_matches_original_rgb_and_wamf_resize(self):
        pixels = np.arange(19*13*3,dtype=np.uint8).reshape(13,19,3)
        box = {'x':-1.2,'y':3.8,'width':12.4,'height':20.1}
        tensor, meta = prepare_crop(pixels.tobytes(),19,13,box)
        self.assertEqual(meta['box_pixels_ltrb'],[0,3,12,13])
        # Independent reference uses WAMF's ndarray preprocessing contract.
        with Image.fromarray(pixels[3:13,0:12]) as crop, crop.convert('RGB') as rgb, rgb.resize((224,224)) as resized:
            reference = np.ascontiguousarray(np.array(resized,dtype=np.uint8)[None,...])
        self.assertEqual(tensor,reference.tobytes())
        self.assertEqual(meta['tensor_sha256'],hashlib.sha256(reference.tobytes()).hexdigest())
        self.assertEqual(meta['rgb_sha256'],hashlib.sha256(pixels[3:13,0:12].tobytes()).hexdigest())
        for invalid in ({'x':30,'y':0,'width':2,'height':2}, {'x':0,'y':0,'width':0,'height':2},
                        {'x':float('nan'),'y':0,'width':2,'height':2}):
            with self.assertRaises(ValueError):crop_box(invalid,19,13)

    def test_stable_rank_dequantization_background_and_strict_threshold(self):
        classifier=SpeciesClassifier.__new__(SpeciesClassifier)
        classifier.input={'index':0};classifier.output={'index':1,'quantization':(.00390625,0)}
        classifier.display=[str(i) for i in range(965)];classifier.categories=classifier.display
        classifier.identity={}
        raw=np.zeros((1,965),dtype=np.uint8);raw[0,8]=raw[0,9]=192
        class Interpreter:
            def set_tensor(self,index,tensor):
                assert tensor.dtype==np.uint8 and tensor.shape==(1,224,224,3)
            def invoke(self):pass
            def get_tensor(self,index):return raw
        classifier.interpreter=Interpreter()
        with tempfile.NamedTemporaryFile() as source:
            source.write(bytes(224*224*3));source.flush()
            result=classifier.classify(source.name,.7)
            self.assertEqual(result['confidence'],.75);self.assertTrue(result['accepted'])
            self.assertEqual([c['index'] for c in result['top_categories']],[8,9])
            self.assertEqual(classifier.classify(source.name,.75)['reason'],'below_threshold')
            raw[:]=0;raw[0,964]=255
            self.assertEqual(classifier.classify(source.name,.7)['reason'],'background')
            raw[:]=0
            self.assertEqual(classifier.classify(source.name,.7)['reason'],'no_usable_classification')

    def test_async_cooldown_per_camera_and_history_after_empty_frame(self):
        entered=threading.Event();release=threading.Event()
        class Client:
            process=None
            def request(self,action,**kw):
                if action=='load':return {'python':'3.14.11'}
                entered.set();release.wait(3)
                with open(kw['path'],'rb') as f:digest=hashlib.sha256(f.read()).hexdigest()
                return {'species':'test species','confidence':.875,'accepted':True,'tensor_sha256':digest}
            def close(self):self.closed=True
        client=Client();events=ClassifiedEvents(client=client)
        def result(frame,camera='one',label='bird'):
            return {'camera_id':camera,'frame_id':frame,'backend':'cuda','connection_generation':1,'invocation_number':frame,
                    'detections':[{'label':label,'confidence':.9,'box_pixels':{'x':1,'y':2,'width':5,'height':4}}]}
        rgb=bytes([10,20,30])*100
        events.start()
        try:
            with patch('go2rtc_eval.classified_events.time.monotonic',return_value=100):
                events.record(result(1),10,10,rgb)
            self.assertTrue(entered.wait(2))
            # The classifier is held blocked; callbacks still return immediately.
            with patch('go2rtc_eval.classified_events.time.monotonic',return_value=129.99):
                events.record(result(2),10,10,rgb)
                events.record(result(3,'two'),10,10,rgb)
            self.assertEqual(events.suppressed,1);self.assertEqual(events.busy,1)
            self.assertEqual(events.accepted,1)
            release.set();events.pending.join()
            with patch('go2rtc_eval.classified_events.time.monotonic',return_value=130):
                events.record(result(4),10,10,rgb)
            events.pending.join()
            self.assertEqual(events.completed,2)
            with patch('go2rtc_eval.classified_events.time.monotonic',return_value=131):
                events.record(result(5,'two'),10,10,rgb)
            events.pending.join()
            events.record(result(6,label='bench'),10,10,rgb)
            count,cards=events.snapshot()
            self.assertEqual(count,5);self.assertEqual(len(cards),3)
            self.assertEqual(cards[-1]['frame_id'],1)
            self.assertEqual(cards[-1]['detections'][0]['confidence'],.9)
            self.assertEqual(cards[-1]['classification']['confidence'],.875)
            self.assertEqual(events.diagnostics()['failed_events'],0)
        finally:release.set();events.close()
        self.assertFalse(events.thread.is_alive());self.assertTrue(client.closed)

    def test_shared_worker_uses_existing_python314_environment(self):
        command=SpeciesClient().command()
        self.assertIn('coral-e1-py314/bin/python',command[0])
        self.assertIn('--parent',command)


if __name__=='__main__':unittest.main()
