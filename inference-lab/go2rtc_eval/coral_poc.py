"""Small go2rtc + existing Coral live-session proof of concept. Shared species events for Coral/CUDA."""
import argparse
from collections import deque
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import time
import threading

from PIL import Image, ImageDraw

from lab.controller import Laboratory
from lab.live import LiveSession
from .harness import (Harness, ControlServer, ControlHandler, LAN_ADDRESS,
                      configuration, free_port, network_endpoints, process_identity,
                      sample_process, validate_client, write_json)

HOME = '''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Raven bird detections</title><style>
body{font:17px system-ui;margin:2em;background:#f3f5f7;color:#17212b;max-width:1200px}
#summary{background:white;padding:1em;border-radius:8px;line-height:1.8}
#cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:1em;margin-top:1em}
article{background:white;border-radius:8px;overflow:hidden}article img{width:100%;display:block}
article p{margin:.7em}#state{font-weight:bold}#error{color:#a21d24}</style>
<h1>Raven bird detections</h1><div id="summary">
Detector: <span id="state">Starting</span> · Backend: <span id="backend">—</span> ·
Inference: <span id="fps">—</span> FPS<br>Bird-positive inference results: <strong id="count">0</strong>
<div id="error" role="alert"></div></div>
<p><a id="video" target="_blank" rel="noopener">Open optional live video</a> ·
<a href="/snapshot.jpg" target="_blank" rel="noopener">Latest diagnostic snapshot</a></p>
<p>Detection continues without this page. Boxes below belong to the pictured inference frames,
not the live video. Up to 12 recent classified events; default 30-second camera cooldown.<br>
Additional arrivals during cooldown may be missed. Unconfirmed species are labelled explicitly.
Times show inference completion on Bird-Lab, not camera capture time.</p>
<p id="empty">Waiting for a bird detection…</p><section id="cards"></section><script>
const cards=document.querySelector('#cards');
async function update(){try{const response=await fetch('/api/status',{cache:'no-store'});
if(!response.ok)throw Error('Status unavailable');const s=await response.json();
document.querySelector('#state').textContent=s.state==='failed'?'Error':s.state==='running'?'Running':s.state==='stopped'?'Stopped':'Starting';
document.querySelector('#backend').textContent=s.settings.backend;
document.querySelector('#fps').textContent=Number.isFinite(s.recent_detection_fps)?s.recent_detection_fps.toFixed(1):'—';
document.querySelector('#count').textContent=s.observed_bird_results;
document.querySelector('#error').textContent=s.error||'';document.querySelector('#video').href=s.live_url;
const ids=new Set(s.recent_detections.map(c=>c.id));
for(const node of [...cards.children])if(!ids.has(node.dataset.id))node.remove();
for(const c of [...s.recent_detections].reverse()){
 if([...cards.children].some(n=>n.dataset.id===c.id))continue;
 const a=document.createElement('article');a.dataset.id=c.id;
 const image=document.createElement('img');image.src=c.image_url;image.alt='Bird detection, inference frame '+c.frame_id;
 const cl=c.classification;
 const species=document.createElement('p');species.textContent=(cl.accepted?'':'Unconfirmed: ')+cl.species+(cl.reason?' ('+cl.reason.replaceAll('_',' ')+')':'');
 const detail=document.createElement('p');detail.textContent='Bird detection '+(100*c.detections[0].confidence).toFixed(1)+'% · Species '+(cl.confidence===null?'unavailable':(100*cl.confidence).toFixed(1)+'%')+' · Backend '+c.backend+' · Frame '+c.frame_id;
 const stamp=document.createElement('p');stamp.textContent=new Date(c.timestamp).toLocaleString();
 a.append(image,species,detail,stamp);cards.prepend(a);
}
document.querySelector('#empty').hidden=cards.children.length>0;
}catch(e){document.querySelector('#state').textContent='Stopped / unavailable';
document.querySelector('#fps').textContent='—';document.querySelector('#error').textContent='Cannot contact detector. Check the foreground terminal.';
}finally{setTimeout(update,1000);}}
update();</script>'''

CARD_LIMIT = 12
CARD_BYTES = 8 * 1024 * 1024


class BirdCards:
    """Exact completed inference frames; no browser requests in the detection path."""
    def __init__(self, interval=1):
        self.interval = interval
        self.lock = threading.Lock()
        self.cards = deque()
        self.bytes = 0
        self.count = 0
        self.last_card = float('-inf')

    def record(self, result, width, height, rgb, count_result=True):
        birds = [dict(d) for d in result['detections'] if d['label'] == 'bird']
        if not birds:
            return
        now = time.monotonic()
        timestamp = result.get('timestamp') or datetime.now(timezone.utc).isoformat()
        with self.lock:
            if count_result:
                self.count += 1
        if now - self.last_card < self.interval:
            return
        self.last_card = now
        with Image.frombytes('RGB', (width, height), rgb) as image:
            draw = ImageDraw.Draw(image)
            for d in birds:
                b = d['box_pixels']
                x, y = max(0, min(width-1, b['x'])), max(0, min(height-1, b['y']))
                right = max(x, min(width-1, b['x']+b['width']))
                bottom = max(y, min(height-1, b['y']+b['height']))
                draw.rectangle((x, y, right, bottom), outline='#00ff40', width=3)
                draw.text((x+4, y+4), f"bird {d['confidence']:.1%}", fill='#00ff40', stroke_width=1, stroke_fill='black')
            output = io.BytesIO()
            image.save(output, format='JPEG', quality=85)
        jpeg = output.getvalue()
        if len(jpeg) > CARD_BYTES:
            return
        identity = f"{result['connection_generation']}-{result['frame_id']}"
        card = {'id':identity, 'frame_id':result['frame_id'], 'connection_generation':result['connection_generation'],
                'invocation_number':result['invocation_number'], 'backend':result['backend'],
                'timestamp':timestamp, 'width':width, 'height':height, 'detections':birds,
                'source_rgb_sha256':hashlib.sha256(rgb).hexdigest(),
                'jpeg_sha256':hashlib.sha256(jpeg).hexdigest(),
                'image_url':f'/detections/{identity}.jpg'}
        if 'classification' in result:
            card['classification'] = result['classification']
            card['camera_id'] = result['camera_id']
        with self.lock:
            while self.cards and (len(self.cards) >= CARD_LIMIT or self.bytes+len(jpeg) > CARD_BYTES):
                self.bytes -= len(self.cards.popleft()[1])
            self.cards.append((card, jpeg))
            self.bytes += len(jpeg)

    def snapshot(self):
        with self.lock:
            return self.count, [c for c, _ in reversed(self.cards)]

    def image(self, path):
        with self.lock:
            return next(((c, data) for c, data in self.cards if c['image_url'] == path), None)

LIVE = '''<!doctype html><meta charset="utf-8"><title>Optional Raven live video</title>
<h1>Optional live video</h1><p>Closing this page or video does not stop Coral detection.
Unauthenticated temporary trusted-LAN QA only.</p>
<button id="play">Play</button><button id="stop">Close video</button><div id="view"></div>
<script type="module">import {VideoRTC} from './video-rtc.js';
customElements.define('raven-live',VideoRTC);let p;
function stop(){if(!p)return;p.ondisconnect();clearTimeout(p.reconnectTID);p.remove();p=null;}
document.querySelector('#play').onclick=()=>{stop();p=document.createElement('raven-live');
p.mode='mse';p.media='video';p.src=new URL('/api/ws?src=qa_preview',location.href);
document.querySelector('#view').appendChild(p);};document.querySelector('#stop').onclick=stop;
window.addEventListener('pagehide',stop);</script>'''


def device_state():
    node=Path('/dev/apex_0')
    flag=Path('/sys/class/apex/apex_0/is_device_owned')
    return {'exists':node.exists(),'readable_writable':os.access(node,os.R_OK|os.W_OK),
            'owned':flag.read_text().strip()=='1' if flag.exists() else None}


class CoralHandler(ControlHandler):
    def do_POST(self):
        self.reply(405,{'error':'Read-only POC UI; stop with foreground Ctrl+C'})

    def do_GET(self):
        experiment=self.server.experiment
        if self.path=='/':
            data=HOME.encode();kind='text/html; charset=utf-8'
        elif self.path=='/api/status':
            self.reply(200,experiment.status());return
        elif self.path.startswith('/detections/'):
            item=experiment.cards.image(self.path)
            if item is None:self.reply(404,{'error':'Detection snapshot expired or unknown'});return
            card,data=item;frame_id=card['frame_id'];kind='image/jpeg'
        elif self.path=='/snapshot.jpg':
            snapshot=experiment.live.diagnostic_snapshot()
            if snapshot is None:self.reply(503,{'error':'No processed frame available yet'});return
            frame_id,data=snapshot;kind='image/jpeg'
        else:self.reply(404,{'error':'Unknown POC route'});return
        self.send_response(200);self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
        if self.path=='/snapshot.jpg' or self.path.startswith('/detections/'):
            self.send_header('X-Detection-Frame',str(frame_id))
        self.end_headers();self.wfile.write(data)


class CoralExperiment(Harness):
    backend = 'coral'
    model_id = 'mobiledet-coco'

    def __init__(self,args):
        super().__init__(args)
        from .classified_events import ClassifiedEvents
        self.cards=ClassifiedEvents(cooldown=args.event_cooldown, threshold=args.species_threshold)
        self.lab=Laboratory();self.live=self.make_live();self.lab.live=self.live
        self.last_result_id=None
        self.last_camera_connections=None;self.detect_started=None

    def media_configuration(self,public):
        return configuration(public,self.args.api_port,self.bind_address,self.args.restream_port)

    def make_live(self):
        return LiveSession(self.lab,jpeg_preview=False,on_result=self.cards.record)

    def device_status(self):
        return device_state()

    def extra_sample(self, row):
        pass

    def make_control(self,session,endpoints,allowed):
        (self.run/'public/live.html').write_text(LIVE)
        server=ControlServer((self.bind_address,self.args.control_port),session,endpoints['control_origin'],allowed)
        server.RequestHandlerClass=CoralHandler;server.experiment=self
        return server

    def start(self):
        state=self.device_status()
        if not state['exists'] or not state['readable_writable'] or state['owned']:
            raise RuntimeError(f'{self.backend} unavailable/busy; no CPU fallback and no other owner will be stopped')
        free_port(self.args.restream_port)
        write_json(self.run/f'{self.backend}-device-before.json',state)
        self.cards.start()
        write_json(self.run/'species-identity.json',self.cards.identity)
        super().start()
        (self.run/f'{self.backend}-source.py').write_bytes(Path(__file__).read_bytes())

    def announce(self,endpoints,allowed_client):
        print('Private evidence: '+str(self.run),flush=True)
        print(f'{self.backend.upper()} detections: http://{self.bind_address}:{self.args.control_port}/ (no login, no browser Start required)',flush=True)
        print(f'Optional video: http://{self.bind_address}:{self.args.api_port}/live.html',flush=True)
        print('Temporary trusted-LAN QA only. Detection starts automatically. Foreground Ctrl+C stops and releases owned work.',flush=True)

    def status(self):
        s=self.live.snapshot();result=s.get('result')
        bird_results,recent=self.cards.snapshot()
        worker=self.lab.workers[self.backend].process
        latest={k:result[k] for k in ('frame_id','backend','detection_count','detections','timing','invocation_number','hardware') if k in result} if result else None
        return {k:s[k] for k in ('state','connection','error','decoded_frames','processed_frames','recent_detection_fps',
                'connection_generation','connection_attempts','jpeg_preview_enabled','preview_encoded_frames','decoder_pid')} | {
                'worker_pid':worker.pid if worker else None,'worker_identity':s['worker_identity'],
                'settings':{'backend':self.backend,'fps':5,'threshold':.5,'model':self.model_id},
                'classification':self.cards.diagnostics(),
                'latest':latest,'recent_detections':recent,'observed_bird_results':bird_results,
                'upstream_camera_connections':self.last_camera_connections,
                'live_url':f'http://{self.bind_address}:{self.args.api_port}/live.html',
                'restream':f'rtsp://127.0.0.1:{self.args.restream_port}/qa_preview'}

    def watch(self):
        self.live.start({'source':f'rtsp://127.0.0.1:{self.args.restream_port}/qa_preview','backend':self.backend,'model':self.model_id,'fps':5,'threshold':.5})
        self.detect_started=time.monotonic();due=self.detect_started;hardware_recorded=False
        with (self.run/f'{self.backend}-samples.jsonl').open('x') as output:
            while not self.stopping.wait(.1) and time.monotonic()-self.detect_started<self.args.duration:
                if self.launcher.poll() is not None:raise RuntimeError('go2rtc exited')
                s=self.live.snapshot();r=s.get('result')
                if s['state']=='failed':raise RuntimeError(s['error'])
                if self.cards.error:raise RuntimeError('Species classification failed: '+self.cards.error)
                if r and r['frame_id']!=self.last_result_id:
                    self.last_result_id=r['frame_id']
                    if not hardware_recorded:
                        with self.lab.lock:diag=self.lab.workers[self.backend].request('diagnostics')
                        write_json(self.run/f'{self.backend}-hardware.json',diag);hardware_recorded=True
                now=time.monotonic()
                if now<due:continue
                row=sample_process(self.pid,self.ticks,self.cgroup)
                self.extra_sample(row)
                self.last_camera_connections=row['camera_connections'];self.history.append(row)
                if row['camera_connections']>1 or row['unexpected_subprocesses']:
                    raise RuntimeError('Unexpected upstream connection/subprocess')
                snapshot=self.status();snapshot['elapsed_s']=now-self.detect_started
                output.write(json.dumps({'status':snapshot,'go2rtc':row})+'\n');output.flush()
                write_json(self.run/f'{self.backend}-latest.json',snapshot)
                if len(self.history)>=220:raise RuntimeError('Finite evidence row limit')
                due=now+5
        self.session.reason='operator_stop' if self.stopping.is_set() else 'completed_deadline'

    def cleanup(self):
        status=self.status()
        worker=self.lab.workers[self.backend].process
        identities={str(pid):process_identity(pid) for pid in (status.get('decoder_pid'),worker.pid if worker else None,status['classification']['worker_pid']) if pid and Path(f'/proc/{pid}/stat').exists()}
        try:
            try:self.lab.close()
            finally:self.cards.close()
        finally:
            clean=super().cleanup()
        status=self.status()
        remaining=[]
        for pid,ticks in identities.items():
            try:
                if process_identity(int(pid))==ticks:remaining.append(int(pid))
            except OSError:pass
        after=self.device_status()
        write_json(self.run/f'{self.backend}-final.json',status)
        passed=clean and not remaining and after['owned'] is False
        write_json(self.run/f'{self.backend}-cleanup.json',{'passed':passed,'remaining_owned_decoder_or_worker':remaining,'species_worker_released':self.cards.client.process is None,
                   'device_after':after,'go2rtc_cleanup_passed':clean})
        return passed


def add_species_arguments(parser):
    parser.add_argument('--event-cooldown',type=float,default=30.,help='per-camera bird-event cooldown seconds (default 30)')
    parser.add_argument('--species-threshold',type=float,default=.7,help='species confidence must exceed this value')


def validate_species_arguments(parser,args):
    import math
    if not math.isfinite(args.event_cooldown) or args.event_cooldown < 0:
        parser.error('Event cooldown must be finite and nonnegative')
    if not math.isfinite(args.species_threshold) or not 0 <= args.species_threshold <= 1:
        parser.error('Species threshold must be between 0 and 1')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    add_species_arguments(p)
    p.add_argument('--seconds',type=int,default=600,help='finite detection lifetime, 20–900 seconds')
    p.add_argument('--allowed-client',default='192.168.1.58')
    p.add_argument('--restream-port',type=int,default=18554)
    a=p.parse_args(argv)
    validate_species_arguments(p,a)
    if not 20<=a.seconds<=900 or not 1024<=a.restream_port<=65535 or a.restream_port in (11984,11985,8555):
        p.error('Use 20–900 seconds and a distinct unprivileged loopback restream port')
    try:validate_client('lan',a.allowed_client)
    except ValueError as e:p.error(str(e))
    a.mode='lan';a.api_port=11984;a.control_port=11985;a.client_api_port=None;a.client_control_port=None
    a.duration=a.seconds;a.setup_seconds=30;a.smoke_seconds=None
    os.umask(0o077)
    return CoralExperiment(a).execute()
