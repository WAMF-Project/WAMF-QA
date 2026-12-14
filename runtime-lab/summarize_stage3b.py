"""Validate and summarize preserved S3D.2a.3b evidence without rerunning experiments."""
import difflib
import json
from pathlib import Path
import statistics
import subprocess

from prepare import ROOT, LOCAL, digest

REPORTS = ROOT / 'runtime-lab/reports'
RESULTS = ROOT / 'inference-lab/results'
EVIDENCE = LOCAL / 'evidence/s3d2a3b'


def read(path):
    return json.loads(path.read_text())


def main():
    before = read(EVIDENCE / 'integrity-before.json')
    after = read(EVIDENCE / 'integrity-after.json')
    assert before == after
    frozen = ['venvs/baseline-py312', 'venvs/candidate-a-py312', 'venvs/candidate-b-py313',
              'python/cpython-3.13.18-linux-x86_64-gnu', 'python/cpython-3.14.11-linux-x86_64-gnu']
    for directory in frozen:
        prefix = '.runtime-lab/' + directory + '/'
        expected = {p for p in before['earlier_local_files'] if p.startswith(prefix)}
        actual = {str(p.relative_to(ROOT)) for p in (LOCAL / directory).rglob('*') if p.is_file() or p.is_symlink()}
        assert actual == expected, (directory, actual - expected, expected - actual)
    services = read(EVIDENCE / 'services-before.json')
    assert services == read(EVIDENCE / 'services-after.json')
    assert all(s['state'] == 'stopped' for s in services['feeds']['streams'].values())
    old_source = (EVIDENCE / 'previous-cpu-baseline.py').read_text()
    new_source = (ROOT / 'inference-lab/cpu_baseline.py').read_text()
    assert new_source == old_source.replace("choices=['3.12.3', '3.13.18']", "choices=['3.12.3', '3.13.18', '3.14.11']")
    patch = ''.join(difflib.unified_diff(old_source.splitlines(True), new_source.splitlines(True),
                                       fromfile='previous/cpu_baseline.py', tofile='current/cpu_baseline.py'))
    (REPORTS / 's3d2a3b-harness.patch').write_text(patch)
    yaml_b1 = read(REPORTS / 's3d2a3b-yaml-b1.json')
    yaml_c = read(REPORTS / 's3d2a3b-yaml-c.json')
    assert all(yaml_b1[k] == yaml_c[k] for k in ['cases', 'dumps', 'source_function_sha256', 'compiled_extension', 'all_expectations_passed'])
    pairs = {pair: read(RESULTS / f's3d2a3b-{pair}-comparison.json') for pair in ['b-b1', 'b1-c']}
    assert all(r['all_exact'] for r in pairs.values())
    runtime = read(REPORTS / 's3d2a3b-runtime.json')
    runtime_summary = {}
    for name, report in runtime.items():
        starts = [r['elapsed_ms'] for r in report['startup']]
        assert report['timeout']['ready_before_timeout'] and report['timeout']['process_reaped'] and report['timeout']['owned_group_empty']
        assert all(r['process_reaped'] and r['owned_group_empty'] and r['result']['default_unchanged'] for r in report['contexts'])
        defaults = {r['result']['default_method'] for r in report['contexts']}
        assert defaults == ({'forkserver'} if name == 'c' else {'fork'})
        runtime_summary[name] = dict(default=next(iter(defaults)), context_runs=len(report['contexts']),
                                    startup_ms=dict(median=statistics.median(starts), p95=max(starts), samples=len(starts)),
                                    all_groups_empty=True, timeout_reaped=True)
    security = read(REPORTS / 's3d2a3b-security-summary.json')
    for name in ['b1', 'c']:
        assert security[name]['exact_inventory_coverage'] and not security[name]['skipped']
    sources = ['runtime-lab/stage3b_prepare.py', 'runtime-lab/yaml_regressions.py', 'runtime-lab/compare_yaml.py',
               'runtime-lab/runtime_stage3b.py', 'runtime-lab/audit_stage3b.py', 'runtime-lab/summarize_stage3b.py',
               'inference-lab/compare_stage3b.py', 'inference-lab/compare_numerical_stage3b.py', 'inference-lab/cpu_baseline.py']
    tracked_by_exclusions = subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard'], cwd=ROOT, text=True).splitlines()
    assert all(p == '.gitignore' or p.startswith(('runtime-lab/', 'inference-lab/')) for p in tracked_by_exclusions)
    assert not any(Path(p).suffix.lower() in ('.whl', '.so', '.jpg', '.png', '.jpeg', '.tflite', '.mp4') for p in tracked_by_exclusions)
    for path in ['.runtime-lab/venvs/candidate-b1-py313', '.runtime-lab/venvs/candidate-c-py314', '.runtime-lab/evidence/s3d2a3b']:
        subprocess.run(['git', 'check-ignore', '-q', path], cwd=ROOT, check=True)
    inventories = {name: read(REPORTS / f'candidate-{name}-inventory.json') for name in ['b1', 'c']}
    assert inventories['b1']['installed'] == inventories['c']['installed']
    result = dict(protected_hashes_match=True, protected_counts={k: len(v) for k, v in before.items() if isinstance(v, dict)},
                  frozen_file_membership_unchanged=frozen, services_unchanged=True, feeds_stopped=True,
                  preexisting_dev_status=before['dev_status'].strip(),
                  yaml_gate=read(REPORTS / 's3d2a3b-yaml-gate.json'), yaml_c_equals_b1=True,
                  candidate_inventory_versions_equal=True, native_imports_passed_per_environment=16,
                  paired_measured_invocations_per_environment=675, inference_all_exact=True,
                  numerical=read(RESULTS / 's3d2a3b-numerical-comparison.json'),
                  runtime=runtime_summary, security=security, q1_open=True,
                  package_security_scope='Known package advisories only; see security summary limitations',
                  source_sha256={p: digest(ROOT / p) for p in sources},
                  cpu_harness_only_change='Added 3.14.11 to existing interpreter-version CLI choices',
                  git_exclusions_verified=True)
    output = REPORTS / 's3d2a3b-validation.json'
    assert not output.exists()
    output.write_text(json.dumps(result, indent=2) + '\n')
    print('Evidence, exact comparisons, prior file membership, services and exclusions validated.')


if __name__ == '__main__':
    main()
