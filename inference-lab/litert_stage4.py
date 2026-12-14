"""Bounded CPU API, invalid-model, AIY, sustained inference and cleanup probes.

Never import WAMF or initialize accelerator interfaces. Generated models are
synthetic identity tensors only, stored inside ignored QA evidence.
"""
import argparse
import ast
import gc
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time
import warnings
import weakref

import cpu_baseline as cpu
from compare_candidate_a import exact

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
EVIDENCE = LOCAL / 'evidence/s3d2a4'
RESULTS = ROOT / 'inference-lab/results'
BUNDLED = LOCAL / 'models/bundled-1.tflite'
AIY = EVIDENCE / 'models/bird-aiy-v1.tflite'
AIY_SHA = '1dea79841cd7d767515c928ed5010ec49df57bef37aaa894f70b44eaa45d1cab'


def encode(value):
    import numpy as np
    if isinstance(value, np.ndarray):
        return dict(type=type(value).__name__, dtype=str(value.dtype), shape=list(value.shape), values=value.tolist())
    if isinstance(value, type):
        return value.__module__ + '.' + value.__name__
    if isinstance(value, np.generic):
        return dict(type=type(value).__module__ + '.' + type(value).__name__, value=value.item())
    if isinstance(value, dict):
        return {k: encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    return value


def validation_functions():
    import math
    import numpy as np
    source = Path('/home/ian/WAMF-DEV/app/classifier_model.py').read_text()
    tree = ast.parse(source)
    names = ['ModelValidationError', '_quantization', '_managed_tensors']
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    namespace = dict(np=np, math=math)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'classifier_model.py (selected AST)', 'exec'), namespace)
    return namespace, {n.name: hashlib.sha256(ast.get_source_segment(source, n).encode()).hexdigest() for n in nodes}


def current_memory():
    status = Path('/proc/self/status').read_text().splitlines()
    rss = int(next(line.split()[1] for line in status if line.startswith('VmRSS:')))
    return dict(rss_kib=rss, peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                open_fds=len(list(Path('/proc/self/fd').iterdir())), threads=len(list(Path('/proc/self/task').iterdir())))


def prepare_inputs():
    import numpy as np
    from PIL import Image
    frozen = json.loads((ROOT / 'inference-lab/fixtures.json').read_text())['fixtures']
    rows = [dict(id=f['id'], file=str(LOCAL / 'fixtures' / (f['id'] + '.png'))) for f in frozen]
    rows += json.loads((ROOT / 'inference-lab/corpus-s3d2a2.json').read_text())['fixtures']
    tensors = []
    for row in rows:
        path = ROOT / row['file']
        if row.get('sha256'):
            assert hashlib.sha256(path.read_bytes()).hexdigest() == row['sha256']
        with Image.open(path) as image, image.convert('RGB') as rgb, rgb.resize((224, 224)) as resized:
            tensor = np.ascontiguousarray(np.asarray(resized, dtype=np.uint8)[None, ...])
        tensors.append((row['id'], tensor))
    return tensors


def worker(job):
    import numpy as np
    from ai_edge_litert.interpreter import Interpreter, load_delegate
    action = job['action']
    if action == 'aiy':
        assert hashlib.sha256(AIY.read_bytes()).hexdigest() == AIY_SHA
        cpu.MODEL_SHA256 = AIY_SHA
        sys.stdin = io.StringIO(json.dumps(dict(job, action='infer', model=str(AIY), numpy_version='2.5.5',
                                               python_version='3.14.11')))
        return cpu.worker()
    if action == 'make-artifacts':
        import flatbuffers
        from ai_edge_litert import schema_py_generated as schema
        directory = EVIDENCE / 'invalid-models'
        directory.mkdir(exist_ok=False)
        for name, data in [('empty.tflite', b''), ('invalid.tflite', b'not a TFLite model\x00'),
                           ('truncated8.tflite', BUNDLED.read_bytes()[:8]), ('truncated1024.tflite', BUNDLED.read_bytes()[:1024])]:
            (directory / name).write_bytes(data)
        tensor = schema.TensorT()
        tensor.name = b'synthetic_float_identity'
        tensor.shape = np.asarray([1, 1], dtype=np.int32)
        tensor.type = schema.TensorType.FLOAT32
        tensor.buffer = 0
        graph = schema.SubGraphT()
        graph.tensors = [tensor]
        graph.inputs = np.asarray([0], dtype=np.int32)
        graph.outputs = np.asarray([0], dtype=np.int32)
        graph.operators = []
        graph.name = b'synthetic-main'
        model = schema.ModelT()
        model.version = 3
        model.subgraphs = [graph]
        model.buffers = [schema.BufferT()]
        model.operatorCodes = []
        model.description = b'QA synthetic unsupported WAMF input contract; no trained weights'
        builder = flatbuffers.Builder(1024)
        builder.Finish(model.Pack(builder), file_identifier=b'TFL3')
        (directory / 'float-identity.tflite').write_bytes(bytes(builder.Output()))
        return dict(files={p.name: dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), size=p.stat().st_size) for p in directory.iterdir()})
    if action == 'failure':
        case = job['case']
        arguments = dict(model_path=str(BUNDLED), num_threads=4)
        if case in ['missing', 'empty', 'invalid', 'truncated8', 'truncated1024', 'float-identity']:
            arguments['model_path'] = str(EVIDENCE / 'invalid-models' / (case + '.tflite'))
        elif case == 'no-model':
            arguments = dict(num_threads=4)
        elif case == 'both-model-sources':
            arguments['model_content'] = BUNDLED.read_bytes()
        elif case.startswith('threads-'):
            arguments['num_threads'] = {'zero': 0, 'negative': -1, 'string': '4', 'float': 1.5, 'bool': True}[case[8:]]
        elif case == 'unknown-keyword':
            arguments['unsupported_argument'] = True
        try:
            interpreter = Interpreter(**arguments)
            interpreter.allocate_tensors()
            if case == 'float-identity':
                details = interpreter.get_input_details()
                interpreter.set_tensor(details[0]['index'], np.asarray([[.25]], dtype=np.float32))
                interpreter.invoke()
                native_output = interpreter.get_tensor(interpreter.get_output_details()[0]['index']).tolist()
                namespace, hashes = validation_functions()
                from types import SimpleNamespace
                try:
                    namespace['_managed_tensors'](details, interpreter.get_output_details(), SimpleNamespace(class_count=1))
                except namespace['ModelValidationError'] as exc:
                    return dict(native_identity_output=native_output, exception=type(exc).__name__, message=str(exc), source_sha256=hashes)
            return dict(exception=None, accepted=True)
        except Exception as exc:
            return dict(exception=type(exc).__name__, message=str(exc))
    if action == 'timeout':
        interpreter = Interpreter(model_path=str(BUNDLED), num_threads=4)
        interpreter.allocate_tensors()
        print('READY', flush=True)
        time.sleep(60)
        return {}
    if action == 'api':
        public = ['__init__', 'allocate_tensors', 'get_input_details', 'get_output_details', 'set_tensor', 'invoke', 'get_tensor', '__del__']
        signatures = {name: str(inspect.signature(getattr(Interpreter, name))) for name in public}
        signatures['load_delegate'] = str(inspect.signature(load_delegate))
        interpreter = Interpreter(model_path=str(BUNDLED), num_threads=4)
        interpreter.allocate_tensors()
        inputs, outputs = interpreter.get_input_details(), interpreter.get_output_details()
        namespace, hashes = validation_functions()
        quantization = []
        for detail in [inputs[0], outputs[0]]:
            result = namespace['_quantization'](detail)
            quantization.append(dict(quantization_types=[type(x).__module__+'.'+type(x).__name__ for x in detail['quantization']],
                                     scales_dtype=str(detail['quantization_parameters']['scales'].dtype),
                                     zero_points_dtype=str(detail['quantization_parameters']['zero_points'].dtype),
                                     actual_wamf_validation='accepted', returned_types=[type(x).__name__ for x in result]))
        tensor = prepare_inputs()[0][1]
        interpreter.set_tensor(inputs[0]['index'], tensor)
        interpreter.invoke()
        raw = interpreter.get_tensor(outputs[0]['index'])
        errors = {}
        for name, operation in [('wrong_input_dtype', lambda: interpreter.set_tensor(inputs[0]['index'], tensor.astype(np.float32))),
                                ('wrong_input_shape', lambda: interpreter.set_tensor(inputs[0]['index'], np.zeros((1, 1), dtype=np.uint8))),
                                ('invalid_tensor_index', lambda: interpreter.get_tensor(-1))]:
            try:
                operation()
            except Exception as exc:
                errors[name] = dict(exception=type(exc).__name__, message=str(exc))
            else:
                errors[name] = dict(exception=None)
        # Private operation listing is diagnostic only; it does not alter execution.
        operations = interpreter._get_ops_details()
        op_names = [row['op_name'] for row in operations]
        mapped = sorted({line.split()[-1].rsplit('/', 1)[-1] for line in Path('/proc/self/maps').read_text().splitlines() if '.so' in line and len(line.split()) >= 6})
        reference = weakref.ref(interpreter)
        del interpreter
        gc.collect()
        return dict(signatures=signatures, input=encode(inputs), output=encode(outputs), quantization=quantization,
                    source_sha256=hashes, invalid_tensor_errors=errors,
                    op_names=op_names, delegated_nodes=op_names.count('DELEGATE'),
                    raw_sha256=hashlib.sha256(raw.tobytes()).hexdigest(), native_mapped_libraries=mapped,
                    interpreter_collected=reference() is None, memory_after_destruction=current_memory(),
                    load_delegate_available=callable(load_delegate), accelerator_delegate_loaded=False)
    if action == 'stability':
        tensors = prepare_inputs()
        control = json.loads((RESULTS / 's3d2a4-candidate-c-corpus.json').read_text())
        expected = {r['fixture']: r['raw_output_sha256'] for r in control['results']}
        memory = []
        construction_times = []
        allocation_times = []
        for index in range(30):
            before = time.perf_counter_ns()
            interpreter = Interpreter(model_path=str(BUNDLED), num_threads=4)
            constructed = time.perf_counter_ns()
            interpreter.allocate_tensors()
            allocated = time.perf_counter_ns()
            detail = interpreter.get_input_details()[0]
            output = interpreter.get_output_details()[0]
            name, tensor = tensors[index % len(tensors)]
            interpreter.set_tensor(detail['index'], tensor)
            interpreter.invoke()
            assert hashlib.sha256(interpreter.get_tensor(output['index']).tobytes()).hexdigest() == expected[name]
            reference = weakref.ref(interpreter)
            del interpreter
            gc.collect()
            assert reference() is None
            construction_times.append((constructed-before)/1e6)
            allocation_times.append((allocated-constructed)/1e6)
            memory.append(dict(iteration=index, **current_memory()))
        interpreter = Interpreter(model_path=str(BUNDLED), num_threads=4)
        interpreter.allocate_tensors()
        inp, out = interpreter.get_input_details()[0], interpreter.get_output_details()[0]
        start = time.perf_counter()
        checkpoints = []
        invocations = 0
        # Fixed bounded workload, same number and order of inputs in each environment.
        for index in range(4500):
            name, tensor = tensors[index % len(tensors)]
            interpreter.set_tensor(inp['index'], tensor)
            interpreter.invoke()
            observed = interpreter.get_tensor(out['index'])
            assert hashlib.sha256(observed.tobytes()).hexdigest() == expected[name], (index, name)
            invocations += 1
            if (index + 1) % 450 == 0:
                checkpoints.append(dict(invocations=invocations, elapsed_s=time.perf_counter()-start, **current_memory()))
        duration = time.perf_counter()-start
        reference = weakref.ref(interpreter)
        del interpreter
        gc.collect()
        assert reference() is None
        return dict(construction_destruction_cycles=30, all_wrappers_collected=True, memory_after_each_destruction=memory,
                    construction_ms=construction_times, allocation_ms=allocation_times,
                    sustained_invocations=invocations, sustained_duration_s=duration, corpus_images=len(tensors),
                    all_outputs_equal_control=True, memory_checkpoints=checkpoints, after_final_destruction=current_memory(),
                    limitation='Short bounded test; allocator retention/peak RSS cannot prove absence of native leaks')
    raise ValueError(action)


def bounded(python, job, label, timeout=45, expect_timeout=False):
    env = dict(PATH=os.defpath, LANG='C.UTF-8', TMPDIR=str(LOCAL / 'tmp'), PYTHONDONTWRITEBYTECODE='1',
               OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='4')
    process = subprocess.Popen([str(python), '-B', str(Path(__file__).resolve()), '--worker'], env=env, cwd=ROOT,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    timed_out = False
    try:
        out, err = process.communicate(json.dumps(dict(job, parent_pid=os.getpid())), timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(process.pid, signal.SIGKILL)
        out, err = process.communicate(timeout=5)
    except BaseException:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate(timeout=5)
        raise
    directory = EVIDENCE / 'native'
    directory.mkdir(exist_ok=True)
    for suffix, content in [('stdout', out), ('stderr', err)]:
        path = directory / (label + '.' + suffix)
        assert not path.exists()
        path.write_text(content)
    from sys import path as module_path
    module_path.insert(0, str(ROOT / 'runtime-lab'))
    from runtime_probes import group_members
    remaining = group_members(process.pid)
    assert not remaining, (label, remaining)
    result = None
    if process.returncode == 0:
        result = json.loads(out)
    assert timed_out == expect_timeout, (label, timed_out)
    return dict(exitcode=process.returncode, timed_out=timed_out, reaped=process.poll() is not None,
                owned_group_empty=True, ready_before_timeout='READY' in out, result=result)


def controller(mode):
    output = ROOT / f'runtime-lab/reports/s3d2a4-{mode}.json'
    assert not output.exists()
    interpreters = {name: LOCAL / f'venvs/candidate-{name}-py314/bin/python' for name in ['c', 'd']}
    report = {}
    if mode == 'failures':
        made = bounded(interpreters['d'], dict(action='make-artifacts'), 'make-artifacts')
        assert made['exitcode'] == 0
        report['artifacts'] = made['result']
    if mode == 'aiy':
        fixtures = [dict(id=f['id'], file=str(LOCAL / 'fixtures' / (f['id'] + '.png'))) for f in json.loads((ROOT / 'inference-lab/fixtures.json').read_text())['fixtures']]
        fixtures += json.loads((ROOT / 'inference-lab/corpus-s3d2a2.json').read_text())['fixtures']
        runs = []
        for iteration, name in enumerate(['c', 'd', 'd', 'c']):
            records = []
            for fixture in fixtures:
                job = dict(action='aiy', fixture=str(ROOT / fixture['file']), litert_version='2.3.0' if name == 'c' else '2.4.1')
                observed = bounded(interpreters[name], job, f'aiy-{iteration}-{name}-{fixture["id"]}')
                assert observed['exitcode'] == 0
                records.append(observed['result'])
            target = RESULTS / f's3d2a4-aiy-{iteration}-{name}.json'
            assert not target.exists()
            target.write_text(json.dumps(dict(results=records), indent=2) + '\n')
            runs.append(dict(environment=name, path=str(target.relative_to(ROOT)), results=records))
            print('AIY corpus completed', iteration, name, flush=True)
        comparisons = [dict(run=index, fields=exact(runs[0], run)) for index, run in enumerate(runs)]
        report = dict(model_sha256=AIY_SHA, comparisons=comparisons,
                      all_exact=all(all(all(fields.values()) for fields in run['fields'].values()) for run in comparisons),
                      corpus=[dict(fixture=r['fixture'], top=r['top_five_unfiltered'][0], decisions=r['threshold_decisions']) for r in runs[1]['results']])
    else:
        for name, python in interpreters.items():
            if mode == 'api':
                report[name] = bounded(python, dict(action='api'), name + '-api')
            elif mode == 'failures':
                cases = ['missing', 'empty', 'truncated8', 'truncated1024', 'invalid', 'float-identity', 'no-model',
                         'both-model-sources', 'threads-zero', 'threads-negative', 'threads-string', 'threads-float', 'threads-bool', 'unknown-keyword']
                report[name] = {case: bounded(python, dict(action='failure', case=case), name+'-'+case) for case in cases}
                report[name]['timeout'] = bounded(python, dict(action='timeout'), name+'-timeout', timeout=2, expect_timeout=True)
            elif mode == 'stability':
                report[name] = bounded(python, dict(action='stability'), name+'-stability', timeout=180)
            print('Completed', mode, name, flush=True)
    output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--mode', choices=['api', 'failures', 'aiy', 'stability'])
    args = parser.parse_args()
    if args.worker:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        job = json.load(sys.stdin)
        import ctypes
        assert os.getppid() == job['parent_pid']
        assert ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) == 0
        assert os.getppid() == job['parent_pid']
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            answer = worker(job)
        # AIY retains the exact existing corpus record schema.
        if job['action'] != 'aiy':
            answer['warnings'] = [dict(category=w.category.__name__, message=str(w.message)) for w in caught]
        print(json.dumps(answer, allow_nan=False))
    else:
        controller(args.mode)
