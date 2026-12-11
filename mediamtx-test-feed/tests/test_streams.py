import json
import os
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from app.publisher import Publisher
from app.streams import close_publishers, configured_publishers
from app.web import create_app


class DualFeedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ('first.mp4', 'second.mp4'):
            (self.root / name).touch()
        self.processes = []
        self.commands = []

        def spawn(command, **kwargs):
            self.assertFalse(kwargs['shell'])
            # Replacement must stop the previous process for THIS destination.
            for previous, args in zip(self.processes, self.commands):
                if args[-1] == command[-1]:
                    self.assertIsNotNone(previous.poll())
            process = Mock()
            process.poll.return_value = None
            process.terminate.side_effect = lambda: setattr(process.poll, 'return_value', 0)
            process.kill.side_effect = lambda: setattr(process.poll, 'return_value', -9)
            self.processes.append(process)
            self.commands.append(command)
            return process

        probe = json.dumps({'streams': [{'codec_name': 'h264', 'pix_fmt': 'yuv420p',
                                        'width': 1280, 'height': 720}]})
        self.publishers = {key: Publisher(self.root, f'rtsp://mediamtx:8554/{key}',
                                         spawn, Mock(return_value=Mock(stdout=probe)))
                           for key in ('birdtest', 'birdtest2')}
        self.addCleanup(close_publishers, self.publishers)
        self.app = create_app(publishers=self.publishers)
        self.client = self.app.test_client()

    def start(self, stream, filename='first.mp4', loop=False):
        response = self.client.post(f'/api/streams/{stream}/start',
                                    json={'filename': filename, 'loop': loop})
        self.assertEqual(response.status_code, 200)
        return response.json

    def states(self):
        return self.client.get('/api/streams').json['streams']

    def test_simultaneous_independent_lifecycle(self):
        self.start('birdtest', loop=True)
        self.start('birdtest2', 'second.mp4')
        second = self.processes[1]
        self.assertEqual(sum(p.poll() is None for p in self.processes), 2)
        self.assertEqual([c[-1] for c in self.commands],
                         ['rtsp://mediamtx:8554/birdtest', 'rtsp://mediamtx:8554/birdtest2'])
        self.assertIn('-stream_loop', self.commands[0])
        self.assertNotIn('-stream_loop', self.commands[1])
        self.assertTrue(self.states()['birdtest']['loop'])
        self.assertFalse(self.states()['birdtest2']['loop'])
        self.start('birdtest', 'second.mp4')
        self.processes[0].terminate.assert_called_once()
        self.client.post('/api/streams/birdtest/stop', json={})
        self.assertEqual(self.states()['birdtest']['state'], 'stopped')
        self.assertEqual(self.states()['birdtest2']['filename'], 'second.mp4')
        second.terminate.assert_not_called()
        self.assertIsNone(second.poll())

    def test_concurrent_starts_and_slow_probe_are_independent(self):
        entered, release = threading.Event(), threading.Event()
        publisher = self.publishers['birdtest']
        result = publisher._probe_run.return_value

        def slow_probe(*args, **kwargs):
            entered.set()
            if not release.wait(3):
                raise AssertionError('Probe was not released')
            return result

        publisher._probe_run.side_effect = slow_probe
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(publisher.start, 'first.mp4', True)
            try:
                self.assertTrue(entered.wait(2))
                second = pool.submit(self.publishers['birdtest2'].start, 'second.mp4')
                self.assertEqual(second.result(timeout=2)['state'], 'streaming')
            finally:
                release.set()
            self.assertEqual(first.result(timeout=2)['state'], 'streaming')

    def test_copy_and_transcode_modes_are_independent(self):
        self.publishers['birdtest2']._probe_run.return_value.stdout = json.dumps({
            'streams': [{'codec_name': 'hevc', 'width': 1280, 'height': 720}]})
        self.start('birdtest')
        self.start('birdtest2')
        states = self.states()
        self.assertEqual(states['birdtest']['mode'], 'Stream copy')
        self.assertEqual(states['birdtest2']['mode'], 'Transcoding')
        self.assertEqual(self.commands[0][self.commands[0].index('-c:v') + 1], 'copy')
        self.assertEqual(self.commands[1][self.commands[1].index('-c:v') + 1], 'libx264')

    def test_deletion_checks_both_publishers_and_aliases(self):
        self.start('birdtest', 'first.mp4')
        self.start('birdtest2', 'second.mp4')
        (self.root / 'alias.mp4').hardlink_to(self.root / 'second.mp4')
        for filename in ('first.mp4', 'second.mp4', 'alias.mp4'):
            self.assertEqual(self.client.delete('/api/videos/' + filename).status_code, 409)
        self.client.post('/api/streams/birdtest/stop', json={})
        self.assertEqual(self.client.delete('/api/videos/first.mp4').status_code, 200)
        self.assertEqual(self.client.delete('/api/videos/second.mp4').status_code, 409)
        self.client.post('/api/streams/birdtest2/stop', json={})
        self.assertEqual(self.client.delete('/api/videos/second.mp4').status_code, 200)

    def test_same_media_remains_protected_until_both_stop(self):
        for key in self.publishers:
            self.start(key)
        self.client.post('/api/streams/birdtest/stop', json={})
        self.assertEqual(self.client.delete('/api/videos/first.mp4').status_code, 409)
        self.client.post('/api/streams/birdtest2/stop', json={})
        self.assertEqual(self.client.delete('/api/videos/first.mp4').status_code, 200)

    def test_delete_waits_for_inflight_start(self):
        entered, release = threading.Event(), threading.Event()
        publisher = self.publishers['birdtest2']
        result = publisher._probe_run.return_value

        def probe(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(3))
            return result

        publisher._probe_run.side_effect = probe
        with ThreadPoolExecutor(max_workers=2) as pool:
            starting = pool.submit(publisher.start, 'second.mp4')
            try:
                self.assertTrue(entered.wait(2))
                deleting = pool.submit(self.publishers['birdtest'].delete,
                                       'second.mp4', self.publishers.values())
            finally:
                release.set()
            starting.result(timeout=2)
            with self.assertRaises(RuntimeError):
                deleting.result(timeout=2)
        self.assertTrue((self.root / 'second.mp4').exists())

    def test_exit_and_spawn_failure_do_not_affect_other_stream(self):
        self.start('birdtest')
        self.start('birdtest2', 'second.mp4', True)
        second_state = self.states()['birdtest2']
        self.processes[0].poll.return_value = 1
        self.assertIn('exited', self.states()['birdtest']['error'])
        self.assertEqual(self.states()['birdtest2'], second_state)
        self.publishers['birdtest']._popen = Mock(side_effect=OSError)
        response = self.client.post('/api/streams/birdtest/start', json={'filename': 'first.mp4'})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.states()['birdtest2'], second_state)
        self.processes[1].terminate.assert_not_called()

    def test_stop_failure_does_not_affect_other_stream(self):
        self.start('birdtest')
        self.start('birdtest2')
        first = self.processes[0]
        first.wait.side_effect = subprocess.TimeoutExpired('ffmpeg', 2)
        self.assertEqual(self.client.post('/api/streams/birdtest/stop', json={}).status_code, 503)
        self.assertEqual(self.client.post('/api/streams/birdtest2/stop', json={}).status_code, 200)
        first.wait.side_effect = None

    def test_close_reaps_both_and_blocks_restarts(self):
        for key in self.publishers:
            self.start(key)
        close_publishers(self.publishers)
        for process in self.processes:
            process.terminate.assert_called_once()
            process.wait.assert_called_once_with(timeout=5)
        for publisher in self.publishers.values():
            with self.assertRaises(RuntimeError):
                publisher.start('first.mp4')

    def test_close_attempts_second_after_first_failure(self):
        for key in self.publishers:
            self.start(key)
        with patch.object(self.publishers['birdtest'], 'close', side_effect=OSError('stop failed')):
            with self.assertLogs('app.streams', level='ERROR'), self.assertRaises(OSError):
                close_publishers(self.publishers)
        self.processes[1].terminate.assert_called_once()

    def test_entrypoint_finally_closes_both(self):
        from app.__main__ import main
        for key in self.publishers:
            self.start(key)
        server = Mock()
        server.run.side_effect = SystemExit(0)
        with patch('app.__main__.create_app', return_value=self.app), \
                patch('app.__main__.create_server', return_value=server), \
                patch('app.__main__.signal.signal'), self.assertRaises(SystemExit):
            main()
        server.close.assert_called_once()
        self.assertTrue(all(p.poll() is not None for p in self.processes))

    def test_configuration_and_unique_destinations(self):
        with patch.dict(os.environ, {}, clear=True):
            configured = configured_publishers()
        self.assertEqual([p.target for p in configured.values()], [
            'rtsp://mediamtx:8554/birdtest', 'rtsp://mediamtx:8554/birdtest2'])
        with patch.dict(os.environ, {'MEDIAMTX_URL': 'rtsp://mediamtx:8554/custom',
                                    'MEDIAMTX_URL_2': 'rtsp://mediamtx:8554/other'}):
            self.assertEqual(configured_publishers()['birdtest'].target, 'rtsp://mediamtx:8554/custom')
        for target in ('rtsp://mediamtx:8554/birdtest', 'rtsp://MEDIAMTX:8554/birdtest'):
            self.publishers['birdtest2'].target = target
            with self.assertRaises(ValueError):
                create_app(publishers=self.publishers)

    def test_invalid_paths_and_unknown_streams(self):
        for target in ('rtsp://mediamtx:8554/../bad', 'rtsp://mediamtx:8554/a?x=1',
                       'rtsp://mediamtx:8554/a#fragment', 'rtsp://mediamtx:8554/%62irdtest'):
            self.publishers['birdtest2'].target = target
            with self.assertRaises(ValueError):
                create_app(publishers=self.publishers)
        for action in ('start', 'stop'):
            self.assertEqual(self.client.post(f'/api/streams/unknown/{action}', json={}).status_code, 404)
        html = self.client.get('/').data
        self.assertIn(b'data-stream="birdtest"', html)
        self.assertIn(b'data-stream="birdtest2"', html)


if __name__ == '__main__':
    unittest.main()
