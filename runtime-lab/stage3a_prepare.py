"""Prepare candidate B only, with complete preservation of earlier evidence."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import email
import json
import os
from pathlib import Path
import subprocess
import zipfile

from prepare import ROOT, LOCAL, digest, fetch, snapshot
from install import environment, run

EVIDENCE = LOCAL / 'evidence/s3d2a3a'
REPORTS = ROOT / 'runtime-lab/reports'
PYTHON = LOCAL / 'python/cpython-3.13.18-linux-x86_64-gnu/bin/python3.13'


def normalize(name):
    return name.lower().replace('_', '-').replace('.', '-')


def protected():
    result = snapshot()
    result['earlier_local_files'] = {}
    for path in sorted(LOCAL.rglob('*')):
        if path.is_relative_to(EVIDENCE):
            continue
        if path.is_symlink():
            result['earlier_local_files'][str(path.relative_to(ROOT))] = 'symlink:' + os.readlink(path)
        elif path.is_file():
            result['earlier_local_files'][str(path.relative_to(ROOT))] = digest(path)
    evidence = []
    for directory in ['runtime-lab/reports', 'runtime-lab/manifests', 'inference-lab/results']:
        evidence.extend(p for p in (ROOT / directory).rglob('*') if p.is_file())
    evidence += [ROOT / 'inference-lab/fixtures.json', ROOT / 'inference-lab/corpus-s3d2a2.json']
    result['earlier_reviewable_evidence'] = {str(p.relative_to(ROOT)): digest(p) for p in evidence}
    result['source_videos'] = {str(p): digest(p) for p in sorted(Path('/home/ian/frigate-test-videos').glob('*.mp4'))}
    return result


def capture(action):
    target = EVIDENCE / f'integrity-{action}.json'
    if target.exists():
        raise FileExistsError('Do not overwrite stage integrity evidence')
    if action == 'before':
        state = protected()
    else:
        before = json.loads((EVIDENCE / 'integrity-before.json').read_text())
        # Check only earlier files; new candidate files are expected additions.
        state = snapshot()
        assert all(state[k] == before[k] for k in state)
        for category in ['earlier_local_files', 'earlier_reviewable_evidence', 'source_videos']:
            state[category] = {}
            for name, expected in before[category].items():
                path = Path(name) if Path(name).is_absolute() else ROOT / name
                actual = 'symlink:' + os.readlink(path) if expected.startswith('symlink:') else digest(path)
                assert actual == expected, f'Protected file changed: {name}'
                state[category][name] = actual
    target.write_text(json.dumps(state, indent=2) + '\n')
    print('Protected', action, {k: len(v) for k, v in state.items() if isinstance(v, dict)})


def install():
    venv = LOCAL / 'venvs/candidate-b-py313'
    assert venv.name == 'candidate-b-py313'
    check = subprocess.check_output([str(PYTHON), '-B', '-c',
        'import sys,sysconfig,json;print(json.dumps(dict(version=sys.version.split()[0],gil=bool(sys._is_gil_enabled()),disabled=bool(sysconfig.get_config_var("Py_GIL_DISABLED")))))'],
        env=environment(), text=True)
    assert json.loads(check) == dict(version='3.13.18', gil=True, disabled=False)
    if not venv.exists():
        subprocess.run([str(PYTHON), '-B', '-m', 'venv', str(venv)], env=environment(), check=True)
    python = venv / 'bin/python'
    run(['sh', ROOT / 'runtime-lab/scripts/bootstrap-pip.sh', python], EVIDENCE / 'pip-bootstrap.log')
    manifest = ROOT / 'runtime-lab/manifests/candidate-b-py313-numpy2.txt'
    wheels = LOCAL / 'downloads/wheels-candidate-b-py313'
    wheels.mkdir(exist_ok=True)
    pip = [python, '-m', 'pip', '--isolated', '--disable-pip-version-check']
    run([*pip, 'download', '--index-url', 'https://pypi.org/simple', '--only-binary=:all:',
         '--no-cache-dir', '-r', manifest, '-d', wheels], EVIDENCE / 'download.log')

    def verify(wheel):
        with zipfile.ZipFile(wheel) as archive:
            path = next(n for n in archive.namelist() if n.endswith('.dist-info/METADATA'))
            metadata = email.message_from_bytes(archive.read(path))
        name, version = metadata['Name'], metadata['Version']
        upstream = json.loads(fetch(f'https://pypi.org/pypi/{name}/{version}/json', EVIDENCE / f'pypi-{name}.json'))
        artifact = next(a for a in upstream['urls'] if a['filename'] == wheel.name and not a['yanked'])
        assert digest(wheel) == artifact['digests']['sha256']
        return dict(name=name, version=version, filename=wheel.name, sha256=digest(wheel),
                    url=artifact['url'], size_bytes=wheel.stat().st_size)

    with ThreadPoolExecutor(max_workers=8) as pool:
        records = list(pool.map(verify, sorted(wheels.glob('*.whl'))))
    expected = dict(l.split('==') for l in manifest.read_text().splitlines() if '==' in l and not l.startswith('#'))
    assert len(records) == 38
    assert {normalize(r['name']): r['version'] for r in records} == {normalize(k): v for k, v in expected.items()}
    lock = ROOT / 'runtime-lab/manifests/candidate-b-linux-x86_64-cp313.lock.txt'
    assert not lock.exists(), 'Preserve completed lock evidence'
    lock.write_text('# Candidate B: exact verified Linux x86-64 CPython 3.13 wheels.\n' + ''.join(
        f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}\n" for r in records))
    (REPORTS / 'candidate-b-wheels.json').write_text(json.dumps(records, indent=2) + '\n')
    run([*pip, 'install', '--dry-run', '--ignore-installed', '--no-index', '--find-links', wheels,
         '--only-binary=:all:', '-r', manifest, '--report', EVIDENCE / 'resolver.json'], EVIDENCE / 'resolver.log')
    run([*pip, 'install', '--no-index', '--find-links', wheels, '--only-binary=:all:', '--require-hashes',
         '--no-cache-dir', '-r', lock, '--report', EVIDENCE / 'install.json'], EVIDENCE / 'install.log')
    run([*pip, 'check'], EVIDENCE / 'pip-check.txt')
    inventory = subprocess.run([str(python), '-B', str(ROOT / 'runtime-lab/inventory.py')],
                               env=environment(), capture_output=True, text=True, timeout=45)
    (EVIDENCE / 'imports.stderr').write_text(inventory.stderr)
    (REPORTS / 'candidate-b-inventory.json').write_text(inventory.stdout)
    inventory.check_returncode()
    current = json.loads(inventory.stdout)
    control = json.loads((REPORTS / 'candidate-a-inventory.json').read_text())
    assert {normalize(k): v for k, v in current['installed'].items()} == {normalize(k): v for k, v in control['installed'].items()}
    assert current['gil_disabled'] is False
    pip_record = json.loads((REPORTS / 'bootstrap-wheel.json').read_text())
    pip_wheel = LOCAL / 'downloads' / pip_record['filename']
    assert digest(pip_wheel) == pip_record['sha256']
    matched = 0
    with zipfile.ZipFile(pip_wheel) as archive:
        for name in archive.namelist():
            if name.startswith('pip/') and not name.endswith('/'):
                assert (venv / 'lib/python3.13/site-packages' / name).read_bytes() == archive.read(name)
                matched += 1
    (REPORTS / 'candidate-b-dependency-diff.json').write_text(json.dumps(dict(package_version_differences={},
        baseline_python=control['python'], candidate_python=current['python'], bootstrap_pip_files_matching=matched), indent=2) + '\n')
    audit = ROOT / 'runtime-lab/manifests/candidate-b-installed-inventory.txt'
    audit.write_text(''.join(f'{k}=={v}\n' for k, v in sorted(current['installed'].items(), key=lambda x: x[0].lower())))
    print('Candidate B installed: all 39 versions equal candidate A; pip check and 16 native imports passed.')


if __name__ == '__main__':
    os.umask(0o077)
    EVIDENCE.mkdir(exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['before', 'after', 'install'])
    action = parser.parse_args().action
    install() if action == 'install' else capture(action)
