"""Focused monitor harness regressions: controlled clocks, no hardware/browser."""
from contextlib import ExitStack
from datetime import datetime, timezone, timedelta
import io
import json
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import monitor_endurance as monitor


class Clock:
    now = 0.0
    interrupt = None
    handlers = None

    def monotonic(self):
        return self.now

    def event(self):
        clock = self
        class Event:
            stopped = False
            def is_set(self): return self.stopped
            def set(self): self.stopped = True
            def wait(self, seconds):
                clock.now += seconds
                if clock.interrupt is not None and clock.now >= clock.interrupt:
                    clock.handlers[signal.SIGTERM](signal.SIGTERM, None)
                    clock.interrupt = None
                return self.stopped
        return Event()


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 12, 1, 2, 3, 123456, tzinfo=timezone.utc)


class Child:
    pid = 987654
    def __init__(self, clock, finish=None, code=0):
        self.clock, self.finish_at, self.code = clock, finish, code
        self.returncode = None
        self.waits = []
    def poll(self):
        if self.finish_at is not None and self.clock.now >= self.finish_at:
            self.returncode = self.code
        return self.returncode
    def wait(self, timeout):
        self.waits.append(timeout)
        self.returncode = 0
        return self.returncode


class MonitorTests(unittest.TestCase):
    def run_monitor(self, *, finish=None, code=0, launch_error=None,
                    duration=3, interval=1, browser=1, interrupt=None,
                    existing=None, default_path=False, live_error=None):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            private = root / '.runtime-lab'
            state = private / 'inference-lab'
            state.mkdir(parents=True)
            (state / 'server.pid').write_text('123')
            path = private / 'fresh.jsonl'
            if default_path:
                path = private / 'evidence/s3d2b4/endurance-20261212T010203123456Z.jsonl'
            if existing:
                target = path if existing == 'jsonl' else path.with_suffix(existing)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text('original evidence')
            clock = Clock();clock.now = 0;clock.interrupt = interrupt;clock.handlers = {}
            child = Child(clock, finish, code)
            argv = ['monitor_endurance.py', '--duration-seconds', str(duration),
                    '--interval', str(interval), '--browser-seconds', str(browser)]
            if not default_path:argv += ['--evidence', str(path)]
            popen = stack.enter_context(patch.object(monitor.subprocess, 'Popen',
                         side_effect=launch_error, return_value=child))
            stack.enter_context(patch.object(monitor, 'ROOT', root))
            stack.enter_context(patch.object(monitor, 'datetime', FixedDatetime))
            stack.enter_context(patch.object(monitor.time, 'monotonic', clock.monotonic))
            stack.enter_context(patch.object(monitor.threading, 'Event', clock.event))
            stack.enter_context(patch.object(monitor.signal, 'signal', lambda sig, fn: clock.handlers.update({sig:fn})))
            stack.enter_context(patch.object(monitor.os, 'killpg'))
            stack.enter_context(patch.object(monitor, 'resource_sample', lambda server,live,b:dict(server_pid=server,live=live,processes=[])))
            stack.enter_context(patch.object(monitor.urllib.request, 'urlopen', lambda *a,**k:io.BytesIO(json.dumps(dict(state='running',error=live_error,recent_detection_fps=5)).encode())))
            stack.enter_context(patch('sys.argv', argv))
            stack.enter_context(patch('sys.stdout', io.StringIO()))
            if existing:
                with self.assertRaises(FileExistsError):monitor.main()
                self.assertEqual(target.read_text(), 'original evidence')
                return
            exitcode = monitor.main()
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            status = json.loads(path.with_suffix('.status.json').read_text())
            self.assertTrue(status['done'])
            self.assertEqual(rows[-1]['errors'], status['errors'])
            self.assertEqual(rows[-1]['browser'], status['browser'])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            terminal = [r for r in rows if r['record'].startswith('browser_') and r['record'] != 'browser_started']
            self.assertEqual(len(terminal), int(browser > 0))
            return dict(rows=rows,status=status,terminal=terminal,exitcode=exitcode,
                        filename=path.name,popen=popen,child=child)

    def test_generated_identifier_contract_and_filename_format(self):
        result = self.run_monitor(finish=.5, default_path=True)
        event = result['terminal'][0]
        self.assertEqual(event['run_id'], 'endurance-client-20261212t010203123456z')
        self.assertRegex(event['run_id'], r'^[a-z0-9-]+$')
        self.assertEqual(result['filename'], 'endurance-20261212T010203123456Z.jsonl')
        env = result['popen'].call_args.kwargs['env']
        self.assertEqual(env['LAB_PROBE_RUN'], event['run_id'])
        self.assertTrue(event['evidence_directory'].endswith(event['run_id']))

    def test_identifier_uniqueness_preserved(self):
        base = FixedDatetime.now()
        ids = {monitor.BrowserProbe((base+timedelta(microseconds=i)).strftime('%Y%m%dT%H%M%S%fZ'),1,Path('x.jsonl'),Mock(),Mock()).run_id for i in range(1000)}
        self.assertEqual(len(ids),1000)
        self.assertTrue(all(re.fullmatch(r'[a-z0-9-]+', value) for value in ids))

    def test_success_once(self):
        r=self.run_monitor(finish=.5)
        self.assertEqual(r['terminal'][0]['outcome'],'completed')
        self.assertTrue(r['terminal'][0]['success']);self.assertEqual(r['status']['errors'],0)
        self.assertEqual(r['exitcode'],0)

    def test_nonzero_counted_once(self):
        r=self.run_monitor(finish=.5,code=7)
        self.assertEqual(r['terminal'][0]['outcome'],'nonzero_exit')
        self.assertEqual(r['terminal'][0]['exitcode'],7)
        self.assertEqual(r['status']['errors'],1);self.assertEqual(r['exitcode'],1)

    def test_launch_failure(self):
        r=self.run_monitor(launch_error=FileNotFoundError('node missing'))
        self.assertEqual(r['terminal'][0]['outcome'],'launch_failed')
        self.assertEqual(r['terminal'][0]['record'],'browser_launch_failed')
        self.assertEqual(r['status']['errors'],1)
        self.assertEqual(r['rows'][-1]['reason'],'duration_completed')

    def test_exit_between_last_sample_and_finalisation(self):
        r=self.run_monitor(duration=2,finish=1.5)
        self.assertEqual(r['terminal'][0]['outcome'],'completed')
        self.assertEqual(r['child'].waits,[])
        self.assertEqual(r['status']['errors'],0)

    def test_deadline_running_even_zero_signal_exit_is_incomplete(self):
        r=self.run_monitor(duration=1,browser=1)
        self.assertEqual(r['terminal'][0]['outcome'],'monitor_deadline')
        self.assertFalse(r['terminal'][0]['success'])
        self.assertEqual(r['terminal'][0]['exitcode'],0)
        self.assertEqual(r['status']['errors'],1)
        self.assertEqual(r['rows'][-1]['reason'],'duration_completed')
        self.assertEqual(r['rows'][-1]['monitoring_elapsed_seconds'],1)
        self.assertTrue(all(t<=2 for t in r['child'].waits))

    def test_external_interruption(self):
        r=self.run_monitor(interrupt=1)
        self.assertEqual(r['terminal'][0]['outcome'],'monitor_interrupted')
        self.assertEqual(r['status']['reason'],'signal_15')
        self.assertEqual(r['status']['errors'],1);self.assertEqual(r['exitcode'],130)

    def test_browser_finished_before_external_stop_is_success(self):
        r=self.run_monitor(interrupt=1,finish=.5)
        self.assertEqual(r['terminal'][0]['outcome'],'completed')
        self.assertEqual(r['status']['errors'],0)
        self.assertEqual(r['status']['reason'],'signal_15')

    def test_disabled_browser_unchanged(self):
        r=self.run_monitor(browser=0)
        r['popen'].assert_not_called();self.assertEqual(r['terminal'],[])
        self.assertEqual(r['status']['errors'],0)
        self.assertEqual(r['status']['samples'],3)
        self.assertIsNone(r['status']['browser'])

    def test_disabled_browser_retains_monitor_only_exit_policy(self):
        r=self.run_monitor(browser=0,live_error='source interrupted')
        self.assertEqual(r['status']['errors'],3)
        self.assertEqual(r['status']['reason'],'duration_completed')
        self.assertEqual(r['exitcode'],0)
        self.assertIsNone(r['status']['browser'])

    def test_cleanup_failure_cannot_be_browser_success(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(monitor,'ROOT',Path(folder)):
            probe=monitor.BrowserProbe('a',1,Path(folder)/'x.jsonl',Mock(),Mock())
            probe.process=Mock();probe.process.poll.return_value=0
            with patch.object(probe,'_cleanup_chromium',return_value=['process remained']) as cleanup:
                probe.poll();probe.poll();probe.finish('duration_completed')
            self.assertEqual(probe.terminal['outcome'],'cleanup_failed')
            self.assertFalse(probe.terminal['success'])
            probe.fail.assert_called_once();probe.write.assert_called_once();cleanup.assert_called_once()

    def test_existing_evidence_cannot_be_overwritten(self):
        self.run_monitor(existing='jsonl')

    def test_existing_sidecars_cannot_be_overwritten(self):
        for suffix in ['.status.json','.pid','.browser.log']:
            with self.subTest(suffix=suffix):self.run_monitor(existing=suffix)

    def test_existing_browser_directory_not_reused_or_cleaned(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(monitor,'ROOT',Path(folder)):
            write,fail=Mock(),Mock()
            probe=monitor.BrowserProbe('20261212T010203123456Z',1,Path(folder)/'x.jsonl',write,fail)
            probe.directory.mkdir(parents=True);(probe.directory/'keep').write_text('original')
            with patch.object(monitor.subprocess,'Popen') as popen:
                probe.start();probe.poll();probe.finish('duration_completed')
                popen.assert_not_called()
            self.assertEqual((probe.directory/'keep').read_text(),'original')
            self.assertEqual(write.call_count,1);fail.assert_called_once()
            self.assertEqual(probe.terminal['outcome'],'launch_failed')

    def test_sigkill_escalation_has_bounded_wait(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(monitor,'ROOT',Path(folder)):
            probe=monitor.BrowserProbe('a',1,Path(folder)/'x.jsonl',Mock(),Mock())
            child=Mock(pid=987654,returncode=-9);child.poll.return_value=None
            child.wait.side_effect=[subprocess.TimeoutExpired('node',2),-9]
            probe.process=child
            with patch.object(monitor.os,'killpg') as kill:
                probe.finish('duration_completed');probe.finish('duration_completed')
            self.assertEqual([c.args[1] for c in kill.call_args_list],[signal.SIGTERM,signal.SIGKILL])
            self.assertEqual([c.kwargs['timeout'] for c in child.wait.call_args_list],[2,1])
            probe.fail.assert_called_once()


if __name__=='__main__':unittest.main()
