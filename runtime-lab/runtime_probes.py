"""Standalone synthetic runtime observations; never import WAMF lifecycle code."""
import argparse
import json
import multiprocessing as mp
from multiprocessing.managers import BaseManager
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
EVIDENCE = LOCAL / 'evidence/s3d2a3a'


class Store:
    def __init__(self):
        self.value = 7
        self.lock = threading.Lock()

    def increment(self, number):
        with self.lock:
            self.value += number
            return self.value


class Manager(BaseManager):
    pass


Manager.register('Store', Store)


def count_worker(store, channel):
    channel.send(dict(value=store.increment(5), python=sys.version.split()[0], pid=os.getpid(), ppid=os.getppid()))
    channel.close()


def worker(method):
    default = mp.get_start_method()
    available = mp.get_all_start_methods()
    context = mp.get_context(method)
    owner = os.getpid()
    manager = Manager(ctx=context, shutdown_timeout=1)
    process = None
    receive, send = context.Pipe(duplex=False)
    try:
        manager.start()
        store = manager.Store()
        process = context.Process(target=count_worker, args=(store, send))
        process.start()
        send.close()
        assert receive.poll(10), 'No synthetic worker response'
        response = receive.recv()
        assert response['value'] == 12 and response['python'] == sys.version.split()[0]
        process.join(timeout=10)
        assert not process.is_alive() and process.exitcode == 0
        exitcode = process.exitcode
        manager.shutdown()
        assert not manager._process.is_alive() and manager._process.exitcode == 0
        return dict(python=sys.version.split()[0], available_methods=available, default_method=default,
                    tested_method=method, default_unchanged=mp.get_start_method() == default,
                    manager_store_roundtrip=True, worker_exitcode=exitcode, manager_exitcode=manager._process.exitcode,
                    worker_parent_is_controller=response['ppid'] == owner,
                    qualification='Synthetic standard-library manager/worker only; no WAMF lifecycle or native-thread fork claim')
    finally:
        receive.close()
        send.close()
        if process is not None:
            if process.is_alive():
                process.kill()
                process.join(timeout=5)
            if process.pid is not None and not process.is_alive():
                process.close()
        if manager._process is not None and manager._process.is_alive():
            manager.shutdown()


def group_members(group):
    result = []
    for path in Path('/proc').iterdir():
        if path.name.isdigit():
            try:
                fields = (path / 'stat').read_text().rsplit(')', 1)[1].split()
                if int(fields[2]) == group:
                    result.append((int(path.name), fields[0]))
            except (OSError, ValueError, IndexError):
                pass
    return result


def bounded(command, label, timeout=35, expect_timeout=False):
    env = dict(PATH=os.defpath, LANG='C.UTF-8', TMPDIR=str(LOCAL / 'tmp'), PYTHONDONTWRITEBYTECODE='1',
               OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='4')
    started = time.perf_counter()
    process = subprocess.Popen([str(x) for x in command], cwd=ROOT, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    timed_out = False
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(process.pid, signal.SIGKILL)
        out, err = process.communicate(timeout=5)
    except BaseException:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate(timeout=5)
        raise
    elapsed_ms = (time.perf_counter() - started) * 1000
    deadline = time.monotonic() + 3
    remaining = group_members(process.pid)
    while remaining and time.monotonic() < deadline:
        time.sleep(.02)
        remaining = group_members(process.pid)
    (EVIDENCE / (label + '.stderr')).write_text(err)
    assert timed_out == expect_timeout, (label, timed_out)
    assert not remaining, (label, 'Owned process group did not exit', remaining)
    if not expect_timeout:
        assert process.returncode == 0, (label, process.returncode, err)
    else:
        assert process.returncode == -signal.SIGKILL
    return dict(result=None if expect_timeout else json.loads(out), elapsed_ms=elapsed_ms,
                timed_out=timed_out, process_reaped=process.poll() is not None,
                owned_group_empty=not remaining, ready_before_timeout='READY' in out)


def controller():
    target = ROOT / 'runtime-lab/reports/candidate-b-runtime-probes.json'
    if target.exists():
        raise FileExistsError('Preserve runtime evidence')
    environments = {'candidate-a': LOCAL / 'venvs/candidate-a-py312/bin/python',
                    'candidate-b': LOCAL / 'venvs/candidate-b-py313/bin/python'}
    report = {}
    for name, python in environments.items():
        startup = []
        for index in range(5):
            code = 'import sys,json;print(json.dumps(dict(version=sys.version.split()[0],exit="normal")))'
            startup.append(bounded([python, '-B', '-c', code], f'{name}-startup-{index}'))
        imports = bounded([python, '-B', ROOT / 'runtime-lab/inventory.py'], f'{name}-native-imports')
        methods = []
        for method in ['fork', 'spawn', 'forkserver']:
            for iteration in range(2):
                methods.append(bounded([python, '-B', Path(__file__), '--method', method],
                                       f'{name}-{method}-{iteration}'))
        timeout = bounded([python, '-B', '-c', 'import time;print("READY",flush=True);time.sleep(60)'],
                          f'{name}-timeout', timeout=.3, expect_timeout=True)
        report[name] = dict(startup_shutdown=startup, native_imports=imports, context_runs=methods, timeout=timeout)
        print('Standalone probes completed:', name, flush=True)
    target.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--method', choices=['fork', 'spawn', 'forkserver'])
    args = parser.parse_args()
    if args.method:
        print(json.dumps(worker(args.method)))
    else:
        controller()
