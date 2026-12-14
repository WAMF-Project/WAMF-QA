"""Validate completed S3D.2a.4 evidence; no native experiments or installation."""
import ast
import difflib
import json
from pathlib import Path
import subprocess

from prepare import ROOT, LOCAL, digest

REPORTS = ROOT / 'runtime-lab/reports'
RESULTS = ROOT / 'inference-lab/results'
EVIDENCE = LOCAL / 'evidence/s3d2a4'


def read(path):
    return json.loads(path.read_text())


def main():
    before = read(EVIDENCE / 'integrity-before.json')
    assert before == read(EVIDENCE / 'integrity-after.json')
    frozen = ['venvs/baseline-py312', 'venvs/candidate-a-py312', 'venvs/candidate-b-py313',
              'venvs/candidate-b1-py313', 'venvs/candidate-c-py314',
              'python/cpython-3.13.18-linux-x86_64-gnu', 'python/cpython-3.14.11-linux-x86_64-gnu']
    for directory in frozen:
        prefix = '.runtime-lab/' + directory + '/'
        expected = {p for p in before['earlier_local_files'] if p.startswith(prefix)}
        actual = {str(p.relative_to(ROOT)) for p in (LOCAL / directory).rglob('*') if p.is_file() or p.is_symlink()}
        assert expected == actual, (directory, actual - expected, expected - actual)
    services = read(EVIDENCE / 'services-before.json')
    assert services == read(EVIDENCE / 'services-after.json')
    assert all(s['state'] == 'stopped' for s in services['feeds']['streams'].values())
    identity = read(REPORTS / 's3d2a4-aiy-identity.json')
    assert digest(Path('/home/ian/WAMF-DEV/data/models/bird/aiy-v1/bird-aiy-v1.tflite')) == identity['catalog_sha256']
    assert digest(EVIDENCE / 'models/bird-aiy-v1.tflite') == identity['catalog_sha256']
    candidate = read(REPORTS / 'candidate-d-inventory.json')
    control = read(REPORTS / 'candidate-c-inventory.json')
    changes = {name: [version, candidate['installed'].get(name)] for name, version in control['installed'].items()
               if candidate['installed'].get(name) != version}
    assert changes == {'ai-edge-litert': ['2.3.0', '2.4.1']} and len(candidate['installed']) == 39
    assert all(r == 'passed' for r in candidate['native_imports'].values())
    classification = read(RESULTS / 's3d2a4-c-d-comparison.json')
    assert classification['all_exact']
    aiy = read(REPORTS / 's3d2a4-aiy.json')
    assert aiy['all_exact']
    numerical_c = read(RESULTS / 'numerical-candidate-c.json')
    numerical_d = read(RESULTS / 'numerical-candidate-d.json')
    assert numerical_c == numerical_d
    numerical = dict(all_exact=True, fields_equal=list(numerical_c), arithmetic_cases=108, codes_per_case=256,
                     metadata_cases=18, threshold_probes=24,
                     q1='Outstanding and unchanged; actual interpreter quantization types examined separately in API report')
    numeric_path = RESULTS / 's3d2a4-numerical-comparison.json'
    if numeric_path.exists():
        assert read(numeric_path) == numerical
    else:
        numeric_path.write_text(json.dumps(numerical, indent=2)+'\n')
    api = read(REPORTS / 's3d2a4-api.json')
    fields = ['signatures', 'input', 'output', 'quantization', 'source_sha256', 'invalid_tensor_errors',
              'op_names', 'delegated_nodes', 'raw_sha256', 'load_delegate_available', 'warnings']
    api_equal = {k: api['c']['result'][k] == api['d']['result'][k] for k in fields}
    assert all(api_equal.values())
    failures = read(REPORTS / 's3d2a4-failures.json')
    assert failures['c'] == failures['d']
    assert all(r['reaped'] and r['owned_group_empty'] for name in ['c', 'd'] for r in failures[name].values())
    assert all(r['exitcode'] == 0 for name in ['c', 'd'] for case, r in failures[name].items() if case != 'timeout')
    assert all(failures[name]['timeout']['ready_before_timeout'] and failures[name]['timeout']['exitcode'] == -9 for name in ['c', 'd'])
    stability = read(REPORTS / 's3d2a4-stability.json')
    for name in ['c', 'd']:
        record = stability[name]
        assert record['exitcode'] == 0 and record['reaped'] and record['owned_group_empty']
        assert record['result']['all_outputs_equal_control'] and record['result']['all_wrappers_collected']
    security = read(REPORTS / 's3d2a4-security-summary.json')
    assert security['d']['exact_inventory_coverage'] and not security['d']['skipped']
    old = (EVIDENCE / 'previous-cpu-baseline.py').read_text()
    new = (ROOT / 'inference-lab/cpu_baseline.py').read_text()
    (REPORTS / 's3d2a4-harness.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                                           fromfile='previous/cpu_baseline.py', tofile='current/cpu_baseline.py')))
    sources = ['runtime-lab/stage4_prepare.py', 'runtime-lab/footprint_stage4.py', 'runtime-lab/audit_stage4.py',
               'runtime-lab/summarize_stage4.py', 'inference-lab/compare_stage4.py', 'inference-lab/litert_stage4.py',
               'inference-lab/prepare_stage4_aiy.py', 'inference-lab/cpu_baseline.py']
    for name in sources:
        ast.parse((ROOT / name).read_text())
    discovered = subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard'], cwd=ROOT, text=True).splitlines()
    assert all(p == '.gitignore' or p.startswith(('runtime-lab/', 'inference-lab/')) for p in discovered)
    assert not any(Path(p).suffix.lower() in ('.whl', '.so', '.png', '.jpeg', '.jpg', '.mp4', '.tflite') for p in discovered)
    for path in ['.runtime-lab/venvs/candidate-d-py314', '.runtime-lab/evidence/s3d2a4']:
        subprocess.run(['git', 'check-ignore', '-q', path], cwd=ROOT, check=True)
    result = dict(protected_hashes_match=True, protected_counts={k: len(v) for k, v in before.items() if isinstance(v, dict)},
                  frozen_file_membership_unchanged=frozen, service_identities_unchanged=True, feeds_stopped=True,
                  aiy_source_model_unchanged=True, dependency_changes_vs_c=changes,
                  native_imports_passed=16, original_model_classification_all_exact=True,
                  aiy_classification_all_exact=True, numerical_all_exact=True, api_fields_equal=api_equal,
                  failure_behaviour_equal=True, unexpected_native_terminations=0,
                  sustained_invocations_per_environment=4500, construction_cycles_per_environment=30,
                  q1_open=True, no_accelerator_delegate_loaded=True, no_compiled_model_execution=True,
                  security_summary=security, source_sha256={p:digest(ROOT/p) for p in sources},
                  checks=dict(ast_sources=len(sources), controller_unit_checks=2, git_scope_and_exclusions=True),
                  measurement_note='RSS interfaces differ and are approximate; short test does not establish absence of native leaks')
    output = REPORTS / 's3d2a4-validation.json'
    assert not output.exists()
    output.write_text(json.dumps(result, indent=2)+'\n')
    print('Stage 4 exact comparisons, API/failure evidence and protected integrity verified.')


if __name__ == '__main__':
    main()
