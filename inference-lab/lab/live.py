"""One RTSP decoder, a single replaceable RGB frame, and one inference owner.

FFprobe supplies declared source metadata. FFmpeg decodes native resolution RGB;
there is no JPEG in the inference path. By default completed inference frames
have a matching JPEG and monotonically increasing ID. The go2rtc POC opts out
of JPEG previews and keeps one processed RGB frame for requested snapshots.
"""
import io
import json
import math
import os
from pathlib import Path
import selectors
from statistics import median
import subprocess
import threading
import time
import uuid
from urllib.parse import urlsplit
from collections import deque

from PIL import Image
from lab.config import STATE, MODEL_ID, FILES, digest
from lab.controller import WorkerError
from lab.geometry import validate_region, region_pixels, filter_classes, suppress
from lab.presentation import overlay_for
from lab.preprocess import prepare_rgb

PRESETS = ['rtsp://bird-lab:8555/birdtest', 'rtsp://bird-lab:8555/birdtest2']


def validate_source(value):
    if not isinstance(value, str) or len(value) > 2048 or any(c.isspace() or ord(c)<32 for c in value):
        raise ValueError('Enter an RTSP URL without whitespace')
    try:
        u = urlsplit(value)
        port = u.port
        if u.scheme != 'rtsp' or not u.hostname or not u.path.strip('/') or u.fragment or (port is not None and port < 1):
            raise ValueError()
    except ValueError:
        raise ValueError('Expected rtsp://host[:port]/path') from None
    return value


def labels(config):
    path = Path(config['models_dir']) / FILES['labels'][0]
    if digest(path) != FILES['labels'][1]:
        raise ValueError('Label map identity differs from verified artifact')
    return {int(line.split(maxsplit=1)[0]): line.split(maxsplit=1)[1].strip()
            for line in path.read_text().splitlines() if line.strip()}


def options(data, config):
    if not isinstance(data, dict):
        raise ValueError('Expected settings object')
    source = validate_source(data.get('source'))
    backend = data.get('backend', 'cpu')
    if backend not in ['cpu', 'coral'] or data.get('model', MODEL_ID) != MODEL_ID:
        raise ValueError('Unknown backend or model')
    fps, threshold = data.get('fps', 5), data.get('threshold', .5)
    for value, lower, upper, name in [(fps, .2, 30, 'FPS'), (threshold, 0, 1, 'Threshold')]:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not lower <= value <= upper:
            raise ValueError(f'{name} outside supported range {lower}–{upper}')
    classes = data.get('classes')
    if classes is not None and (not isinstance(classes, list) or any(type(c) is not int or c not in labels(config) for c in classes)):
        raise ValueError('Unknown target class')
    preview_fps = data.get('preview_fps', 15)
    if type(preview_fps) is not int or preview_fps not in [5,10,15,25]:
        raise ValueError('Preview FPS must be 5, 10, 15 or 25')
    nms_iou = data.get('nms_iou')
    suppress([], nms_iou)  # validate even when there are no detections
    region = validate_region(data.get('region'))
    return dict(source=source, backend=backend, model=MODEL_ID, fps=fps,
                threshold=threshold, classes=classes, region=region, preview_fps=preview_fps, nms_iou=nms_iou)


class LatestFrame:
    def __init__(self):
        self.lock = threading.Lock()
        self.value = None
        self.replaced = 0

    def put(self, frame):
        with self.lock:
            if self.value is not None:
                self.replaced += 1
            self.value = frame

    def take(self):
        with self.lock:
            frame, self.value = self.value, None
            return frame


class LiveSession:
    def __init__(self, lab, jpeg_preview=True, on_result=None, settings_parser=options, frame_preparer=prepare_rgb):
        self.lab = lab
        self.jpeg_preview = jpeg_preview
        self.on_result = on_result
        self.settings_parser = settings_parser
        self.frame_preparer = frame_preparer
        self.snapshot_rgb = None
        self.lock = threading.RLock()
        self.lifecycle = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.decoder_thread = None
        self.process = None
        self.buffer = LatestFrame()
        self.frames = deque(maxlen=2)
        self.preview_source = LatestFrame()
        self.preview_frames = deque(maxlen=2)
        self.preview_samples = deque(maxlen=3000)
        self.preview_thread = None
        self.session_id = None
        self.connection_generation = 0
        self.minimum_frame_id = 0
        self.preview_count = 0
        self.emission_fps = 30
        self._rolling_cache = (0, {})
        self.samples = deque(maxlen=3000)
        self.state = 'stopped'
        self.error = None
        self.settings = None
        self.sequence = 0
        self.decoded = 0
        self.processed = 0
        self.attempts = 0
        self.metadata = None
        self.started = None
        self.first_inference = None
        self.identity = None
        self.first_frame_ms = None
        self.first_detection_ms = None
        self.connection = 'stopped'

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, data):
        config = self.settings_parser(data, self.lab.config)
        with self.lifecycle:
            if self.active:
                raise ValueError('Stop the active stream before starting another')
            with self.lab.lock:
                self.lab.close_workers()
                self.settings = config
                self.error = None
                self.state = 'starting'
                self.connection = 'connecting'
                self.frames.clear()
                self.snapshot_rgb = None
                self.preview_frames.clear()
                self.preview_samples.clear()
                self.preview_source = LatestFrame()
                self.session_id = uuid.uuid4().hex
                self.connection_generation = 0
                self.minimum_frame_id = self.sequence+1
                self.preview_count = 0
                self._rolling_cache = (0, {})
                self.samples.clear()
                self.buffer = LatestFrame()
                self.decoded = self.processed = self.attempts = 0
                self.metadata = None
                self.first_inference = None
                self.identity = None
                self.first_frame_ms = self.first_detection_ms = None
                self.started = time.monotonic()
                self.stop_event.clear()
                self.thread = threading.Thread(target=self._run, name='live-inference', daemon=True)
                self.thread.start()

    def update(self, data):
        # Source, model and backend changes require Stop/Start.
        with self.lock:
            if not self.active:
                raise ValueError('Start detection first')
            if set(data) - {'threshold', 'fps', 'classes', 'region', 'preview_fps', 'nms_iou'}:
                raise ValueError('Source/backend/model changes require Stop/Start')
            updated = self.settings_parser(dict(self.settings, **data), self.lab.config)
            if self.metadata:
                region_pixels(updated['region'], self.metadata['width'], self.metadata['height'])
            self.settings = updated

    def stop(self):
        with self.lifecycle:
            self.stop_event.set()
            self._kill_decoder()
            if self.thread and self.thread is not threading.current_thread():
                self.thread.join(self.lab.config['timeout_s'] + 12)
                if self.thread.is_alive():
                    raise RuntimeError('Live worker did not stop within deadline')
            self.state = 'stopped'
            self.connection = 'stopped'
            self.frames.clear()
            self.snapshot_rgb = None
            self.preview_frames.clear()
            self.preview_source.take()
            self.buffer.take()

    def _kill_decoder(self):
        with self.lock:
            p = self.process
            if p and p.poll() is None:
                p.kill()

    def _communicate(self, command, timeout):
        with self.lock:
            if self.stop_event.is_set():
                raise InterruptedError('Stopped')
            p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.process = p
        try:
            out, err = p.communicate(timeout=timeout)
            if p.returncode:
                raise RuntimeError(err.decode(errors='replace')[-1000:])
            return out
        finally:
            if p.poll() is None:
                p.kill()
            p.communicate()
            with self.lock:
                if self.process is p:
                    self.process = None

    def _decode(self):
        failures = 0
        while not self.stop_event.is_set():
            self.attempts += 1
            self.connection = 'connecting' if self.attempts == 1 else 'reconnecting'
            p = None
            try:
                source = self.settings['source']
                raw = self._communicate(['ffprobe', '-v', 'error', '-rtsp_transport', 'tcp',
                    '-timeout', '4000000', '-select_streams', 'v:0', '-show_entries',
                    'stream=width,height,r_frame_rate,codec_name', '-of', 'json', source], 7)
                meta = json.loads(raw)['streams'][0]
                width, height = int(meta['width']), int(meta['height'])
                if width < 8 or height < 8 or width*height > 8_294_400:
                    raise ValueError('Source resolution outside 8 pixels–8.3 megapixels')
                self.metadata = meta
                region_pixels(self.settings['region'], width, height)
                with self.lock:
                    if self.stop_event.is_set():
                        break
                    log = (STATE / 'live-decoder.stderr').open('ab')
                    p = subprocess.Popen(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
                        '-rtsp_transport', 'tcp', '-timeout', '4000000', '-threads', '2',
                        '-i', source, '-map', '0:v:0', '-an', '-sn', '-threads', '2',
                        '-vf', 'fps=30', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'], stdout=subprocess.PIPE, stderr=log)
                    log.close()
                    self.process = p
                    self.connection_generation += 1
                size = width*height*3
                pending = bytearray()
                last = time.monotonic()
                with selectors.DefaultSelector() as selector:
                    selector.register(p.stdout, selectors.EVENT_READ)
                    while not self.stop_event.is_set():
                        if not selector.select(.2):
                            if time.monotonic()-last > 6:
                                raise TimeoutError('No complete video frame for six seconds')
                            continue
                        chunk = os.read(p.stdout.fileno(), min(size-len(pending), 262144))
                        if not chunk:
                            raise RuntimeError('RTSP decoder ended; publisher may be offline. ' + (STATE / 'live-decoder.stderr').read_text(errors='replace')[-600:])
                        pending.extend(chunk)
                        if len(pending) == size:
                            last = time.monotonic()
                            failures = 0
                            self.sequence += 1
                            self.decoded += 1
                            if self.first_frame_ms is None:
                                self.first_frame_ms = (last-self.started)*1000
                            frame = (self.sequence, last, width, height, bytes(pending))
                            self.buffer.put(frame)
                            if self.jpeg_preview:
                                self.preview_source.put(frame)
                            pending.clear()
                            self.connection = 'connected'
                            self.error = None
            except Exception as exc:
                if not self.stop_event.is_set():
                    failures += 1
                    self.error = str(exc)
                    self.connection = 'reconnecting'
                    self.buffer.take()
                    with self.lock:
                        self.frames.clear()
                        self.snapshot_rgb = None
                        self.preview_frames.clear()
                        self.preview_source.take()
                        self.minimum_frame_id = self.sequence+1
            finally:
                if p:
                    if p.poll() is None:
                        p.kill()
                    p.wait()
                    p.stdout.close()
                    with self.lock:
                        if self.process is p:
                            self.process = None
            # Infinite retries with capped, interruptible delay; never a busy loop.
            if failures >= 20:
                self.error = 'Twenty consecutive connection failures; stop/start required. ' + str(self.error)
                self.state = 'failed'
                self.stop_event.set()
            self.stop_event.wait(min(5, max(1, failures)))

    def _run(self):
        path = STATE / ('live-tensor-' + uuid.uuid4().hex + '.rgb')
        try:
            cfg = self.settings
            worker = self.lab.workers[cfg['backend']]
            with self.lab.lock:
                self.identity = worker.request('load', model=cfg['model'])
            self.decoder_thread = threading.Thread(target=self._decode, name='rtsp-decoder', daemon=True)
            self.decoder_thread.start()
            if self.jpeg_preview:
                self.preview_thread = threading.Thread(target=self._preview, name='preview-encoder', daemon=True)
                self.preview_thread.start()
            due = time.monotonic()
            while not self.stop_event.is_set():
                if self.stop_event.wait(max(0, due-time.monotonic())):
                    break
                frame = self.buffer.take()
                if frame is None:
                    self.stop_event.wait(.02)
                    continue
                with self.lock:
                    cfg = dict(self.settings)
                seq, acquired, width, height, rgb = frame
                begin = time.monotonic()
                due = begin + 1/cfg['fps']
                generation = self.connection_generation
                tensor, crop_box, preprocess = self.frame_preparer(rgb, width, height, cfg['region'])
                transfer_begin = time.monotonic()
                path.write_bytes(tensor)
                tensor_write_ms = (time.monotonic()-transfer_begin)*1000
                with self.lab.lock:
                    if worker.process is None or worker.process.poll() is not None:
                        raise WorkerError('worker_exit', 'Live inference worker exited; stop/start required')
                    result = worker.request('detect', path=str(path), prepared=dict(width=width,height=height,crop_box=crop_box),
                        threshold=cfg['threshold'], model=cfg['model'], region=cfg['region'])
                # Preserve worker-only read time and account for parent preprocessing.
                result['timing'].update(preprocess)
                result['timing']['tensor_write_ms'] = tensor_write_ms
                result['timing']['preprocessing_ms'] += preprocess['video_preprocessing_ms']
                result['timing']['total_ms'] += preprocess['video_preprocessing_ms']
                result['session_id'] = self.session_id
                result['connection_generation'] = generation
                result['threshold_detections'] = result['detections']
                result['threshold_detection_count'] = len(result['detections'])
                result['detections'] = filter_classes(result['detections'], cfg['classes'])
                result['target_detections'] = result['detections']
                result['detections'], result['suppressed'] = suppress(result['detections'], cfg['nms_iou'])
                result['detection_count'] = len(result['detections'])
                infer_done = time.monotonic()
                output = io.BytesIO()
                if self.jpeg_preview:
                    with Image.frombytes('RGB', (width,height), rgb) as image:
                        image.save(output, format='JPEG', quality=80)
                done = time.monotonic()
                result.update(frame_id=seq, acquired_monotonic=acquired, settings=cfg,
                    acquisition_to_processing_ms=(begin-acquired)*1000,
                    acquisition_to_result_ms=(done-acquired)*1000,
                    worker_roundtrip_ms=(infer_done-begin)*1000,
                    preview_encode_ms=(done-infer_done)*1000)
                if self.first_inference is None:
                    self.first_inference = dict(timing=result['timing'], worker_roundtrip_ms=result['worker_roundtrip_ms'])
                self.processed += 1
                if self.first_detection_ms is None:
                    self.first_detection_ms = (done-self.started)*1000
                with self.lock:
                    if generation != self.connection_generation or seq < self.minimum_frame_id or self.connection != 'connected':
                        continue
                    self.frames.append((seq, output.getvalue(), result))
                    if not self.jpeg_preview:
                        self.snapshot_rgb = (seq, width, height, rgb)
                    self.samples.append(dict(frame_id=seq, at=done, **result['timing'],
                        acquisition_to_processing_ms=result['acquisition_to_processing_ms'],
                        acquisition_to_result_ms=result['acquisition_to_result_ms'],
                        preview_encode_ms=result['preview_encode_ms'],
                        worker_roundtrip_ms=result['worker_roundtrip_ms']))
                if self.on_result is not None:
                    self.on_result(result, width, height, rgb)
                self.state = 'running'
        except Exception as exc:
            self.error = f'{type(exc).__name__}: {exc}'
            self.state = 'failed'
        finally:
            self.stop_event.set()
            self._kill_decoder()
            if self.decoder_thread:
                self.decoder_thread.join(10)
            if self.preview_thread:
                self.preview_thread.join(5)
            self.preview_source.take()
            self.preview_frames.clear()
            with self.lab.lock:
                self.lab.close_workers()
            self.buffer.take()
            path.unlink(missing_ok=True)

    def diagnostic_snapshot(self):
        """Encode only an explicit diagnostic request; never the live video path."""
        with self.lock:
            frame = self.snapshot_rgb
        if frame is None:
            return None
        seq, width, height, rgb = frame
        output = io.BytesIO()
        with Image.frombytes('RGB', (width, height), rgb) as image:
            image.save(output, format='JPEG', quality=80)
        return seq, output.getvalue()

    def _preview(self):
        due = time.monotonic()
        try:
            while not self.stop_event.is_set():
                if self.stop_event.wait(max(0, due-time.monotonic())):
                    break
                frame = self.preview_source.take()
                if frame is None:
                    self.stop_event.wait(.005)
                    continue
                seq, acquired, width, height, rgb = frame
                generation = self.connection_generation
                begin = time.monotonic()
                due = begin + 1/self.settings['preview_fps']
                output = io.BytesIO()
                with Image.frombytes('RGB', (width,height), rgb) as image:
                    image.save(output, format='JPEG', quality=80)
                done = time.monotonic()
                with self.lock:
                    if generation == self.connection_generation and seq >= self.minimum_frame_id and self.connection == 'connected':
                        self.preview_frames.append((seq, output.getvalue(), dict(acquired_monotonic=acquired,width=width,height=height,generation=generation)))
                        self.preview_count += 1
                        self.preview_samples.append(dict(at=done,ms=(done-begin)*1000,source_id=seq))
        except Exception as exc:
            self.error = 'Preview encoder failed: ' + str(exc)
            self.state = 'failed'
            self.stop_event.set()

    def presentation(self, mode='live', session=None, after=None):
        """Immediate latest-only pull: one bounded JPEG per client request.

        No client queues or per-client encoder/RTSP connection. A slow client
        keeps at most one response; it requests the newest frame next time.
        """
        with self.lock:
            if mode not in ['live','inference']:
                raise ValueError('Preview mode must be live or inference')
            if session and session != self.session_id:
                raise ValueError('Preview session changed; refresh status')
            if not self.active or self.connection != 'connected':
                return None
            if mode == 'inference':
                if not self.frames:
                    return None
                seq, jpeg, result = self.frames[-1]
                acquired = result['acquired_monotonic']
                width, height = result['image']['width'], result['image']['height']
                overlay = dict(detections=result['detections'],detection_frame_id=seq,overlay_age_ms=0,overlay_exact=True,overlay_expired=False,overlay_max_age_ms=600)
                crop = result.get('region_dimensions')
            else:
                if not self.preview_frames:
                    return None
                seq, jpeg, info = self.preview_frames[-1]
                acquired, width, height = info['acquired_monotonic'],info['width'],info['height']
                overlay = overlay_for(seq,acquired,[f[2] for f in self.frames],time.monotonic(),self.session_id,info['generation'])
                crop = None
            if after is not None and seq <= after:
                return None
            return jpeg, dict(session_id=self.session_id,connection_generation=self.connection_generation,
                frame_id=seq,mode=mode,width=width,height=height,region_dimensions=crop,
                preview_age_ms=(time.monotonic()-acquired)*1000,**overlay)

    def snapshot(self):
        with self.lock:
            elapsed = time.monotonic()-self.started if self.started else 0
            samples = list(self.samples)
            recent = [s for s in samples if time.monotonic()-s['at'] <= 10]
            rolling = dict(self._rolling_cache[1])
            for key in ['invoke_ms','preprocessing_ms','postprocessing_ms','total_ms',
                        'acquisition_to_processing_ms','acquisition_to_result_ms','preview_encode_ms','worker_roundtrip_ms']:
                if time.monotonic()-self._rolling_cache[0] < 1:
                    continue
                values = sorted(s[key] for s in samples)
                rolling[key] = dict(median=median(values), p95=values[min(len(values)-1, math.ceil(len(values)*.95)-1)]) if values else None
            if time.monotonic()-self._rolling_cache[0] >= 1:
                self._rolling_cache = (time.monotonic(), rolling)
            buffered_rgb = self.buffer.value
            recent_preview = [v for v in self.preview_samples if time.monotonic()-v['at'] <= 10]
            return dict(session_id=self.session_id, connection_generation=self.connection_generation,
                decoder_emission_target_fps=self.emission_fps, actual_decoded_fps=None,
                emitted_fps=self.decoded/elapsed if elapsed else 0,
                recent_emitted_fps=(recent_preview[-1]['source_id']-recent_preview[0]['source_id'])/(recent_preview[-1]['at']-recent_preview[0]['at']) if len(recent_preview)>1 else 0,
                preview_encoded_frames=self.preview_count,
                preview_encode_fps=(len(recent_preview)-1)/(recent_preview[-1]['at']-recent_preview[0]['at']) if len(recent_preview)>1 else 0,
                preview_encode_ms=median(v['ms'] for v in recent_preview) if recent_preview else None,
                buffers=dict(inference_slot=int(self.buffer.value is not None),preview_slot=int(self.preview_source.value is not None),inference_jpegs=sum(bool(f[1]) for f in self.frames),live_jpegs=len(self.preview_frames),timing_samples=len(self.samples),preview_samples=len(self.preview_samples),rgb_slot_bytes=len(buffered_rgb[4]) if buffered_rgb else 0,live_jpeg_bytes=sum(len(f[1]) for f in self.preview_frames)),
                active=self.active, state=self.state, connection=self.connection, jpeg_preview_enabled=self.jpeg_preview,
                error=self.error, settings=self.settings, source=self.metadata, model_input=[320,320],
                worker_identity=self.identity, first_inference=self.first_inference,
                first_frame_ms=self.first_frame_ms, first_detection_ms=self.first_detection_ms,
                decoded_frames=self.decoded, processed_frames=self.processed,
                decoded_fps=self.decoded/elapsed if elapsed else 0,
                actual_detection_fps=self.processed/elapsed if elapsed else 0,
                recent_detection_fps=(len(recent)-1)/(recent[-1]['at']-recent[0]['at']) if len(recent)>1 else 0,
                replaced_frames=self.buffer.replaced, connection_attempts=self.attempts,
                elapsed_s=elapsed, rolling=rolling,
                decoder_pid=self.process.pid if self.process else None,
                frame_age_s=time.monotonic()-self.frames[-1][2]['acquired_monotonic'] if self.frames else None,
                result=self.frames[-1][2] if self.frames else None)
