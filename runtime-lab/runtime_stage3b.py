"""Synthetic process ownership, inheritance and cleanup probes; no WAMF imports."""
import argparse
import ast
import hashlib
import json
import multiprocessing as mp
from multiprocessing.managers import BaseManager
import os
from pathlib import Path
import signal
import sys
import tempfile
import threading

import runtime_probes as previous

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
EVIDENCE = LOCAL / 'evidence/s3d2a3b/runtime'
IMPORT_PID = os.getpid()
STATE = 'import-time'


class Store:
    def __init__(self):
        self.value = 7
        self.lock = threading.Lock()

    def increment(self):
        with self.lock:
            self.value += 5
            return self.value

    def identity(self):
        return dict(pid=os.getpid(), ppid=os.getppid())


class Manager(BaseManager):
    pass


Manager.register('Store', Store)


def original_parent_predicate(owner):
    source = (Path('/home/ian/WAMF-DEV/app/process_control.py')).read_text()
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'native_restart_available')
    ns = dict(os=os, _supervisor_pid=owner)
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'process_control.py', 'exec'), ns)
    return ns['native_restart_available'](), hashlib.sha256(ast.get_source_segment(source, node).encode()).hexdigest()


def inspect_worker(store, channel, owner, descriptor, identity):
    try:
        stat = os.fstat(descriptor)
        inherited = (stat.st_dev, stat.st_ino) == tuple(identity)
    except OSError:
        inherited = False
    descriptor_value = os.read(descriptor, 1).decode() if inherited else None
    restart, source_hash = original_parent_predicate(owner)
    parent = mp.parent_process()
    channel.send(dict(pid=os.getpid(), ppid=os.getppid(), logical_parent_pid=parent.pid,
                      os_direct_parent=os.getppid() == owner, parent_predicate=restart,
                      predicate_sha256=source_hash, value=store.increment(), import_pid=IMPORT_PID,
                      module_state=STATE, parent_descriptor_inherited=inherited,
                      descriptor_read=descriptor_value, inherited_usr1_callable=callable(signal.getsignal(signal.SIGUSR1))))
    channel.close()


def signal_worker(channel):
    def handled(signum, frame):
        channel.send(dict(signal=signum, pid=os.getpid()))
        raise SystemExit(0)
    signal.signal(signal.SIGUSR1, handled)
    signal.signal(signal.SIGTERM, handled)
    channel.send(dict(ready=True, pid=os.getpid()))
    while True:
        signal.pause()


def child_processes():
    found = []
    for item in previous.group_members(os.getpgrp()):
        pid, state = item
        try:
            command = Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0', b' ').decode()
        except OSError:
            command = ''
        role = ('resource_tracker' if 'resource_tracker' in command else
                'forkserver' if 'forkserver import main' in command else 'controller-or-worker')
        found.append(dict(pid=pid, state=state, role=role))
    return found


def worker(method):
    global STATE
    default = mp.get_start_method()
    available = mp.get_all_start_methods()
    context = mp.get_context(method)
    STATE = 'parent-mutated'
    owner = os.getpid()
    previous_handler = signal.signal(signal.SIGUSR1, lambda signum, frame: None)
    manager = Manager(ctx=context, shutdown_timeout=1)
    processes = []
    channels = []
    temporary = tempfile.TemporaryFile(dir=LOCAL / 'tmp')
    descriptor = temporary.fileno()
    os.set_inheritable(descriptor, False)
    os.write(descriptor, b'abc')
    os.lseek(descriptor, 0, os.SEEK_SET)
    stat = os.fstat(descriptor)
    try:
        manager.start()
        store = manager.Store()
        manager_identity = store.identity()
        replacements = []
        for index in range(3):
            receive, send = context.Pipe(duplex=False)
            channels.extend([receive, send])
            process = context.Process(target=inspect_worker, args=(store, send, owner, descriptor, (stat.st_dev, stat.st_ino)))
            processes.append(process)
            process.start()
            send.close()
            assert receive.poll(10)
            result = receive.recv()
            process.join(10)
            assert not process.is_alive() and process.exitcode == 0
            assert result['value'] == 12 + index * 5 and result['logical_parent_pid'] == owner
            assert result['os_direct_parent'] == (method != 'forkserver')
            assert result['parent_predicate'] == (method != 'forkserver')
            assert result['parent_descriptor_inherited'] == (method == 'fork')
            assert result['module_state'] == ('parent-mutated' if method == 'fork' else 'import-time')
            replacements.append(dict(result, exitcode=process.exitcode, reaped=True))
            receive.close()
        assert os.lseek(descriptor, 0, os.SEEK_CUR) == (3 if method == 'fork' else 0)
        signals = []
        for signum in [signal.SIGUSR1, signal.SIGTERM, signal.SIGKILL]:
            receive, send = context.Pipe(duplex=False)
            channels.extend([receive, send])
            process = context.Process(target=signal_worker, args=(send,))
            processes.append(process)
            process.start()
            send.close()
            assert receive.poll(10) and receive.recv()['ready']
            os.kill(process.pid, signum)
            response = None
            if signum != signal.SIGKILL:
                assert receive.poll(10)
                response = receive.recv()
                assert response['signal'] == signum
            process.join(10)
            assert not process.is_alive() and process.exitcode == (-signum if signum == signal.SIGKILL else 0)
            signals.append(dict(signal=signal.Signals(signum).name, exitcode=process.exitcode, response=response, reaped=True))
            receive.close()
        # A worker created after unexpected termination can still use the manager.
        receive, send = context.Pipe(duplex=False)
        channels.extend([receive, send])
        process = context.Process(target=inspect_worker, args=(store, send, owner, -1, (-1, -1)))
        processes.append(process)
        process.start()
        send.close()
        assert receive.poll(10)
        replacement = receive.recv()
        process.join(10)
        assert not process.is_alive() and process.exitcode == 0 and replacement['value'] == 27
        helpers_before_shutdown = child_processes()
        manager.shutdown()
        assert not manager._process.is_alive() and manager._process.exitcode == 0
        helpers_after_shutdown = child_processes()
        return dict(python=sys.version, available_methods=available, default_method=default,
                    tested_method=method, owner_pid=owner, manager_identity=manager_identity,
                    manager_exitcode=manager._process.exitcode, replacements=replacements,
                    descriptor_parent_offset=os.lseek(descriptor, 0, os.SEEK_CUR), signal_runs=signals,
                    replacement_after_sigkill=replacement, helpers_before_shutdown=helpers_before_shutdown,
                    helpers_after_manager_shutdown=helpers_after_shutdown,
                    default_unchanged=mp.get_start_method() == default,
                    qualification='Synthetic resources and selected predicate AST only; no WAMF lifecycle/native thread-fork test')
    finally:
        for process in processes:
            if process.pid is not None:
                if process.is_alive():
                    process.kill()
                process.join(5)
                if not process.is_alive():
                    process.close()
        if getattr(manager, '_process', None) is not None and manager._process.is_alive():
            manager.shutdown()
        for channel in channels:
            channel.close()
        temporary.close()
        signal.signal(signal.SIGUSR1, previous_handler)


def controller():
    output = ROOT / 'runtime-lab/reports/s3d2a3b-runtime.json'
    assert not output.exists()
    EVIDENCE.mkdir(exist_ok=False)
    previous.EVIDENCE = EVIDENCE
    report = {}
    for name, directory in [('b', 'candidate-b-py313'), ('b1', 'candidate-b1-py313'), ('c', 'candidate-c-py314')]:
        python = LOCAL / 'venvs' / directory / 'bin/python'
        startup = []
        for index in range(7):
            code = 'import sys,json;print(json.dumps(dict(version=sys.version,exit="normal")))'
            startup.append(previous.bounded([python, '-B', '-c', code], f'{name}-startup-{index}'))
        methods = []
        for method in ['fork', 'forkserver', 'spawn']:
            for iteration in range(2):
                methods.append(previous.bounded([python, '-B', Path(__file__), '--method', method], f'{name}-{method}-{iteration}', timeout=45))
        timeout = previous.bounded([python, '-B', '-c', 'import time;print("READY",flush=True);time.sleep(60)'],
                                   f'{name}-timeout', timeout=.3, expect_timeout=True)
        report[name] = dict(startup=startup, contexts=methods, timeout=timeout)
        print('Extended probes passed', name, flush=True)
    output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--method', choices=['fork', 'forkserver', 'spawn'])
    args = parser.parse_args()
    if args.method:
        print(json.dumps(worker(args.method)))
    else:
        controller()
