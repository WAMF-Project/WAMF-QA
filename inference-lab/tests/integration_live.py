"""Explicit host/RTSP/Coral integration checks, run after releasing UI models."""
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import urllib.request
import unittest
from benchmark_live import request, wait_running, ROOT

@unittest.skipUnless(os.environ.get('INFERENCE_LAB_RTSP_TESTS')=='1','Opt-in RTSP tests')
class Integration(unittest.TestCase):
    def tearDown(self):
        request('live/stop',{})
        self.assertEqual(Path('/sys/class/apex/apex_0/is_device_owned').read_text().strip(),'0')

    def test_unavailable_start_and_stop_reconnecting(self):
        request('live/start',dict(source='rtsp://127.0.0.1:1/unavailable'))
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            d=request('live/status')
            if d['error']:break
            time.sleep(.1)
        self.assertEqual(d['connection'],'reconnecting');self.assertIsNotNone(d['error'])
        start=time.monotonic();request('live/stop',{})
        self.assertLess(time.monotonic()-start,3)
        self.assertFalse(request('live/status')['active'])
        self.assertIsNone(request('live/status')['decoder_pid'])

    def test_invalid_source_http(self):
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as caught:
            request('live/start',dict(source='http://invalid/a'))
        self.assertEqual(caught.exception.code,400)
        caught.exception.close()
        self.assertFalse(request('live/status')['active'])

    def test_source_switch_and_repeated_lifecycle(self):
        server=int((ROOT/'.runtime-lab/inference-lab/server.pid').read_text())
        baseline=len(list(Path(f'/proc/{server}/fd').iterdir()))
        for backend,source in [('cpu','birdtest'),('coral','birdtest2'),('cpu','birdtest')]:
            other='birdtest2' if source=='birdtest' else 'birdtest'
            request('streams/'+other+'/stop',{},8080)
            request('streams/'+source+'/start',dict(filename=source+'.mp4',loop=True),8080)
            request('live/start',dict(source='rtsp://bird-lab:8555/'+source,backend=backend))
            d=wait_running();self.assertEqual(d['result']['backend'],backend)
            pid=d['decoder_pid']
            request('live/stop',{})
            self.assertFalse(Path(f'/proc/{pid}').exists())
            self.assertIsNone(request('live/status')['decoder_pid'])
            self.assertFalse(request('live/status')['active'])
        time.sleep(.3)
        self.assertLessEqual(len(list(Path(f'/proc/{server}/fd').iterdir())),baseline+5)

    def test_coral_unavailable_is_fatal_without_cpu_fallback(self):
        from lab.config import settings
        from lab.controller import Laboratory
        from lab.live import LiveSession
        lab=Laboratory(dict(settings(),delegate='/missing/libedgetpu.so'))
        live=LiveSession(lab);lab.live=live
        try:
            live.start(dict(source='rtsp://bird-lab:8555/birdtest',backend='coral'))
            live.thread.join(10)
            self.assertFalse(live.active);self.assertEqual(live.state,'failed')
            self.assertIn('missing',live.error.lower())
            self.assertIsNone(lab.workers['cpu'].process)
            self.assertIsNone(lab.workers['coral'].process)
        finally:lab.close()

    def test_worker_killed_explicit_failure(self):
        request('live/start',dict(source='rtsp://bird-lab:8555/birdtest',backend='coral'))
        wait_running()
        d=request('status');pid=d['workers']['coral']['diagnostics']['pid']
        os.kill(pid,signal.SIGKILL)
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            d=request('live/status')
            if not d['active']:break
            time.sleep(.1)
        self.assertEqual(d['state'],'failed');self.assertIn('worker',d['error'].lower())
        self.assertFalse(d['active']);self.assertIsNone(d['decoder_pid'])

    def test_shutdown_active_releases_resources(self):
        # A second isolated server uses a separate port and no UI model owner.
        p=subprocess.Popen([str(ROOT/'inference-lab/run.sh'),'--port','8091'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        def api(path,data=None):return request(path,data,8091)
        try:
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                try:api('live/status');break
                except OSError:time.sleep(.1)
            api('live/start',dict(source='rtsp://bird-lab:8555/birdtest',backend='coral'))
            deadline=time.monotonic()+30
            while time.monotonic()<deadline:
                d=api('live/status')
                if d['processed_frames']>2:break
                time.sleep(.1)
            self.assertGreater(d['processed_frames'],2)
            decoder=d['decoder_pid'];worker=api('status')['workers']['coral']['diagnostics']['pid']
            p.terminate();p.wait(timeout=15)
            self.assertFalse(Path(f'/proc/{decoder}').exists())
            self.assertFalse(Path(f'/proc/{worker}').exists())
        finally:
            if p.poll() is None:p.kill();p.wait()

if __name__=='__main__':unittest.main(verbosity=2)
