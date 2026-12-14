"""No hardware: opt-in JPEG suppression and integrated configuration contracts."""
import io
import hashlib
from pathlib import Path
import time
import unittest
from unittest.mock import Mock,patch
from PIL import Image
from lab.controller import Laboratory
from lab.live import LiveSession
from go2rtc_eval.harness import configuration,LAN_ADDRESS
from go2rtc_eval.coral_poc import LIVE, BirdCards, CARD_LIMIT


class CoralPOCTests(unittest.TestCase):
    def result(self, seq=1, label='bird'):
        return {'frame_id':seq,'connection_generation':1,'invocation_number':seq,'backend':'coral',
                'detections':[{'label':label,'confidence':.75,'box_pixels':{'x':10,'y':20,'width':60,'height':50}}]}

    def test_cards_filter_classes_count_every_positive_and_match_frame(self):
        cards=BirdCards();rgb=bytes(100*100*3)
        with patch('go2rtc_eval.coral_poc.time.monotonic',side_effect=[10,10.2,11.2]):
            cards.record(self.result(label='bench'),100,100,rgb)
            cards.record(self.result(1),100,100,rgb)
            cards.record(self.result(2),100,100,rgb)
            cards.record(self.result(3),100,100,rgb)
        count,items=cards.snapshot();self.assertEqual(count,3);self.assertEqual(len(items),2)
        card=items[-1];self.assertEqual(card['frame_id'],1);self.assertEqual(card['invocation_number'],1)
        self.assertEqual(card['detections'],self.result()['detections'])
        self.assertEqual(card['source_rgb_sha256'],hashlib.sha256(rgb).hexdigest())
        metadata,jpeg=cards.image(card['image_url'])
        self.assertEqual(hashlib.sha256(jpeg).hexdigest(),metadata['jpeg_sha256'])
        with Image.open(io.BytesIO(jpeg)) as im:
            self.assertEqual(im.size,(100,100))
            r,g,b=im.getpixel((11,45));self.assertGreater(g,150);self.assertLess(r,100)
            self.assertEqual(im.getpixel((95,95)),(0,0,0))

    def test_card_history_and_byte_limits_evict_old_images(self):
        cards=BirdCards();rgb=bytes(100*100*3)
        with patch('go2rtc_eval.coral_poc.time.monotonic',side_effect=range(100)):
            for seq in range(CARD_LIMIT+3):cards.record(self.result(seq),100,100,rgb)
        self.assertEqual(len(cards.snapshot()[1]),CARD_LIMIT)
        self.assertIsNone(cards.image('/detections/1-0.jpg'))
        one_size=len(cards.cards[-1][1])
        with patch('go2rtc_eval.coral_poc.CARD_BYTES',one_size*2),patch('go2rtc_eval.coral_poc.time.monotonic',return_value=100):
            cards.record(self.result(99),100,100,rgb)
        self.assertLessEqual(cards.bytes,one_size*2);self.assertLessEqual(len(cards.cards),2)
        with patch('go2rtc_eval.coral_poc.CARD_BYTES',1),patch('go2rtc_eval.coral_poc.time.monotonic',return_value=102):
            cards.record(self.result(100),100,100,rgb)
        self.assertIsNone(cards.image('/detections/1-100.jpg'))

    def test_restream_is_loopback_preload_and_login_absent(self):
        cfg=configuration(Path('/private/public'),11984,LAN_ADDRESS,18554)
        self.assertEqual(cfg['rtsp']['listen'],'127.0.0.1:18554')
        self.assertEqual(cfg['preload'],{'qa_preview':'video'})
        self.assertEqual(len(cfg['streams']),1)
        self.assertNotIn('username',cfg['api']);self.assertNotIn('password',cfg['api'])
        self.assertEqual(cfg['api']['allow_paths'],['/','/api/ws'])
        self.assertNotIn('ffmpeg',cfg['app']['modules'])
        self.assertIn("p.mode='mse';p.media='video'",LIVE)

    def test_no_preview_encoding_but_on_demand_snapshot_survives(self):
        lab=Laboratory();live=LiveSession(lab,jpeg_preview=False);lab.live=live
        worker=lab.workers['cpu'];worker.process=Mock();worker.process.poll.return_value=None
        def request(action,**kw):
            if action=='load':return {'backend':'cpu'}
            return {'detections':[],'timing':{k:0 for k in ['invoke_ms','preprocessing_ms','postprocessing_ms','total_ms']},'image':{'width':8,'height':8}}
        def decode():
            i=0;live.connection='connected'
            while not live.stop_event.wait(.005):
                i+=1;live.buffer.put((i,time.monotonic(),8,8,bytes(8*8*3)))
        try:
            with patch.object(worker,'request',side_effect=request),patch.object(lab,'close_workers'),patch.object(live,'_decode',side_effect=decode):
                try:
                    with patch.object(Image.Image,'save',autospec=True) as encode:
                        live.start({'source':'rtsp://127.0.0.1:18554/qa_preview','backend':'cpu'})
                        end=time.monotonic()+3
                        while live.processed<3 and time.monotonic()<end:time.sleep(.02)
                        self.assertGreaterEqual(live.processed,3);encode.assert_not_called()
                    self.assertIsNone(live.preview_thread);self.assertEqual(live.preview_count,0)
                    self.assertEqual(live.snapshot()['buffers']['inference_jpegs'],0)
                    seq,jpeg=live.diagnostic_snapshot();self.assertGreater(seq,0);self.assertTrue(jpeg.startswith(b'\xff\xd8'))
                finally:live.stop();worker.process=None
            self.assertIsNone(live.diagnostic_snapshot())
        finally:lab.close()

    def test_result_callback_receives_the_actual_inference_rgb(self):
        lab=Laboratory();observed=[]
        def completed(result,width,height,rgb):observed.append((result,width,height,rgb))
        live=LiveSession(lab,jpeg_preview=False,on_result=completed);lab.live=live
        worker=lab.workers['cpu'];worker.process=Mock();worker.process.poll.return_value=None
        def request(action,**kw):
            if action=='load':return {'backend':'cpu'}
            return {'detections':[],'timing':{k:0 for k in ['invoke_ms','preprocessing_ms','postprocessing_ms','total_ms']},'image':{'width':8,'height':8}}
        rgb=bytes([60,90,120])*64
        def decode():
            live.connection='connected'
            live.buffer.put((123,time.monotonic(),8,8,rgb));live.stop_event.wait()
        try:
            with patch.object(worker,'request',side_effect=request),patch.object(lab,'close_workers'),patch.object(live,'_decode',side_effect=decode):
                try:
                    live.start({'source':'rtsp://127.0.0.1:18554/qa_preview','backend':'cpu'})
                    end=time.monotonic()+3
                    while not observed and time.monotonic()<end:time.sleep(.01)
                    self.assertEqual(len(observed),1)
                    result,w,h,actual=observed[0];self.assertEqual(result['frame_id'],123)
                    self.assertEqual((w,h,actual),(8,8,rgb));self.assertEqual(result['image'],{'width':8,'height':8})
                finally:live.stop();worker.process=None
        finally:lab.close()


if __name__=='__main__':unittest.main()
