"""Isolated fixtures; no camera, actual service, downloads or inference."""
import base64
import http.client
import io
import json
import os
import socket
import subprocess
from types import SimpleNamespace
from pathlib import Path
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock

from go2rtc_eval.harness import (ARCHIVE_SHA, MAX_BODY, PLAYER_SHA, ControlServer,
                               Session, configuration, digest, prepare_binary,
                               sample_process, process_identity, Harness, network_endpoints, validate_client, LAN_ADDRESS, main)


class EndpointTests(unittest.TestCase):
    def test_direct_lan_endpoints_and_client_validation(self):
        value=network_endpoints(11984,11985,mode='lan')
        self.assertEqual(value['listen_address'],LAN_ADDRESS)
        self.assertEqual(value['browser_url'],'http://192.168.1.98:11984/')
        self.assertEqual(value['control_origin'],'http://192.168.1.98:11985')
        self.assertEqual(value['websocket_url'],'ws://192.168.1.98:11984/api/ws?src=qa_preview')
        self.assertIsNone(value['ssh_command'])
        self.assertEqual(validate_client('lan','192.168.1.58'),'192.168.1.58')
        self.assertIsNone(validate_client('ssh',None))

    def test_direct_lan_rejects_ambiguous_or_unrestricted_configuration(self):
        with self.assertRaises(ValueError):network_endpoints(11984,11985,21984,mode='lan')
        for value in (None,'0.0.0.0','127.0.0.1',LAN_ADDRESS,'192.168.1.255','192.168.1.0','example.invalid','10.1.1.2','::1'):
            with self.subTest(client=value),self.assertRaises(ValueError):validate_client('lan',value)
        with self.assertRaises(ValueError):validate_client('ssh','192.168.1.58')
        with patch('go2rtc_eval.harness.Harness') as create,patch('sys.stderr',new_callable=io.StringIO):
            with self.assertRaises(SystemExit):main(['--mode','lan'])
            create.assert_not_called()
    def test_defaults_and_custom_server_defaults(self):
        for api,control in ((11984,11985),(31984,31985)):
            value=network_endpoints(api,control)
            self.assertEqual(value['browser_url'],f'http://127.0.0.1:{api}/')
            self.assertEqual(value['control_origin'],f'http://127.0.0.1:{control}')
            self.assertIn(f'-L 127.0.0.1:{api}:127.0.0.1:{api}',value['ssh_command'])

    def test_reported_mixed_mapping(self):
        value=network_endpoints(11984,11985,21984,None)
        self.assertEqual(value['browser_origin'],'http://127.0.0.1:21984')
        self.assertEqual(value['control_origin'],'http://127.0.0.1:11985')
        self.assertEqual(value['websocket_url'],'ws://127.0.0.1:21984/api/ws?src=qa_preview')
        self.assertIn('-L 127.0.0.1:21984:127.0.0.1:11984',value['ssh_command'])
        self.assertIn('-L 127.0.0.1:11985:127.0.0.1:11985',value['ssh_command'])

    def test_all_ports_independent_and_cross_host_overlap_valid(self):
        value=network_endpoints(31984,31985,21984,21985)
        self.assertEqual(value['client_control_port'],21985)
        self.assertEqual(value['server_control_port'],31985)
        self.assertEqual(value['control_origin'],'http://127.0.0.1:21985')
        self.assertIn('-L 127.0.0.1:21985:127.0.0.1:31985',value['ssh_command'])
        self.assertEqual(network_endpoints(11984,11985,11985,11984)['client_api_port'],11985)

    def test_invalid_ports_and_same_host_collisions(self):
        for ports in ((11984,11984,None,None),(11984,11985,21984,21984),
                      (11984,11985,0,None),(11984,11985,None,65536)):
            with self.subTest(ports=ports), self.assertRaises(ValueError):
                network_endpoints(*ports)
        with patch('go2rtc_eval.harness.Harness') as create, patch('sys.stderr',new_callable=io.StringIO):
            with self.assertRaises(SystemExit):
                main(['--client-api-port','11985'])
            create.assert_not_called()


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.clock = 0
        self.s = Session(Path(self.temp.name), 600, clock=lambda: self.clock)

    def test_setup_does_not_shorten_measurement(self):
        self.clock = 299
        self.assertIsNone(self.s.expired())
        self.assertEqual(self.s.receive('/start', {})[1]['duration'], 600)
        self.clock = 899
        self.s.last_heartbeat = 899
        self.assertIsNone(self.s.expired())
        self.clock = 915
        self.assertEqual(self.s.expired(), 'browser_evidence_deadline')

    def test_setup_and_missing_browser_deadlines(self):
        self.clock = 301
        self.assertEqual(self.s.expired(), 'setup_deadline')
        self.s.receive('/start', {})
        self.clock = 332
        self.assertEqual(self.s.expired(), 'browser_heartbeat_expired')

    def test_second_viewer_and_late_responses_rejected(self):
        self.assertEqual(self.s.receive('/start', {})[0], 200)
        self.assertEqual(self.s.receive('/start', {})[1]['code'], 'viewer_in_use')
        self.assertEqual(self.s.receive('/evidence', {'samples': [], 'reason': 'completed_deadline'})[0], 200)
        self.assertEqual(self.s.receive('/heartbeat', {})[1]['code'], 'session_finished')
        self.assertEqual(self.s.reason, 'completed_deadline')

    def test_evidence_and_request_storage_bounds(self):
        self.s.receive('/start', {})
        self.assertEqual(self.s.receive('/evidence', {'samples': [0]*611})[0], 400)
        for n in range(120):
            self.s.receive('/heartbeat', {'latest': n})
        self.assertEqual(json.loads((self.s.run/'browser-latest.json').read_text()), {'latest': 119})
        self.assertEqual(len(list(self.s.run.iterdir())), 2)
        self.s.request_count = 180
        self.assertEqual(self.s.receive('/heartbeat', {})[0], 429)

    def test_malformed_and_unknown_messages(self):
        self.assertEqual(self.s.receive('/start', [])[0], 400)
        self.assertEqual(self.s.receive('/heartbeat', {})[1]['code'], 'not_started')
        self.s.receive('/start', {})
        self.assertEqual(self.s.receive('/unknown', {})[0], 404)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.s = Session(Path(self.temp.name), 600)
        self.server = ControlServer(('127.0.0.1', 0), self.s, 'http://127.0.0.1:11984')
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(4)
        self.temp.cleanup()

    def request(self, path='/start', data=b'{}', headers=None):
        h = {'Origin': self.server.origin, 'X-QA-Session': self.s.token, 'Content-Type': 'application/json'}
        h.update(headers or {})
        c = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            c.request('POST', path, data, h)
            r = c.getresponse()
            return r.status, json.loads(r.read())
        finally:
            c.close()

    def test_origin_and_nonce_enforced(self):
        self.assertEqual(self.request(headers={'Origin': 'http://evil.invalid'})[0], 403)
        self.assertEqual(self.request(headers={'X-QA-Session': 'incorrect'})[0], 403)
        self.assertEqual(self.request()[0], 200)

    def test_control_peer_acl_rejects_other_client_before_http(self):
        self.server.allowed_clients=frozenset({'127.0.0.1','192.168.1.58'})
        self.assertTrue(self.server.verify_request(None,('192.168.1.58',10000)))
        self.assertFalse(self.server.verify_request(None,('192.168.1.59',10000)))
        c=http.client.HTTPConnection(*self.server.server_address,timeout=3,source_address=('127.0.0.2',0))
        try:
            with self.assertRaises((ConnectionError,http.client.RemoteDisconnected)):
                c.request('OPTIONS','/start',headers={'Origin':self.server.origin})
                c.getresponse()
        finally:c.close()
        self.assertEqual(self.request()[0],200)

    def test_lan_origin_and_nonce_remain_required(self):
        self.server.origin=network_endpoints(11984,11985,mode='lan')['browser_origin']
        for origin in ('http://127.0.0.1:11984','http://192.168.1.98:11985','https://192.168.1.98:11984','null'):
            with self.subTest(origin=origin):self.assertEqual(self.request(headers={'Origin':origin})[0],403)
        self.assertEqual(self.request(headers={'X-QA-Session':'incorrect'})[0],403)
        self.assertEqual(self.request()[0],200)

    def test_remapped_origin_preflight_and_post_are_strict(self):
        self.server.origin=network_endpoints(11984,11985,21984,21985)['browser_origin']
        for origin,expected in ((self.server.origin,200),('http://127.0.0.1:11984',403),
                                ('http://localhost:21984',403),('null',403)):
            with self.subTest(origin=origin):
                c=http.client.HTTPConnection(*self.server.server_address,timeout=5)
                try:
                    c.request('OPTIONS','/start',headers={'Origin':origin,'Access-Control-Request-Method':'POST',
                              'Access-Control-Request-Headers':'content-type,x-qa-session'})
                    r=c.getresponse()
                    self.assertEqual(r.status,expected)
                    self.assertEqual(r.getheader('Access-Control-Allow-Origin'),self.server.origin)
                    self.assertNotEqual(r.getheader('Access-Control-Allow-Origin'),'*')
                    r.read()
                finally:
                    c.close()
        self.assertEqual(self.request(headers={'Origin':'http://127.0.0.1:11984'})[0],403)
        self.assertEqual(self.request(headers={'X-QA-Session':'incorrect'})[0],403)
        self.assertEqual(self.request()[0],200)

    def test_partial_malformed_and_oversize_bodies(self):
        self.assertEqual(self.request(data=b'{')[0], 400)
        self.assertEqual(self.request(data=b'{}', headers={'Content-Length': str(MAX_BODY+1)})[0], 413)
        self.assertEqual(self.request(data=b'{}', headers={'Content-Length': '-1'})[0], 413)
        self.assertEqual(self.request(data=b'{}', headers={'Transfer-Encoding': 'chunked'})[0], 413)

    def test_final_ack_and_clean_listener_shutdown(self):
        self.request()
        status, value = self.request('/evidence', json.dumps({'samples': [], 'reason': 'operator_stop'}).encode())
        self.assertEqual((status, value), (200, {'ok': True}))
        self.assertTrue(self.s.completed.is_set())

    def test_connection_slots_bound(self):
        connections = []
        try:
            for _ in range(4):
                c = socket.create_connection(self.server.server_address, timeout=2)
                c.sendall(b'POST /start HTTP/1.1\r\n')
                connections.append(c)
            end = time.monotonic()+2
            while self.server.slots._value and time.monotonic()<end:
                time.sleep(.01)
            self.assertEqual(self.server.slots._value, 0)
            with self.assertRaises((http.client.RemoteDisconnected, ConnectionError)):
                self.request()
        finally:
            for c in connections:
                c.close()

    def test_partial_input_returns_error_and_shutdown_waits_for_ack(self):
        c = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            c.putrequest('POST', '/start')
            for key, value in {'Origin': self.server.origin, 'X-QA-Session': self.s.token, 'Content-Length': '20'}.items():
                c.putheader(key, value)
            c.endheaders(b'{')
            c.sock.shutdown(socket.SHUT_WR)
            response = c.getresponse()
            self.assertEqual(response.status, 400)
            self.assertEqual(json.loads(response.read())['code'], 'malformed_request')
        finally:
            c.close()


class ArtifactTests(unittest.TestCase):
    def test_direct_lan_configuration_does_not_expand_routes_or_modules(self):
        cfg=configuration(Path('/private/public'),11984,LAN_ADDRESS)
        ssh=configuration(Path('/private/public'),11984)
        self.assertEqual(cfg['api']['listen'],'192.168.1.98:11984')
        cfg['api']['listen']=ssh['api']['listen']
        self.assertEqual(cfg,ssh)
    def test_pinned_player_and_security_configuration(self):
        from go2rtc_eval.harness import HERE
        self.assertEqual(digest(HERE/'upstream/video-rtc.js'), PLAYER_SHA)
        cfg = configuration(Path('/private/public'), 11984)
        self.assertEqual(cfg['app']['modules'], ['api', 'ws', 'rtsp', 'mp4'])
        self.assertEqual(cfg['api']['listen'], '127.0.0.1:11984')
        self.assertNotIn('username',cfg['api'])
        self.assertNotIn('password',cfg['api'])
        self.assertEqual(cfg['api']['allow_paths'], ['/', '/api/ws'])
        self.assertEqual(cfg['rtsp']['listen'], '')
        self.assertEqual(cfg['streams']['qa_preview'],'rtsp://bird-lab:8555/birdtest#media=video#backchannel=0')

    def test_mismatched_cached_archive_not_executed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/'go2rtc_linux_amd64.tar.gz').write_bytes(b'incorrect')
            with patch('go2rtc_eval.harness.command') as execute:
                with self.assertRaisesRegex(RuntimeError, 'SHA-256 mismatch'):
                    prepare_binary(root, root)
                execute.assert_not_called()

    def test_archive_traversal_rejected_before_extraction(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root/'go2rtc_linux_amd64.tar.gz'
            with tarfile.open(p, 'w:gz') as t:
                entry = tarfile.TarInfo('../../escape')
                entry.size = 1
                t.addfile(entry, io.BytesIO(b'x'))
            with patch('go2rtc_eval.harness.ARCHIVE_SHA', digest(p)):
                with self.assertRaisesRegex(RuntimeError, 'unsafe/unexpected'):
                    prepare_binary(root, root)
            self.assertFalse((root/'go2rtc_linux_amd64').exists())

    def test_sampler_identity_and_unavailable_memory(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p/'cgroup.procs').write_text(str(os.getpid()))
            (p/'pids.current').write_text('1')
            row = sample_process(os.getpid(), process_identity(os.getpid()), p)
            self.assertEqual(row['process_count'], 1)
            self.assertEqual(row['unexpected_subprocesses'], [])
            self.assertGreater(row['rss_kib'], 0)
            with self.assertRaisesRegex(RuntimeError, 'identity changed'):
                sample_process(os.getpid(), 'incorrect-identity', p)


class ShutdownTests(unittest.TestCase):
    def test_startup_failure_preserved_and_no_unowned_process_stopped(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'run'
            root.mkdir()
            args=SimpleNamespace(api_port=21984,control_port=21985,smoke_seconds=5)
            result=subprocess.CompletedProcess([],0,stdout='MainPID=0\nActiveState=inactive\n',stderr='')
            with patch('go2rtc_eval.harness.tempfile.mkdtemp',return_value=str(root)):
                h=Harness(args)
            with patch.object(h,'start',side_effect=RuntimeError('fixture startup failure')), \
                 patch('go2rtc_eval.harness.systemctl',return_value=result) as ctl, \
                 patch('go2rtc_eval.harness.command',return_value=subprocess.CompletedProcess([],0,stdout='',stderr='')), \
                 patch('builtins.print'):
                self.assertEqual(h.execute(),1)
            self.assertTrue(json.loads((root/'cleanup.json').read_text())['passed'])
            self.assertIn('fixture startup failure',json.loads((root/'result.json').read_text())['failure'])
            self.assertTrue(all(call.args[0]=='show' for call in ctl.call_args_list))

    def test_stalled_launcher_is_killed_reaped_after_owned_unit_stop(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            args=SimpleNamespace(api_port=21984,control_port=21985,smoke_seconds=5)
            with patch('go2rtc_eval.harness.tempfile.mkdtemp',return_value=str(root)):
                h=Harness(args)
            h.launcher=Mock()
            h.launcher.wait.side_effect=[subprocess.TimeoutExpired('owned launcher',8),0]
            h.log_thread=Mock()
            result=subprocess.CompletedProcess([],0,stdout='',stderr='')
            with patch('go2rtc_eval.harness.systemctl',return_value=result) as ctl, \
                 patch('go2rtc_eval.harness.command',return_value=result):
                self.assertTrue(h.cleanup())
            ctl.assert_any_call('stop',h.unit,check=False)
            h.launcher.kill.assert_called_once_with()
            self.assertEqual(h.launcher.wait.call_count,2)


if __name__ == '__main__':
    unittest.main()
