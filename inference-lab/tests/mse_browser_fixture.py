"""Finite original-file browser fixture, in-memory stream copy only. No RTSP.

Invoked only by mse_browser_smoke.cjs; this is not the experimental entry point.
"""
import os
import signal
import subprocess
import threading

from mse_poc.mp4 import StreamParser
from mse_poc.server import Server, Store, RequestError, command

cmd=command('/home/ian/frigate-test-videos/birdtest.mp4')
i=cmd.index('-rtsp_transport');del cmd[i:i+4]
i=cmd.index('-map');cmd[i:i]=['-t','14']
data=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=20).stdout
parser=StreamParser();items=[]
for at in range(0,len(data),8191):items.extend(parser.feed(data[at:at+8191]))
parser.finish()
class FixtureStore(Store):
    injected = False
    def reserve(self, token, generation, kind, after=None):
        if (os.environ.get('MSE_SMOKE_RESYNC') == '1' and not self.injected
                and generation == 0 and kind == 'fragment' and after >= 15):
            self.injected = True
            raise RequestError(409, 'cursor_expired')
        return super().reserve(token, generation, kind, after)
store=FixtureStore()
# Pace the finite original sample so joining the live tail still has future
# frames to present. Publishing the entire file first can exhaust that tail
# before the first 1 Hz diagnostics sample on a slow browser startup.
for item in items[:5]:store.publish(parser,item)
finished=threading.Event()
def publish():
    for item in items[5:]:
        if finished.wait((item.end-item.start)/parser.config.timescale):return
        store.publish(parser,item)
producer=threading.Thread(target=publish,daemon=True)
producer.start()
server=Server(('127.0.0.1',0),store)
def stop(*_):threading.Thread(target=server.shutdown,daemon=True).start()
signal.signal(signal.SIGTERM,stop)
deadline=threading.Timer(25,stop);deadline.daemon=True;deadline.start()
print(f'http://127.0.0.1:{server.server_port}/',flush=True)
try:server.serve_forever(poll_interval=.1)
finally:deadline.cancel();finished.set();producer.join(1);server.server_close()
