"""Standalone bounded-duration read-only resource monitor for the inference lab.

Default: one sample/minute for one hour. Never starts/stops inference, workers or
publishers. Optionally owns a finite real-browser probe. Evidence is private JSONL;
status is atomically updated alongside it. Safe to detach from a Codex/shell session.
"""
import argparse
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
import traceback
import urllib.request
from measure_pipeline import ROOT,descendants,process


def utc():
    return datetime.now(timezone.utc).isoformat()



class BrowserProbe:
    """One requested browser, one terminal record, bounded cleanup."""

    def __init__(self, stamp, duration, evidence, write, fail):
        self.run_id = 'endurance-client-' + stamp.lower()
        self.directory = ROOT / '.runtime-lab/evidence/s3d2b4' / self.run_id
        self.duration = duration
        self.log_path = evidence.with_suffix('.browser.log')
        self.write = write
        self.fail = fail
        self.process = None
        self.terminal = None

    def _finish(self, outcome, exitcode=None, **details):
        if self.terminal is not None:
            return
        cleanup = self._cleanup_chromium()
        if cleanup and outcome == 'completed':
            outcome = 'cleanup_failed'
        success = outcome == 'completed'
        if not success:
            self.fail()
        record = ('browser_completed' if success else 'browser_launch_failed'
                  if outcome == 'launch_failed' else 'browser_error'
                  if outcome == 'nonzero_exit' else 'browser_incomplete')
        self.terminal = dict(record=record, utc=utc(), outcome=outcome,
            success=success, exitcode=exitcode, run_id=self.run_id,
            evidence_directory=str(self.directory), duration_seconds=self.duration,
            cleanup_errors=cleanup, **details)
        self.write(self.terminal)

    def start(self):
        try:
            if self.directory.exists():
                raise FileExistsError('Browser evidence directory already exists')
            # Keep the evidence filename convention; only the browser ID is lowercased.
            with self.log_path.open('xb') as log:
                self.process = subprocess.Popen(
                    ['node', 'inference-lab/tests/preview_probe.mjs'], cwd=ROOT,
                    env=dict(os.environ, LAB_PROBE_RUN=self.run_id,
                             LAB_PROBE_SECONDS=str(self.duration)),
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    start_new_session=True)
            self.write(dict(record='browser_started', utc=utc(), pid=self.process.pid,
                duration_seconds=self.duration, run_id=self.run_id,
                evidence_directory=str(self.directory)))
        except OSError as exc:
            self._finish('launch_failed', message=str(exc), type=type(exc).__name__)

    def poll(self):
        if self.process is not None and self.terminal is None:
            code = self.process.poll()
            if code is not None:
                self._finish('completed' if code == 0 else 'nonzero_exit', code)

    def finish(self, reason):
        # Recheck even after the last sample: the browser may have exited meanwhile.
        self.poll()
        if self.terminal is not None or self.process is None:
            return
        shutdown_errors = []
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                shutdown_errors.append('Node did not exit after SIGKILL within one second')
        # A browser alive at the deadline is incomplete even if signal handling exits 0.
        self._finish('monitor_deadline' if reason == 'duration_completed'
                     else 'monitor_interrupted', self.process.returncode,
                     monitor_reason=reason, termination_requested=True,
                     shutdown_errors=shutdown_errors)

    def _cleanup_chromium(self):
        # Chromium owns a separate process group. A killed/hung Node probe cannot
        # be relied upon to release it; the exclusive probe directory owns this PID.
        if self.process is None:
            return []
        pid_path = self.directory / 'chromium.pid'
        if not pid_path.exists():
            return []  # Launch failed before Chromium, or a mocked subprocess.
        try:
            pid = int(pid_path.read_text())
            if pid <= 1 or pid == os.getpgrp():
                return ['Invalid owned Chromium process group']
            command = Path(f'/proc/{pid}/cmdline')
            if command.exists():
                args = command.read_bytes().split(b'\0')
                expected = ('--user-data-dir=' + str(self.directory / 'profile')).encode()
                if expected not in args:
                    return ['Chromium PID ownership check failed; no signal sent']
            def running():
                members = []
                for entry in Path('/proc').iterdir():
                    if not entry.name.isdigit():
                        continue
                    try:
                        if os.getpgid(int(entry.name)) == pid:
                            stat = (entry / 'stat').read_text()
                            if stat[stat.rfind(')')+2:].split()[0] != 'Z':
                                members.append(int(entry.name))
                    except (OSError, ValueError):
                        pass
                return members
            for sig in [signal.SIGTERM, signal.SIGKILL]:
                if not running():
                    return []
                try:
                    os.killpg(pid, sig)
                except ProcessLookupError:
                    return []
                deadline = time.monotonic() + 1
                while running() and time.monotonic() < deadline:
                    time.sleep(.05)
            return ['Chromium processes remained after bounded shutdown'] if running() else []
        except (OSError, ValueError) as exc:
            return [type(exc).__name__ + ': ' + str(exc)]



def resource_sample(server, live, browser):
    pids = descendants(server)
    if browser and browser.process and browser.process.poll() is None:
        pids.update(descendants(browser.process.pid))
    return dict(server_pid=server, live=live,
        processes=[p for pid in sorted(pids) if (p:=process(pid))],
        host_stat=Path('/proc/stat').read_text().splitlines()[0],
        host_meminfo=Path('/proc/meminfo').read_text(), host_load=list(os.getloadavg()),
        temperature_c=int(Path('/sys/class/apex/apex_0/temp').read_text())/1000,
        device_owned=Path('/sys/class/apex/apex_0/is_device_owned').read_text().strip())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration-seconds',type=float,default=3600)
    parser.add_argument('--interval',type=float,default=60)
    parser.add_argument('--browser-seconds',type=int,default=0)
    parser.add_argument('--evidence',type=Path)
    args=parser.parse_args()
    if not 1<=args.duration_seconds<=86400 or not 1<=args.interval<=3600 or args.interval>args.duration_seconds:
        parser.error('Use duration 1–86400 seconds and interval 1–min(duration,3600)')
    if not 0<=args.browser_seconds<=args.duration_seconds:
        parser.error('Browser duration must be zero or at most the monitoring duration')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    evidence=args.evidence or ROOT/'.runtime-lab/evidence/s3d2b4'/('endurance-'+stamp+'.jsonl')
    evidence=evidence.resolve()
    private=(ROOT/'.runtime-lab').resolve()
    if not evidence.is_relative_to(private):parser.error('Keep raw evidence beneath .runtime-lab')
    evidence.parent.mkdir(parents=True,exist_ok=True)
    status_path=evidence.with_suffix('.status.json')
    pid_path=evidence.with_suffix('.pid')
    for path in [status_path, pid_path, evidence.with_suffix('.browser.log'), status_path.with_suffix('.tmp')]:
        if path.exists():raise FileExistsError('Evidence sidecar already exists: '+str(path))
    fd=os.open(evidence,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(os.open(pid_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as pid_file:
        pid_file.write(str(os.getpid()))
    stopped=threading.Event();reason='duration_completed';browser=None
    def stop(signum,frame):
        nonlocal reason
        reason='signal_'+str(signum);stopped.set()
    for sig in [signal.SIGTERM,signal.SIGINT]:signal.signal(sig,stop)
    start=time.monotonic();deadline=start+args.duration_seconds
    header=dict(record='start',utc=utc(),pid=os.getpid(),duration_seconds=args.duration_seconds,interval_seconds=args.interval,browser_seconds=args.browser_seconds,evidence=str(evidence),expected_end_utc=(datetime.now(timezone.utc)+timedelta(seconds=args.duration_seconds)).isoformat(),browser_deadline_policy='terminate_at_monitor_deadline_without_extending_workload')
    samples=errors=0
    def status(done=False):
        data={**header,'record':'status','updated_utc':utc(),'elapsed_seconds':time.monotonic()-start,'samples':samples,'errors':errors,'done':done,'reason':reason if done else 'running','browser':browser.terminal if browser else None}
        temporary=status_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(data,indent=2));os.chmod(temporary,0o600);temporary.replace(status_path)
    def get(path):
        remaining=max(.1,deadline-time.monotonic())
        with urllib.request.urlopen('http://127.0.0.1:8090/api/'+path,timeout=min(8,remaining)) as response:
            return json.load(response)
    print('Evidence:',evidence,flush=True)
    with os.fdopen(fd,'w') as output:
        def write(row):
            output.write(json.dumps(row,allow_nan=False)+'\n');output.flush()
        write(header);status()
        try:
            if args.browser_seconds:
                def browser_failure():
                    nonlocal errors
                    errors += 1
                browser = BrowserProbe(stamp, args.browser_seconds, evidence, write, browser_failure)
                browser.start()
            due=start
            while not stopped.is_set() and time.monotonic()<deadline:
                if stopped.wait(max(0,min(due,deadline)-time.monotonic())) or time.monotonic()>=deadline:break
                elapsed=time.monotonic()-start
                try:
                    server=int((ROOT/'.runtime-lab/inference-lab/server.pid').read_text())
                    live=get('live/status')
                    row=dict(record='sample',utc=utc(),elapsed_seconds=elapsed,**resource_sample(server,live,browser))
                    if live.get('error'):errors+=1
                    write(row);samples+=1
                    print(f'{utc()} sample={samples} elapsed={elapsed:.0f}s state={live["state"]} detection_fps={live["recent_detection_fps"]:.3f} error={live.get("error")}',flush=True)
                except Exception as exc:
                    errors+=1
                    # HTTPError owns a response body and must be closed explicitly.
                    if hasattr(exc,'close'):exc.close()
                    write(dict(record='error',utc=utc(),elapsed_seconds=elapsed,type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc(limit=5)))
                    print(f'{utc()} monitoring error: {type(exc).__name__}: {exc}',flush=True)
                if browser:
                    browser.poll()
                status();due+=args.interval
                if due<time.monotonic():due=time.monotonic()+args.interval
        finally:
            monitoring_elapsed = time.monotonic()-start
            cleanup_start = time.monotonic()
            if browser:
                browser.finish(reason)
            cleanup_elapsed = time.monotonic()-cleanup_start
            write(dict(record='end',utc=utc(),elapsed_seconds=time.monotonic()-start,samples=samples,errors=errors,reason=reason,monitoring_elapsed_seconds=monitoring_elapsed,cleanup_elapsed_seconds=cleanup_elapsed,browser=browser.terminal if browser else None))
            status(done=True)
            print('Monitoring ended:',reason,'samples',samples,'errors',errors,flush=True)
    return (1 if browser and not browser.terminal['success'] else 0) if reason=='duration_completed' else 130


if __name__=='__main__':raise SystemExit(main())
