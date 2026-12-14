"""MSE-only tests. No camera, inference, accelerator or installed test packages."""
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from mse_poc.mp4 import (BoxReader, Config, Fragment, InvalidMP4, MAX_BOX,
                         StreamParser, fragment, initialization)
from mse_poc.server import (Handler, Remuxer, RequestError, Store, command,
                            source_url, MAX_MEDIA, Server)


def u(value):
    return struct.pack('>I', value)


def box(kind, payload):
    return u(len(payload)+8)+kind+payload


def fixture_init():
    avcc = bytes.fromhex('01640020ffe10002676401000268ee')
    entry = bytearray(78)
    entry[24:28] = struct.pack('>HH', 1280, 720)
    stsd = box(b'stsd', b'\0'*4+u(1)+box(b'avc1', bytes(entry)+box(b'avcC', avcc)))
    mdhd = b'\0'*12+u(1000)+b'\0'*8
    tkhd = b'\0'*12+u(1)+b'\0'*8
    mdia = box(b'mdia', box(b'mdhd', mdhd)+box(b'hdlr', b'\0'*8+b'vide')+
               box(b'minf', box(b'stbl', stsd)))
    trex = box(b'trex', b'\0'*4+u(1)+u(1)+u(0)+u(0)+u(0))
    return box(b'ftyp', b'isom'+u(512)+b'isomiso6')+box(b'moov',
        box(b'trak', box(b'tkhd', tkhd)+mdia)+box(b'mvex', trex))


def fixture_fragment(start=0, key=True, composition=-10):
    sample = u(2)+(b'\x65\x88' if key else b'\x41\x88')
    tfhd = box(b'tfhd', bytes.fromhex('00020000')+u(1))
    tfdt = box(b'tfdt', b'\x01\0\0\0'+start.to_bytes(8,'big'))
    def make(offset):
        run = box(b'trun', bytes.fromhex('01000f01')+u(1)+u(offset)+u(200)+
                  u(len(sample))+u(0 if key else 0x10000)+struct.pack('>i', composition))
        return box(b'moof', box(b'mfhd', b'\0'*4+u(1))+box(b'traf', tfhd+tfdt+run))
    moof = make(0)
    return make(len(moof)+8), box(b'mdat', sample)


def parser_with_item(start=0, key=True):
    parser = StreamParser()
    items = parser.feed(fixture_init()+b''.join(fixture_fragment(start,key)))
    return parser, items[0]


class MP4Tests(unittest.TestCase):
    def test_initialization_actual_codec(self):
        cfg = initialization(fixture_init())
        self.assertEqual((cfg.codec,cfg.width,cfg.height,cfg.timescale),('avc1.640020',1280,720,1000))

    def test_partial_input_every_byte_and_unchanged_signed_cts(self):
        data = fixture_init()+b''.join(fixture_fragment())
        parser=StreamParser();out=[]
        for byte in data: out.extend(parser.feed(bytes([byte])))
        parser.finish()
        self.assertEqual(len(out),1)
        self.assertEqual(out[0].data,b''.join(fixture_fragment()))
        self.assertEqual((out[0].start,out[0].end,out[0].pts_start,out[0].pts_end),(0,200,-10,190))
        self.assertTrue(out[0].random_access)

    def test_extended_box_size(self):
        reader=BoxReader()
        value=u(1)+b'free'+(19).to_bytes(8,'big')+b'abc'
        self.assertEqual(reader.feed(value),[value]);reader.finish()

    def test_box_limits_and_zero_size(self):
        for size in (0,2,7,MAX_BOX+1):
            with self.assertRaises(InvalidMP4):BoxReader().feed(u(size)+b'moof')
        with self.assertRaises(InvalidMP4):BoxReader().feed(b'x'*65537)

    def test_partial_eof(self):
        reader=BoxReader();reader.feed(u(20)+b'moof')
        with self.assertRaises(InvalidMP4):reader.finish()
        parser=StreamParser();parser.feed(fixture_init()+fixture_fragment()[0])
        with self.assertRaises(InvalidMP4):parser.finish()

    def test_bad_init(self):
        for data in (b'',fixture_init().replace(b'avcC',b'xxxx'),fixture_init().replace(b'avc1',b'hvc1')):
            with self.assertRaises(InvalidMP4):initialization(data)

    def test_parameter_sets_required(self):
        data=fixture_init().replace(bytes.fromhex('ffe10002'),bytes.fromhex('ffe00002'))
        with self.assertRaises(InvalidMP4):initialization(data)

    def test_unexpected_box_and_duplicate_init(self):
        for data in (box(b'mdat',b'bad'),fixture_init()+fixture_init()):
            with self.assertRaises(InvalidMP4):StreamParser().feed(data)

    def test_timestamp_discontinuities_backward_and_forward(self):
        for start in (0,199,201,100000):
            p,_=parser_with_item()
            with self.assertRaisesRegex(InvalidMP4,'discontinuity'):p.feed(b''.join(fixture_fragment(start,False)))
        p,_=parser_with_item();self.assertEqual(len(p.feed(b''.join(fixture_fragment(200,False)))),1)

    def test_sample_offset_and_size(self):
        cfg=initialization(fixture_init());moof,mdat=fixture_fragment()
        at=moof.index(b'trun')+12
        bad=moof[:at]+u(1)+moof[at+4:]
        with self.assertRaises(InvalidMP4):fragment(bad,mdat,cfg)
        with self.assertRaises(InvalidMP4):fragment(moof,box(b'mdat',b'x'),cfg)

    def test_sync_flag_without_idr_not_random_access(self):
        cfg=initialization(fixture_init());moof,mdat=fixture_fragment()
        mdat=mdat.replace(b'\x65\x88',b'\x41\x88')
        self.assertFalse(fragment(moof,mdat,cfg).random_access)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.now=0;self.store=Store(lambda:self.now);self.parser,self.item=parser_with_item()
        self.store.publish(self.parser,self.item)

    def publish(self, index, key_every=5, size=8):
        start=index*200
        self.store.publish(self.parser,Fragment(b'x'*size,start,start+200,start,start+200,index%key_every==0))

    def assert_code(self, code, fn):
        with self.assertRaises(RequestError) as result:fn()
        self.assertEqual(result.exception.code,code)

    def test_one_viewer_and_explicit_disconnect(self):
        token=self.store.claim()['token']
        self.assert_code('viewer_in_use',self.store.claim)
        self.store.release(token,0);self.assertTrue(self.store.claim()['token'])

    def test_idle_and_absolute_lease_limits(self):
        token=self.store.claim()['token'];self.now=16
        self.assert_code('lease_expired',lambda:self.store.authenticate(token,0))
        token=self.store.claim()['token']
        for _ in range(60):self.now+=10;self.store.authenticate(token,0)
        self.now+=1
        self.assert_code('lease_expired',lambda:self.store.authenticate(token,0))

    def test_modest_lag_across_repeated_one_second_idrs(self):
        # Old expectation (evict every IDR) encoded the defect. Four-fragment lag
        # is intentional scheduling tolerance, not an expired viewer.
        for i in range(1,1001):
            self.publish(i)
            if i>=4:self.assertEqual(self.store.next(i-3)[0],i-2)
            self.assertLessEqual(self.store.bytes,MAX_MEDIA)
            self.assertLessEqual(len(self.store.items),120)
        self.assertGreater(self.store.evicted_gops,0)
        self.assertTrue(self.store.items[0][1].random_access)

    def test_open_then_idr_rollover_keeps_initial_anchor(self):
        for i in range(1,5):self.publish(i)
        info=self.store.claim();self.publish(5)
        self.assertEqual(self.store.next(info['after'])[0],1)
        self.assertEqual(self.store.next(4)[0],5)
        self.assertEqual(self.store.next(5)[0],6)

    def test_anchor_is_recent_not_retention_start(self):
        for i in range(1,57):self.publish(i)
        info=self.store.claim()
        self.assertGreater(info['after'],self.store.items[0][0])
        n,f=self.store.next(info['after'])
        self.assertTrue(f.random_access)
        self.assertLess(info['live_edge']-f.pts_start/1000,1.5)

    def test_sustained_slow_viewer_and_expired_cursor(self):
        token=self.store.claim()['token'];old=self.store.reserve(token,0,'fragment',0)
        for i in range(1,2000):self.publish(i)
        self.assert_code('cursor_expired',lambda:self.store.next(0))
        self.assertLessEqual(len(self.store.items),120)
        self.assertLessEqual(self.store.items[-1][1].end-self.store.items[0][1].start,12000)
        self.assertEqual(self.store.info()['outstanding_responses'],1)
        self.assertEqual(old.data,self.item.data)  # Eviction cannot corrupt an in-flight response.
        self.store.finish(old);self.assertEqual(self.store.inflight_bytes,0)

    def test_response_overlap_is_bounded(self):
        for i in range(1,4):self.publish(i)
        token=self.store.claim()['token']
        first=self.store.reserve(token,0,'fragment',0)
        second=self.store.reserve(token,0,'fragment',1)
        self.assert_code('request_in_progress',lambda:self.store.reserve(token,0,'fragment',2))
        self.assert_code('request_in_progress',lambda:self.store.reserve(token,0,'fragment',1))
        self.store.finish(first);third=self.store.reserve(token,0,'fragment',2)
        self.store.finish(first)  # Duplicate finalisation cannot release another owner.
        self.assertEqual(len(self.store.responses),2)
        self.store.finish(second);self.store.finish(third)
        self.assertEqual(self.store.inflight_bytes,0)

    def test_response_byte_budget_across_generations(self):
        f=Fragment(b'x'*MAX_BOX,0,200,0,200,True)
        self.store=Store();self.store.publish(self.parser,f);token=self.store.claim()['token']
        old=self.store.reserve(token,0,'fragment',0)
        self.store.resync(token,0)
        self.assert_code('request_in_progress',lambda:self.store.reserve(token,1,'init'))
        self.store.finish(old)
        new=self.store.reserve(token,1,'init');self.store.finish(new)

    def test_atomic_resync_idempotency_and_stale_cleanup(self):
        token=self.store.claim()['token'];old=self.store.reserve(token,0,'fragment',0)
        result=self.store.resync(token,0)
        self.assertEqual(result['recovery_generation'],1)
        self.assertNotIn('token',result)
        self.assertEqual(self.store.resync(token,0)['recovery_generation'],1)
        self.assert_code('stale_generation',lambda:self.store.reserve(token,0,'init'))
        self.assert_code('stale_generation',lambda:self.store.release(token,0))
        new=self.store.reserve(token,1,'init')
        self.store.finish(old)
        self.assertEqual(self.store.viewer['generation'],1)
        self.assertIn(new.identity,self.store.responses)
        self.store.finish(new)
        self.store.release(token,1)
        newer=self.store.claim()['token'];self.store.release(token,1)
        self.assertEqual(self.store.viewer['token'],newer)

    def test_rolling_byte_bound_evicts_whole_gops(self):
        self.store=Store()
        for i in range(20):
            self.publish(i,key_every=2,size=1024*1024)
            self.assertLessEqual(self.store.bytes,MAX_MEDIA)
            self.assertTrue(self.store.items[0][1].random_access)
        self.assertGreater(self.store.evicted_gops,0)

    def test_individual_gop_cannot_exceed_bytes_duration_or_count(self):
        for variant in ('bytes','duration','count'):
            self.setUp()
            with self.assertRaises(ValueError):
                if variant=='bytes':
                    for _ in range(3):self.store.publish(self.parser,Fragment(b'x'*MAX_BOX,200,400,200,400,False))
                elif variant=='duration':self.store.publish(self.parser,Fragment(b'x',13000,13200,13000,13200,False))
                else:
                    for _ in range(121):self.store.publish(self.parser,Fragment(b'x',0,200,0,200,False))
            self.assertEqual(self.store.bytes,0)
            self.assertFalse(self.store.ready());self.assertIn('GOP',self.store.error)

    def test_ignore_pictures_before_first_idr(self):
        store=Store();p,f=parser_with_item(key=False);store.publish(p,f)
        self.assertFalse(store.ready());self.assertEqual(store.bytes,0)

    def test_future_sequence_and_no_new_frame_are_distinct(self):
        self.assertIsNone(self.store.next(1))
        self.assert_code('cursor_ahead',lambda:self.store.next(100))
        self.store.fail('Stopped');self.assert_code('media_unavailable',lambda:self.store.next(0))


class FakeConnection:
    def __init__(self,request):self.input=io.BytesIO(request);self.output=io.BytesIO()
    def makefile(self,*args):return self.input
    def sendall(self,data):self.output.write(data)
    def settimeout(self,*args):pass


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.store=Store();p,f=parser_with_item();self.store.publish(p,f)
        self.server=type('FakeServer',(),dict(store=self.store,server_name='localhost',server_port=8091))()

    def request(self,path,method='GET',token='',extra='',generation=0):
        request=f'{method} {path} HTTP/1.0\r\nHost: localhost:8091\r\nX-MSE-Viewer: {token}\r\nX-MSE-Generation: {generation}\r\n{extra}\r\n'.encode()
        sock=FakeConnection(request);Handler(sock,('127.0.0.1',1),self.server)
        raw=sock.output.getvalue();header,body=raw.split(b'\r\n\r\n',1)
        return int(header.split(b' ')[1]),header,body

    def test_open_init_fragment_close(self):
        status,_,body=self.request('/api/open','POST');self.assertEqual(status,200)
        token=json.loads(body)['token']
        status,headers,body=self.request('/api/init',token=token)
        self.assertEqual(status,200);self.assertIn(b'video/mp4',headers);self.assertEqual(body,fixture_init())
        status,headers,body=self.request('/api/fragment?after=0',token=token)
        self.assertEqual(status,200);self.assertIn(b'X-MSE-Random-Access: 1',headers)
        self.assertEqual(self.request('/api/fragment?after=1',token=token)[0],204)
        self.assertEqual(self.request('/api/close','POST',token)[0],204)
        self.assertFalse(self.store.viewer)

    def test_bad_requests_and_cross_origin(self):
        token=self.store.claim()['token']
        for path in ('/api/fragment?after=-1','/api/fragment?after=x','/api/fragment?after=0&after=1',
                     '/api/fragment?after=0&foo=1','/api/init?x=1','/api/fragment?bad'):
            self.assertEqual(self.request(path,token=token)[0],400)
        self.assertEqual(self.request('/api/open','POST',extra='Origin: http://evil.example\r\n')[0],403)
        self.assertEqual(self.request('/api/open','POST',extra='Content-Length: 10\r\n')[0],400)

    def test_no_source_or_credentials_in_status(self):
        _,_,body=self.request('/api/status');self.assertNotIn(b'rtsp',body)
        self.assertEqual(self.request('/api/init')[0],410)

    def test_disconnect_releases_response_but_preserves_lease_for_resync(self):
        token=self.store.claim()['token']
        with patch.object(Handler,'reply',side_effect=BrokenPipeError):
            self.request_disconnect(token)
        self.assertTrue(self.store.viewer);self.assertFalse(self.store.responses)

    def request_disconnect(self,token):
        sock=FakeConnection(f'GET /api/fragment?after=0 HTTP/1.0\r\nX-MSE-Viewer: {token}\r\nX-MSE-Generation: 0\r\n\r\n'.encode())
        Handler(sock,('127.0.0.1',1),self.server)

    def test_completed_response_can_overlap_handler_finalisation(self):
        p,f=parser_with_item(200,False);self.store.publish(p,f)
        token=self.store.claim()['token'];written=threading.Event();finish=threading.Event();result=[]
        original=Handler.reply
        def reply(handler,status,body=b'',content_type='application/json',extra=None):
            original(handler,status,body,content_type,extra)
            if handler.path=='/api/fragment?after=0' and status==200:
                written.set()
                if not finish.wait(2):raise RuntimeError('Fixture deadline')
        with patch.object(Handler,'reply',reply):
            thread=threading.Thread(target=lambda:result.append(self.request('/api/fragment?after=0',token=token)))
            thread.start()
            try:
                self.assertTrue(written.wait(1))
                self.assertEqual(self.request('/api/fragment?after=1',token=token)[0],200)
                self.assertEqual(len(self.store.responses),1)
                status,_,data=self.request('/api/resync','POST',token)
                self.assertEqual(status,200);self.assertEqual(json.loads(data)['recovery_generation'],1)
            finally:finish.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual(result[0][0],200)
        self.assertEqual(self.store.viewer['generation'],1);self.assertEqual(self.store.inflight_bytes,0)

    def test_structured_error_context_and_generation_headers(self):
        token=self.store.claim()['token']
        status,_,body=self.request('/api/fragment?after=500',token=token)
        error=json.loads(body)['error']
        self.assertEqual(status,409);self.assertEqual(error['code'],'cursor_ahead')
        self.assertEqual(error['endpoint'],'/api/fragment');self.assertEqual(error['requested_cursor'],500)
        self.assertEqual(error['retained_first'],1);self.assertIn('elapsed_ms',error)
        self.assertNotIn(token,body.decode());self.assertNotIn('rtsp',body.decode())
        self.assertEqual(self.request('/api/resync','POST',token)[0],200)
        status,_,body=self.request('/api/close','POST',token,generation=0)
        self.assertEqual(json.loads(body)['error']['code'],'stale_generation')
        self.assertTrue(self.store.viewer)
        self.assertEqual(self.request('/api/init',token=token,generation=1)[0],200)


class ServerBoundTests(unittest.TestCase):
    def test_connection_deadline_and_explicit_shutdown_close_sockets(self):
        from http.server import ThreadingHTTPServer
        from unittest.mock import Mock
        server=Server.__new__(Server)
        server.connections={};server.connections_lock=threading.Lock()
        connection=Mock();server.socket=Mock()
        with patch.object(ThreadingHTTPServer,'get_request',return_value=(connection,('127.0.0.1',1))):
            with patch('mse_poc.server.threading.Timer') as timer:
                server.get_request()
                self.assertEqual(timer.call_args.args[0],5)
                expire=timer.call_args.args[1];expire()
                connection.shutdown.assert_called();connection.close.assert_called()
                server.server_close()
        self.assertFalse(server.connections)

    def test_connection_admission_never_creates_a_ninth_handler(self):
        from http.server import ThreadingHTTPServer
        from unittest.mock import Mock
        server=Server.__new__(Server);server.slots=threading.BoundedSemaphore(8)
        with patch.object(ThreadingHTTPServer,'process_request') as spawn:
            with patch.object(server,'shutdown_request') as close:
                for _ in range(9):server.process_request(Mock(),('127.0.0.1',1))
                self.assertEqual(spawn.call_count,8);self.assertEqual(close.call_count,1)


class ProcessTests(unittest.TestCase):
    def test_source_and_command_copy_only(self):
        cmd=command('rtsp://user:secret@host/path')
        self.assertEqual(cmd[cmd.index('-c:v')+1],'copy')
        self.assertNotIn('libx264',cmd)
        for value in ('http://host/a','rtsp://host/a\n','rtsp://host:bad/a'):
            with self.assertRaises(ValueError):source_url(value)

    def test_spawn_failure_is_sanitized(self):
        store=Store()
        def fail(*args,**kwargs):raise OSError('rtsp://user:secret@host/a')
        remux=Remuxer('rtsp://host/a',store,fail)
        with self.assertRaisesRegex(RuntimeError,'FFmpeg could not start'):remux.start()
        self.assertNotIn('secret',store.error)

    def child(self,source,store,code):
        def spawn(*args,**kwargs):
            return subprocess.Popen([sys.executable,'-B','-c',code],**kwargs)
        return Remuxer(source,store,spawn)

    def test_early_exit_reaped(self):
        remux=self.child('rtsp://host/a',Store(),'pass')
        try:
            with self.assertRaises(RuntimeError):remux.start()
            self.assertIsNotNone(remux.process.poll());self.assertFalse(remux.thread.is_alive())
        finally:remux.stop()

    def test_startup_deadline_reaps_child(self):
        remux=self.child('rtsp://host/a',Store(),'import time; time.sleep(20)')
        try:
            with patch('mse_poc.server.STARTUP_TIMEOUT',.05):
                with self.assertRaises(RuntimeError):remux.start()
            self.assertIsNotNone(remux.process.poll());self.assertFalse(remux.thread.is_alive())
        finally:remux.stop()

    def test_explicit_stop_and_kill_escalation(self):
        remux=Remuxer('rtsp://host/a',Store())
        p=subprocess.Popen([sys.executable,'-B','-c',
            'import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); print("ready",flush=True); time.sleep(20)'],
            stdout=subprocess.PIPE,start_new_session=True)
        remux.process=p
        try:
            self.assertEqual(p.stdout.readline(),b'ready\n');remux.stop();remux.stop()
            self.assertIsNotNone(p.poll());self.assertTrue(p.stdout.closed)
        finally:
            if p.poll() is None:p.kill();p.wait()


@unittest.skipUnless(os.environ.get('MSE_FILE_SMOKE') == '1','Opt-in read-only original-file remux')
class OriginalMediaTests(unittest.TestCase):
    def test_original_stream_copy_in_memory(self):
        cmd=command('/home/ian/frigate-test-videos/birdtest.mp4')
        i=cmd.index('-rtsp_transport');del cmd[i:i+4]
        i=cmd.index('-map');cmd[i:i]=['-t','14']
        result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20,check=True)
        parser=StreamParser();items=[]
        for at in range(0,len(result.stdout),8191):items.extend(parser.feed(result.stdout[at:at+8191]))
        parser.finish()
        self.assertEqual(parser.config.codec,'avc1.640020')
        self.assertGreater(len(items),20)
        self.assertGreaterEqual(sum(f.random_access for f in items),2)
        self.assertTrue(any(f.pts_start!=f.start for f in items))
        store=Store()
        for item in items:store.publish(parser,item)
        self.assertLessEqual(store.bytes,MAX_MEDIA)


if __name__ == '__main__':unittest.main()
