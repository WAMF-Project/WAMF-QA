"""Run paired environments serially and compare exact outputs and timings."""
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
RESULTS = ROOT / 'inference-lab/results'
EVIDENCE = LOCAL / 'evidence/s3d2a2'

FIELDS = ['fixture_sha256', 'input_tensor_sha256', 'input', 'output', 'model_sha256', 'labels',
          'raw_output', 'raw_output_sha256', 'confidence_dtype', 'confidence_values', 'ranking',
          'top_five_unfiltered', 'categories', 'threshold_decisions', 'interpreter_threads']


def exact(left, right):
    assert len(left['results']) == len(right['results'])
    assert [x['fixture'] for x in left['results']] == [x['fixture'] for x in right['results']]
    return {x['fixture']: {key: x[key] == y[key] for key in FIELDS}
            for x, y in zip(left['results'], right['results'])}


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


def cpu():
    fields = Path('/proc/stat').read_text().splitlines()[0].split()[1:9]
    numbers = list(map(int, fields))
    return sum(numbers), numbers[3] + numbers[4]


def main():
    runs = []
    for index, name in enumerate(['baseline', 'candidate', 'candidate', 'baseline', 'baseline', 'candidate']):
        if index == 0:
            output = RESULTS / 's3d2a2-baseline-corpus-v2.json'
        elif index == 1:
            output = RESULTS / 's3d2a2-candidate-a-corpus-v2.json'
        else:
            output = EVIDENCE / f'benchmark-v2-{index}-{name}.json'
        version = '1.26.4' if name == 'baseline' else '2.5.5'
        venv = 'baseline-py312' if name == 'baseline' else 'candidate-a-py312'
        command = [sys.executable, '-B', str(ROOT / 'inference-lab/cpu_baseline.py'),
                   '--python', str(LOCAL / 'venvs' / venv / 'bin/python'), '--numpy-version', version,
                   '--corpus', str(ROOT / 'inference-lab/corpus-s3d2a2.json'), '--output', str(output)]
        before = cpu()
        if not output.exists():
            subprocess.run(command, check=True, timeout=300)
        after = cpu()
        report = json.loads(output.read_text())
        busy = (1 - (after[1] - before[1]) / (after[0] - before[0])) * 100 if after[0] != before[0] else None
        runs.append(dict(index=index, environment=name, output=str(output.relative_to(ROOT)),
                         cpu_busy_percent=busy, report=report))
        print('Completed serial run', index, name, flush=True)
    baseline = runs[0]['report']
    preserved = json.loads((RESULTS / 'baseline-cpu-py312.json').read_text())
    synthetic = dict(baseline, results=baseline['results'][:6])
    preserved_comparison = exact(preserved, synthetic)
    comparisons = [dict(run=r['index'], environment=r['environment'], fields=exact(baseline, r['report'])) for r in runs]
    assert all(all(all(row.values()) for row in run['fields'].values()) for run in comparisons)
    assert all(all(row.values()) for row in preserved_comparison.values())
    summary = {}
    metrics = ['invoke_ms', 'preprocessing_ms', 'postprocessing_ms', 'end_to_end_ms']
    for name in ['baseline', 'candidate']:
        selected = [r for r in runs if r['environment'] == name]
        records = [x for r in selected for x in r['report']['results']]
        values = {metric: [s[metric] for x in records for s in x['performance']['samples']] for metric in metrics}
        per_run = [{metric: statistics.median([s[metric] for x in r['report']['results'] for s in x['performance']['samples']])
                    for metric in metrics} for r in selected]
        summary[name] = dict(metrics={k: dict(median=statistics.median(v), p95=percentile(v, .95), count=len(v))
                                             for k, v in values.items()}, per_run_medians=per_run,
                             peak_rss_kib=dict(median=statistics.median(x['performance']['peak_rss_kib'] for x in records),
                                               maximum=max(x['performance']['peak_rss_kib'] for x in records)),
                             current_rss_kib=dict(median=statistics.median(x['performance']['current_rss_kib'] for x in records)),
                             per_fixture={x['fixture']: {metric: statistics.median([s[metric] for r in selected for f in r['report']['results']
                                               if f['fixture'] == x['fixture'] for s in f['performance']['samples']]) for metric in metrics}
                                          for x in baseline['results']})
    cpu_model = next((line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                      if line.startswith('model name')), 'unknown')
    result = dict(schema=1, exact_comparisons=comparisons, preserved_synthetic=preserved_comparison,
                  comparison_method='Exact integer/float JSON equality and tensor-byte SHA-256, no tolerance or rounding',
                  benchmark=dict(order=[r['environment'] for r in runs], percentile_method='nearest rank',
                                 cpu_model=cpu_model, kernel=platform.release(), affinity_cpus=len(os.sched_getaffinity(0)),
                                 run_cpu_busy_percent=[r['cpu_busy_percent'] for r in runs],
                                 load_samples=[x['performance']['load_before'] for r in runs for x in r['report']['results']],
                                 summary=summary),
                  corpus=[dict(fixture=x['fixture'], top=x['top_five_unfiltered'][0], decision=x['threshold_decisions']['0.7'])
                          for x in baseline['results'][6:]])
    (RESULTS / 'candidate-a-comparison.json').write_text(json.dumps(result, indent=2) + '\n')
    print('Exact equality across all six runs and the preserved synthetic baseline; performance summarized.')


if __name__ == '__main__':
    main()
