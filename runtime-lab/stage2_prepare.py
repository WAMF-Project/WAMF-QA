"""S3D.2a.2: protected snapshots and candidate A only; never target baseline."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from prepare import ROOT, LOCAL, digest, fetch, snapshot
from install import environment, run

EVIDENCE = LOCAL / 'evidence/s3d2a2'
REPORTS = ROOT / 'runtime-lab/reports'


def protected():
    result = snapshot()
    result['qa_baseline'] = {str(p.relative_to(ROOT)): digest(p)
                             for p in sorted((LOCAL / 'venvs/baseline-py312').rglob('*'))
                             if p.is_file() and not p.is_symlink()}
    paths = [ROOT / 'inference-lab/results/baseline-cpu-py312.json',
             ROOT / 'inference-lab/fixtures.json', LOCAL / 'models/bundled-1.tflite']
    paths += sorted((LOCAL / 'fixtures').glob('*.png'))
    paths += sorted((ROOT / 'runtime-lab/reports').glob('*.json'))
    paths += sorted((ROOT / 'runtime-lab/manifests').glob('*.txt'))
    paths = [p for p in paths if not p.name.startswith('candidate-a-linux')]
    result['qa_preserved_evidence'] = {str(p.relative_to(ROOT)): digest(p) for p in paths}
    result['media'] = {str(p): digest(p) for p in sorted(Path('/home/ian/frigate-test-videos').glob('*.mp4'))}
    return result


def capture(action):
    target = EVIDENCE / f'integrity-{action}.json'
    if action == 'before' and target.exists():
        raise FileExistsError('Do not overwrite the stage starting snapshot')
    state = protected()
    if action == 'after':
        before = json.loads((EVIDENCE / 'integrity-before.json').read_text())
        for category in before:
            if isinstance(before[category], dict):
                assert all(state[category].get(k) == v for k, v in before[category].items()), category
                if category != 'qa_preserved_evidence':
                    assert state[category] == before[category], category
            else:
                assert state[category] == before[category], category
    target.write_text(json.dumps(state, indent=2) + '\n')
    print('Protected', action, {k: len(v) for k, v in state.items() if isinstance(v, dict)})


def candidate():
    venv = LOCAL / 'venvs/candidate-a-py312'
    assert venv != LOCAL / 'venvs/baseline-py312'
    if not venv.exists():
        subprocess.run(['/usr/bin/python3.12', '-B', '-m', 'venv', str(venv)], env=environment(), check=True)
    python = venv / 'bin/python'
    run(['sh', ROOT / 'runtime-lab/scripts/bootstrap-pip.sh', python], EVIDENCE / 'pip-bootstrap.log')
    records = json.loads((REPORTS / 'baseline-wheels.json').read_text())
    wheels = LOCAL / 'downloads/wheels-candidate-a-py312'
    wheels.mkdir(exist_ok=True)
    records = [r for r in records if r['name'].lower() != 'numpy']
    for record in records:
        source = LOCAL / 'downloads/wheels-baseline-py312' / record['filename']
        assert digest(source) == record['sha256']
        target = wheels / record['filename']
        if not target.exists():
            shutil.copyfile(source, target)
        assert digest(target) == record['sha256']
    metadata = json.loads(fetch('https://pypi.org/pypi/numpy/2.5.5/json', EVIDENCE / 'pypi-numpy.json'))
    choices = [u for u in metadata['urls'] if '-cp312-cp312-' in u['filename']
               and 'manylinux_2_27_x86_64' in u['filename'] and not u.get('yanked')]
    assert len(choices) == 1
    artifact = choices[0]
    target = wheels / artifact['filename']
    if not target.exists():
        fetch(artifact['url'], target)
    assert digest(target) == artifact['digests']['sha256']
    records.append(dict(name='numpy', version='2.5.5', filename=target.name, sha256=digest(target),
                        url=artifact['url'], size_bytes=target.stat().st_size))
    records.sort(key=lambda r: r['name'].lower())
    manifest = ROOT / 'runtime-lab/manifests/candidate-a-py312-numpy2.txt'
    expected = dict(l.split('==') for l in manifest.read_text().splitlines() if '==' in l and not l.startswith('#'))
    normalize = lambda s: s.lower().replace('_', '-').replace('.', '-')
    assert {normalize(r['name']): r['version'] for r in records} == {normalize(n): v for n, v in expected.items()}
    pip = [python, '-m', 'pip', '--isolated', '--disable-pip-version-check']
    run([*pip, 'install', '--dry-run', '--ignore-installed', '--no-index', '--find-links', wheels,
         '--only-binary=:all:', '-r', manifest, '--report', EVIDENCE / 'resolver.json'], EVIDENCE / 'resolver.log')
    lock = ROOT / 'runtime-lab/manifests/candidate-a-linux-x86_64-cp312.lock.txt'
    lock.write_text('# Candidate A: verified Linux x86-64 CPython 3.12 wheels.\n' + ''.join(
        f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}\n" for r in records))
    (REPORTS / 'candidate-a-wheels.json').write_text(json.dumps(records, indent=2) + '\n')
    run([*pip, 'install', '--no-index', '--find-links', wheels, '--only-binary=:all:', '--require-hashes',
         '--no-cache-dir', '-r', lock, '--report', EVIDENCE / 'install.json'], EVIDENCE / 'install.log')
    run([*pip, 'check'], EVIDENCE / 'pip-check.txt')
    result = subprocess.run([str(python), '-B', str(ROOT / 'runtime-lab/inventory.py')], env=environment(),
                            capture_output=True, text=True, timeout=45)
    (EVIDENCE / 'imports.stderr').write_text(result.stderr)
    (REPORTS / 'candidate-a-inventory.json').write_text(result.stdout)
    result.check_returncode()
    candidate = json.loads(result.stdout)
    baseline = json.loads((REPORTS / 'baseline-inventory.json').read_text())
    assert candidate['python'] == baseline['python']
    assert set(candidate['installed']) == set(baseline['installed'])
    changes = {n: [v, candidate['installed'][n]] for n, v in baseline['installed'].items()
               if candidate['installed'][n] != v}
    assert changes == {'numpy': ['1.26.4', '2.5.5']}
    (REPORTS / 'candidate-a-dependency-diff.json').write_text(json.dumps(changes, indent=2) + '\n')
    print('Candidate A: 38 verified production wheels + pip; only NumPy differs; imports and pip check passed.')


if __name__ == '__main__':
    os.umask(0o077)
    EVIDENCE.mkdir(exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['before', 'after', 'install'])
    args = parser.parse_args()
    candidate() if args.action == 'install' else capture(args.action)
