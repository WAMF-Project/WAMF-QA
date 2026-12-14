"""Standalone Kingfisher CPU contract, with parent-owned native process bounds.

No WAMF imports. Worker mode communicates only JSON. All generated files stay in QA.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import statistics
import subprocess
import sys
import time
import zipfile
import resource
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
MODEL_SHA256 = '95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093'
BACKGROUND = 964


@dataclass(frozen=True)
class Category:
    index: int
    score: float
    display_name: str
    category_name: str


def sha(data):
    return hashlib.sha256(data).hexdigest()


def owned(path):
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(ROOT):
        raise ValueError('Experimental paths must be inside WAMF-QA')
    return resolved


def worker():
    job = json.load(sys.stdin)
    # On Linux, terminate native work if the controller itself disappears.
    parent = int(job['parent_pid'])
    if os.getppid() != parent:
        raise RuntimeError('Controller disappeared')
    if sys.platform == 'linux':
        import ctypes
        if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
            raise OSError('Could not install parent-death signal')
        if os.getppid() != parent:
            raise RuntimeError('Controller disappeared')
    from PIL import Image
    if job['action'] == 'fixtures':
        directory = owned(job['directory'])
        directory.mkdir(exist_ok=True)
        definitions = json.loads((ROOT / 'inference-lab/fixtures.json').read_text())
        for fixture in definitions['fixtures']:
            width, height = fixture['size']
            def pixel(x, y):
                pattern = fixture['pattern']
                if pattern == 'black': return (0, 0, 0)
                if pattern == 'white': return (255, 255, 255)
                if pattern == 'gradient': return (x % 256, y % 256, (x + y) % 256)
                if pattern == 'gray': return (x * 7 + y * 11) % 256
                if pattern == 'rgba': return (x % 256, y % 256, (x + y) % 256, (3 * x + y) % 256)
                return (255, 16, 128) if (x // 8 + y // 8) % 2 else (8, 240, 32)
            image = Image.new(fixture['mode'], (width, height))
            image.putdata([pixel(x, y) for y in range(height) for x in range(width)])
            image.save(directory / (fixture['id'] + '.png'), format='PNG')
            image.close()
        return {'generated': len(definitions['fixtures'])}

    import numpy as np
    import importlib.metadata as metadata
    from ai_edge_litert.interpreter import Interpreter
    assert sys.version.split()[0] == job.get('python_version', '3.12.3')
    assert np.__version__ == job.get('numpy_version', '1.26.4')
    assert metadata.version('ai-edge-litert') == job.get('litert_version', '2.3.0')
    model = owned(job['model'])
    model_bytes = model.read_bytes()
    assert sha(model_bytes) == MODEL_SHA256
    with zipfile.ZipFile(model) as archive:
        label_bytes = {name: archive.read(name) for name in ('probability-labels-en.txt', 'probability-labels.txt')}
    display, category = [label_bytes[name].decode('utf-8').splitlines() for name in label_bytes]
    assert len(display) == len(category) == 965
    assert display[BACKGROUND] == 'None' and category[BACKGROUND] == '__background__'
    start = time.perf_counter_ns()
    interpreter = Interpreter(model_path=str(model), num_threads=4)
    constructed = time.perf_counter_ns()
    interpreter.allocate_tensors()
    allocated = time.perf_counter_ns()
    allocation_ms = (time.perf_counter_ns() - start) / 1e6
    inputs, outputs = interpreter.get_input_details(), interpreter.get_output_details()
    assert len(inputs) == len(outputs) == 1
    input_detail, output_detail = inputs[0], outputs[0]
    assert input_detail['dtype'] == output_detail['dtype'] == np.uint8
    assert tuple(input_detail['shape']) == (1, 224, 224, 3)
    assert tuple(output_detail['shape']) == (1, 965)
    assert tuple(input_detail['quantization']) == (0.0078125, 128)
    assert tuple(output_detail['quantization']) == (0.00390625, 0)
    fixture_path = owned(job['fixture'])
    preprocess_start = time.perf_counter_ns()
    with Image.open(fixture_path) as image:
        original_mode, original_size = image.mode, list(image.size)
        with image.convert('RGB') as rgb, rgb.resize((224, 224)) as resized:
            pixels = np.ascontiguousarray(np.array(resized, dtype=np.uint8))
    tensor = np.ascontiguousarray(pixels[np.newaxis, ...])
    preprocessing_ms = (time.perf_counter_ns() - preprocess_start) / 1e6
    assert tensor.shape == (1, 224, 224, 3) and tensor.flags.c_contiguous
    times, raw = [], None
    performance = []
    load_before = list(os.getloadavg())
    for iteration in range(19):
        end_to_end_start = time.perf_counter_ns()
        with Image.open(fixture_path) as image:
            with image.convert('RGB') as rgb, rgb.resize((224, 224)) as resized:
                pixels = np.ascontiguousarray(np.array(resized, dtype=np.uint8))
        tensor = np.ascontiguousarray(pixels[np.newaxis, ...])
        preprocess_end = time.perf_counter_ns()
        interpreter.set_tensor(input_detail['index'], tensor)
        begin = time.perf_counter_ns()
        interpreter.invoke()
        duration = (time.perf_counter_ns() - begin) / 1e6
        observed = interpreter.get_tensor(output_detail['index'])
        post_begin = time.perf_counter_ns()
        # Execute the actual arithmetic/selection on every timed classification.
        timing_scale, timing_zero = output_detail['quantization']
        timing_scores = (observed.reshape(-1).astype(np.float32) - timing_zero) * timing_scale
        timing_order = np.argsort(-timing_scores, kind='stable')
        timing_categories = [Category(index=int(i), score=float(timing_scores[i]),
                                      display_name=display[i], category_name=category[i])
                             for i in timing_order if timing_scores[i] >= 0.05][:5]
        if timing_categories:
            winner = timing_categories[0]
            _accepted = winner.index != BACKGROUND and winner.score > 0.7
        classification_end = time.perf_counter_ns()
        assert observed.shape == (1, 965) and observed.dtype == np.uint8
        if raw is None:
            raw = observed.copy()
            first_ms = duration
        else:
            assert np.array_equal(raw, observed), 'Repeated inference output changed'
        if iteration >= 4:
            times.append(duration)
            performance.append(dict(preprocessing_ms=(preprocess_end - end_to_end_start) / 1e6,
                                    invoke_ms=duration, postprocessing_ms=(classification_end - post_begin) / 1e6,
                                    end_to_end_ms=(classification_end - end_to_end_start) / 1e6))
    scale, zero = output_detail['quantization']
    scores = (raw.reshape(-1).astype(np.float32) - zero) * scale
    assert np.isfinite(scores).all() and (scores >= 0).all() and (scores <= 1).all()
    order = np.argsort(-scores, kind='stable')
    def row(index):
        return dict(index=int(index), score=float(scores[index]), display_name=display[index],
                    category_name=category[index], background=int(index) == BACKGROUND)
    filtered = [row(i) for i in order if scores[i] >= 0.05][:5]
    top = filtered[0] if filtered else None
    decisions = {}
    for threshold in (0.05, 0.5, 0.7, 0.9):
        reason = ('no_usable_classification' if top is None else 'background' if top['background'] else
                  'below_threshold' if top['score'] <= threshold else 'classified')
        decisions[str(threshold)] = dict(classified=reason == 'classified', reason=reason)
    def detail(value):
        params = value['quantization_parameters']
        return dict(index=int(value['index']), shape=value['shape'].tolist(), dtype=np.dtype(value['dtype']).name,
                    quantization=list(value['quantization']), scales=params['scales'].tolist(),
                    zero_points=params['zero_points'].tolist(), quantized_dimension=int(params['quantized_dimension']))
    return dict(fixture=fixture_path.stem, fixture_sha256=sha(fixture_path.read_bytes()),
                original_mode=original_mode, original_size=original_size,
                input_tensor_sha256=sha(tensor.tobytes()), input=detail(input_detail), output=detail(output_detail),
                model_sha256=sha(model_bytes), labels={n: dict(sha256=sha(b), count=965) for n, b in label_bytes.items()},
                raw_output=raw.tolist(), raw_output_sha256=sha(raw.tobytes()),
                confidence_dtype=str(scores.dtype), confidence_values=scores.tolist(), ranking=order.tolist(),
                top_five_unfiltered=[row(i) for i in order[:5]], categories=filtered,
                threshold_decisions=decisions, interpreter_threads=4,
                environment=dict(python=sys.version.split()[0], numpy=np.__version__, litert=metadata.version('ai-edge-litert')),
                performance=dict(samples=performance, peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                 current_rss_kib=int(next(l.split()[1] for l in Path('/proc/self/status').read_text().splitlines() if l.startswith('VmRSS:'))),
                                 load_before=load_before, load_after=list(os.getloadavg()), cpu_count=os.cpu_count(),
                                 affinity_cpus=len(os.sched_getaffinity(0)), quantization_parameter_types=[type(scale).__name__, type(zero).__name__]),
                timing_ms=dict(construction=(constructed - start) / 1e6, tensor_allocation=(allocated - constructed) / 1e6, allocation=allocation_ms, preprocessing=preprocessing_ms, first_invoke=first_ms,
                               warmup_invocations=4, measured_invocations=15, samples=times,
                               median=statistics.median(times), minimum=min(times), maximum=max(times)),
                wamf_modules_imported=[n for n in sys.modules if n in ('speciesid', 'webui') or n.startswith('app.')])


def bounded(python, job, timeout=45):
    env = dict(PATH=os.defpath, LANG='C.UTF-8', TMPDIR=str(LOCAL / 'tmp'),
               PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='1')
    process = subprocess.Popen([str(python), '-B', str(Path(__file__).resolve()), '--worker'],
                               cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        out, err = process.communicate(json.dumps(dict(job, parent_pid=os.getpid())), timeout=timeout)
    except BaseException:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise
    evidence = owned(LOCAL / 'evidence' / job.get('evidence_scope', 'controller-checks'))
    evidence.mkdir(exist_ok=True)
    log = evidence / f"inference-{job.get('fixture_id', job['action'])}.stderr"
    if log.exists():
        raise FileExistsError('Preserve previous inference logs; choose a new evidence scope')
    log.write_text(err)
    if process.returncode:
        raise RuntimeError(f'Native worker exited {process.returncode}; inspect private stderr')
    return json.loads(out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--python', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--numpy-version', choices=['1.26.4', '2.5.5'], default='1.26.4')
    parser.add_argument('--python-version', choices=['3.12.3', '3.13.18', '3.14.11'], default='3.12.3')
    parser.add_argument('--litert-version', choices=['2.3.0', '2.4.1'], default='2.3.0')
    parser.add_argument('--corpus', type=Path)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(), allow_nan=False))
        return
    output = owned(args.output or ROOT / 'inference-lab/results/baseline-cpu-py312.json')
    if output.exists():
        raise FileExistsError('Preserve existing evidence; select a new --output path')
    # Validate the environment location without resolving its interpreter symlink.
    python = args.python.absolute() if args.python else LOCAL / 'venvs/baseline-py312/bin/python'
    if not python.parent.resolve().is_relative_to(LOCAL.resolve()):
        raise ValueError('Use a QA-owned virtual environment')
    models = LOCAL / 'models'
    models.mkdir(exist_ok=True)
    source = Path('/home/ian/WAMF-DEV/model.tflite')
    model = models / 'bundled-1.tflite'
    content = source.read_bytes()
    assert sha(content) == MODEL_SHA256
    if model.exists():
        assert sha(model.read_bytes()) == MODEL_SHA256
    else:
        model.write_bytes(content)
    fixtures = LOCAL / 'fixtures'
    definitions = json.loads((ROOT / 'inference-lab/fixtures.json').read_text())
    if not all((fixtures / (f['id'] + '.png')).exists() for f in definitions['fixtures']):
        bounded(python, dict(action='fixtures', directory=str(fixtures), evidence_scope=output.stem))
    for fixture in definitions['fixtures']:
        fixture['file'] = str(fixtures / (fixture['id'] + '.png'))
    if args.corpus:
        definitions['fixtures'].extend(json.loads(owned(args.corpus).read_text())['fixtures'])
    results = []
    for fixture in definitions['fixtures']:
        name = fixture['id']
        result = bounded(python, dict(action='infer', fixture_id=name, model=str(model),
                                     fixture=str(owned(fixture['file'])), numpy_version=args.numpy_version,
                                     python_version=args.python_version, litert_version=args.litert_version, evidence_scope=output.stem))
        assert not result['wamf_modules_imported']
        results.append(result)
    gradient = next(r for r in results if r['fixture'] == 'kingfisher-gradient')
    gradient_matches_reference = bool(gradient['categories'] and gradient['categories'][0]['index'] == BACKGROUND and gradient['categories'][0]['score'] == 0.92578125)
    if args.litert_version == '2.3.0':
        assert gradient_matches_reference
    report = dict(schema=1, scope='CPU synthetic baseline; no accuracy measurement',
                  environment=dict(python=args.python_version, numpy=args.numpy_version, litert=args.litert_version, pillow='13.0.0'),
                  gradient_matches_reference=gradient_matches_reference,
                  contract=dict(background_index=BACKGROUND, prefilter=0.05, maximum_results=5,
                                threshold_comparison='strictly greater than', num_threads=4,
                                preprocessing='Pillow convert RGB, direct resize with default resampling, raw uint8'),
                  results=results)
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print('Recorded', len(results), 'fixtures; 19 identical native invocations each; regression fixture matched.')


if __name__ == '__main__':
    main()
