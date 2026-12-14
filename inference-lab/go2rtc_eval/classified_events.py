"""One bounded asynchronous classification path shared by Coral and CUDA."""
import copy
from datetime import datetime, timezone
import hashlib
import math
import queue
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image

from lab.config import LOCAL
from lab.species import SpeciesClient
from .coral_poc import BirdCards


def crop_box(box, width, height):
    """Enclose fractional native coordinates, clip, and reject empty crops."""
    x, y, w, h = (float(box[k]) for k in ('x','y','width','height'))
    if not all(math.isfinite(v) for v in (x,y,w,h)) or w <= 0 or h <= 0:
        raise ValueError('Invalid bird box')
    bounds = (max(0,min(width,math.floor(x))), max(0,min(height,math.floor(y))),
              max(0,min(width,math.ceil(x+w))), max(0,min(height,math.ceil(y+h))))
    if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
        raise ValueError('Empty bird crop')
    return bounds


def prepare_crop(rgb, width, height, box):
    bounds = crop_box(box, width, height)
    with Image.frombytes('RGB', (width,height), rgb) as image, image.crop(bounds) as crop:
        crop_hash = hashlib.sha256(crop.tobytes()).hexdigest()
        # Same Pillow RGB direct resize as WAMF speciesid._snapshot_array;
        # no JPEG round trip, scaling, padding, or numeric normalisation.
        with crop.convert('RGB') as converted, converted.resize((224,224)) as resized:
            tensor = resized.tobytes()
    return tensor, {'box_pixels_ltrb':list(bounds), 'rgb_sha256':crop_hash,
                    'tensor_sha256':hashlib.sha256(tensor).hexdigest(),
                    'input_shape':[1,224,224,3], 'input_dtype':'uint8', 'resize':'Pillow default BICUBIC'}


class ClassifiedEvents(BirdCards):
    def __init__(self, cooldown=30., threshold=.7, client=None):
        super().__init__(interval=0)
        self.cooldown, self.threshold = cooldown, threshold
        self.client = client or SpeciesClient()
        self.pending = queue.Queue(maxsize=1)
        self.stopping = threading.Event()
        self.thread = None
        self.last_accepted = {}  # This POC has one fixed camera; reconnects do not reset it.
        self.suppressed = self.busy = self.accepted = self.completed = self.failed = 0
        self.inflight = False
        self.error = None
        self.identity = None

    def start(self):
        self.identity = self.client.request('load')  # fail before detection if incompatible
        self.thread = threading.Thread(target=self._work, name='species-events')
        self.thread.start()

    def record(self, result, width, height, rgb):
        birds = [d for d in result['detections'] if d['label'] == 'bird']
        if not birds or self.stopping.is_set():
            return
        now = time.monotonic()
        camera = result.get('camera_id', 'qa_preview')
        with self.lock:
            self.count += 1
            if now-self.last_accepted.get(camera,float('-inf')) < self.cooldown:
                self.suppressed += 1
                return
            if self.inflight:
                self.busy += 1
                return
            # One representative bird per event: highest object confidence.
            event = copy.deepcopy(result)
            event['detections'] = [copy.deepcopy(max(birds,key=lambda d:d['confidence']))]
            event['timestamp'] = datetime.now(timezone.utc).isoformat()
            event['camera_id'] = camera
            self.pending.put_nowait((event,width,height,rgb))
            self.last_accepted[camera] = now
            self.inflight = True
            self.accepted += 1

    def _work(self):
        while not self.stopping.is_set() or not self.pending.empty():
            try:
                result,width,height,rgb = self.pending.get(timeout=.1)
            except queue.Empty:
                continue
            try:
                tensor, crop = prepare_crop(rgb,width,height,result['detections'][0]['box_pixels'])
                # Existing bounded worker protocol uses a private, single-use tensor file.
                with tempfile.NamedTemporaryFile(dir=LOCAL/'tmp',suffix='.species.rgb') as transfer:
                    transfer.write(tensor);transfer.flush()
                    classification = self.client.request('classify',path=transfer.name,threshold=self.threshold)
                if classification['tensor_sha256'] != crop['tensor_sha256']:
                    raise RuntimeError('Classifier crop transport hash mismatch')
                classification['crop'] = crop
                result['classification'] = classification
                BirdCards.record(self,result,width,height,rgb,count_result=False)
                with self.lock:
                    self.completed += 1
                    self.error = None
            except Exception as exc:
                with self.lock:
                    self.failed += 1
                    self.error = str(exc)
            finally:
                with self.lock:
                    self.inflight = False
                self.pending.task_done()

    def diagnostics(self):
        with self.lock:
            return {'identity':self.identity, 'cooldown_seconds':self.cooldown,
                    'species_threshold':self.threshold, 'accepted_events':self.accepted,
                    'completed_events':self.completed, 'suppressed_bird_results':self.suppressed,
                    'busy_bird_results':self.busy, 'failed_events':self.failed,
                    'inflight':self.inflight, 'error':self.error,
                    'worker_pid':self.client.process.pid if self.client.process else None}

    def close(self):
        self.stopping.set()
        try:
            if self.thread is not None:
                self.thread.join(timeout=35)
                if self.thread.is_alive():
                    raise RuntimeError('Species event thread did not stop')
        finally:
            self.client.close()
