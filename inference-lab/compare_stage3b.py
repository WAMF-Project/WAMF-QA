"""S3D.2a.3b: independent B/B1 and B1/C exact comparisons and paired timing."""
import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys

from compare_candidate_a import exact, percentile, cpu

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
RESULTS = ROOT / 'inference-lab/results'
EVIDENCE = LOCAL / 'evidence/s3d2a3b'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pair', choices=['b-b1', 'b1-c'], required=True)
    args = parser.parse_args()
    left, right = [('candidate-b', 'candidate-b1'), ('candidate-b1', 'candidate-c')][args.pair == 'b1-c']
    config = {'candidate-b': ('3.13.18', 'candidate-b-py313'),
              'candidate-b1': ('3.13.18', 'candidate-b1-py313'),
              'candidate-c': ('3.14.11', 'candidate-c-py314')}
    evidence = EVIDENCE / args.pair
    evidence.mkdir(exist_ok=False)
    target = RESULTS / f's3d2a3b-{args.pair}-comparison.json'
    if target.exists():
        raise FileExistsError('Preserve completed comparison evidence; choose a new run scope')
    runs = []
    for index, name in enumerate([left, right, right, left, left, right]):
        output = (RESULTS / f's3d2a3b-{args.pair}-{name}-corpus.json' if index < 2 else evidence / f'benchmark-{index}-{name}.json')
        if output.exists():
            raise FileExistsError('Fresh paired measurements require fresh output paths')
        version, venv = config[name]
        command = [sys.executable, '-B', str(ROOT / 'inference-lab/cpu_baseline.py'),
                   '--python', str(LOCAL / 'venvs' / venv / 'bin/python'), '--numpy-version', '2.5.5',
                   '--python-version', version, '--corpus', str(ROOT / 'inference-lab/corpus-s3d2a2.json'),
                   '--output', str(output)]
        before = cpu()
        subprocess.run(command, check=True, timeout=300)
        after = cpu()
        report = json.loads(output.read_text())
        busy = (1 - (after[1] - before[1]) / (after[0] - before[0])) * 100
        runs.append(dict(index=index, environment=name, output=str(output.relative_to(ROOT)),
                         cpu_busy_percent=busy, report=report))
        print('Completed paired run', index, name, flush=True)
    control = json.loads((RESULTS / ('s3d2a3a-candidate-b-corpus.json' if left == 'candidate-b' else 's3d2a3b-b-b1-candidate-b1-corpus.json')).read_text())
    original = json.loads((RESULTS / 's3d2a2-baseline-corpus-v2.json').read_text())
    original_synthetic = json.loads((RESULTS / 'baseline-cpu-py312.json').read_text())
    comparisons = [dict(run=r['index'], environment=r['environment'], against_control=exact(control, r['report']),
                        against_original_baseline=exact(original, r['report'])) for r in runs]
    synthetic = exact(original_synthetic, dict(runs[1]['report'], results=runs[1]['report']['results'][:6]))
    all_exact = all(all(all(fields.values()) for fields in run[key].values())
                    for run in comparisons for key in ['against_control', 'against_original_baseline'])
    all_exact = all_exact and all(all(fields.values()) for fields in synthetic.values())
    metrics = ['invoke_ms', 'preprocessing_ms', 'postprocessing_ms', 'end_to_end_ms']
    summary = {}
    for name in [left, right]:
        selected = [r for r in runs if r['environment'] == name]
        records = [x for r in selected for x in r['report']['results']]
        samples = {metric: [sample[metric] for record in records for sample in record['performance']['samples']]
                   for metric in metrics}
        per_run = [{metric: statistics.median([s[metric] for x in r['report']['results'] for s in x['performance']['samples']])
                    for metric in metrics} for r in selected]
        summary[name] = dict(metrics={k: dict(median=statistics.median(v), p95=percentile(v, .95), count=len(v))
                                     for k, v in samples.items()}, per_run_medians=per_run,
                             peak_rss_kib=dict(median=statistics.median(x['performance']['peak_rss_kib'] for x in records),
                                               maximum=max(x['performance']['peak_rss_kib'] for x in records)),
                             current_rss_kib=dict(median=statistics.median(x['performance']['current_rss_kib'] for x in records)),
                             per_fixture={x['fixture']: {metric: statistics.median([s[metric] for r in selected
                                          for f in r['report']['results'] if f['fixture'] == x['fixture']
                                          for s in f['performance']['samples']]) for metric in metrics}
                                          for x in runs[0]['report']['results']})
    cpu_model = next(line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                     if line.startswith('model name'))
    result = dict(schema=1, all_exact=all_exact, exact_comparisons=comparisons, preserved_synthetic=synthetic,
                  benchmark=dict(order=[r['environment'] for r in runs], percentile_method='nearest rank',
                                 cpu_model=cpu_model, kernel=platform.release(), affinity_cpus=len(os.sched_getaffinity(0)),
                                 run_cpu_busy_percent=[r['cpu_busy_percent'] for r in runs],
                                 load_samples=[x['performance']['load_before'] for r in runs for x in r['report']['results']],
                                 summary=summary),
                  attribution='Observed complete environment/build difference, not isolated proof of a Python-language speedup',
                  corpus=[dict(fixture=x['fixture'], top=x['top_five_unfiltered'][0], decision=x['threshold_decisions']['0.7'])
                          for x in runs[1]['report']['results'][6:]])
    target.write_text(json.dumps(result, indent=2) + '\n')
    print('Exact classification equality:', all_exact, '; six independent runs summarized.')


if __name__ == '__main__':
    main()
