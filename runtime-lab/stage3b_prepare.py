"""S3D.2a.3b isolated binary-only B1/C provisioning and protected snapshots."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import email
import json
import os
import subprocess
import zipfile

from prepare import ROOT, LOCAL, digest, fetch
from install import environment, run
import stage3a_prepare as previous

EVIDENCE = LOCAL / 'evidence/s3d2a3b'
REPORTS = ROOT / 'runtime-lab/reports'
CANDIDATES = {'b1': ('3.13.18', '3.13', 'candidate-b1-py313', 'candidate-b1-py313-numpy2.txt'),
              'c': ('3.14.11', '3.14', 'candidate-c-py314', 'candidate-c-py314-numpy2.txt')}


def install(name):
    if name == 'c':
        gate = json.loads((REPORTS / 's3d2a3b-yaml-gate.json').read_text())
        assert gate['semantic_equal'] and gate['all_expectations_passed'], 'B1 YAML gate must pass first'
    version, minor, directory, manifest_name = CANDIDATES[name]
    prefix = 'candidate-' + name
    evidence = EVIDENCE / prefix
    evidence.mkdir(exist_ok=False)
    venv = LOCAL / 'venvs' / directory
    assert not venv.exists(), 'Never mutate an existing environment'
    python_source = LOCAL / f'python/cpython-{version}-linux-x86_64-gnu/bin/python{minor}'
    build = json.loads(subprocess.check_output([str(python_source), '-B', '-c',
        'import sys,sysconfig,json;print(json.dumps(dict(version=sys.version.split()[0],gil=sys._is_gil_enabled(),disabled=bool(sysconfig.get_config_var("Py_GIL_DISABLED")))))'], env=environment(), text=True))
    assert build == dict(version=version, gil=True, disabled=False)
    subprocess.run([str(python_source), '-B', '-m', 'venv', str(venv)], env=environment(), check=True)
    python = venv / 'bin/python'
    pip = [python, '-m', 'pip', '--isolated', '--disable-pip-version-check']
    bootstrap = json.loads((REPORTS / 'bootstrap-wheel.json').read_text())
    pip_wheel = LOCAL / 'downloads' / bootstrap['filename']
    assert digest(pip_wheel) == bootstrap['sha256']
    run([*pip, 'install', '--no-index', '--no-deps', '--no-cache-dir', '--upgrade', pip_wheel], evidence / 'pip-bootstrap.log')
    manifest = ROOT / 'runtime-lab/manifests' / manifest_name
    wheels = LOCAL / 'downloads' / f'wheels-{directory}'
    wheels.mkdir(exist_ok=False)
    run([*pip, 'download', '--index-url', 'https://pypi.org/simple', '--only-binary=:all:',
         '--no-cache-dir', '-r', manifest, '-d', wheels], evidence / 'download.log')

    def verify(wheel):
        with zipfile.ZipFile(wheel) as archive:
            metadata = email.message_from_bytes(archive.read(next(n for n in archive.namelist() if n.endswith('.dist-info/METADATA'))))
        package, release = metadata['Name'], metadata['Version']
        upstream = json.loads(fetch(f'https://pypi.org/pypi/{package}/{release}/json', evidence / f'pypi-{package}.json'))
        artifact = next(a for a in upstream['urls'] if a['filename'] == wheel.name and not a['yanked'])
        assert digest(wheel) == artifact['digests']['sha256']
        return dict(name=package, version=release, filename=wheel.name, sha256=digest(wheel),
                    url=artifact['url'], size_bytes=wheel.stat().st_size)

    with ThreadPoolExecutor(max_workers=8) as pool:
        records = list(pool.map(verify, sorted(wheels.glob('*.whl'))))
    expected = dict(line.split('==') for line in manifest.read_text().splitlines() if '==' in line and not line.startswith('#'))
    norm = previous.normalize
    assert len(records) == 38
    assert {norm(r['name']): r['version'] for r in records} == {norm(k): v for k, v in expected.items()}
    lock = ROOT / f'runtime-lab/manifests/{prefix}-linux-x86_64-cp{minor.replace(".", "")}.lock.txt'
    assert not lock.exists()
    lock.write_text(f'# Exact verified Linux x86-64 CPython {version} wheels.\n' + ''.join(
        f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}\n" for r in records))
    (REPORTS / f'{prefix}-wheels.json').write_text(json.dumps(records, indent=2) + '\n')
    run([*pip, 'install', '--dry-run', '--ignore-installed', '--no-index', '--find-links', wheels,
         '--only-binary=:all:', '-r', manifest, '--report', evidence / 'resolver.json'], evidence / 'resolver.log')
    run([*pip, 'install', '--no-index', '--find-links', wheels, '--only-binary=:all:', '--require-hashes',
         '--no-cache-dir', '-r', lock, '--report', evidence / 'install.json'], evidence / 'install.log')
    run([*pip, 'check'], evidence / 'pip-check.txt')
    inventory = subprocess.run([str(python), '-B', str(ROOT / 'runtime-lab/inventory.py')], env=environment(), capture_output=True, text=True, timeout=45)
    (evidence / 'imports.stderr').write_text(inventory.stderr)
    (REPORTS / f'{prefix}-inventory.json').write_text(inventory.stdout)
    inventory.check_returncode()
    current = json.loads(inventory.stdout)
    control = json.loads((REPORTS / 'candidate-b-inventory.json').read_text())
    changes = {k: dict(control=v, candidate=current['installed'].get(k)) for k, v in control['installed'].items() if current['installed'].get(k) != v}
    assert changes == {'PyYAML': {'control': '6.0.2', 'candidate': '6.0.4'}}, changes
    assert len(current['installed']) == 39 and current['installed']['pip'] == '26.2.2'
    assert current['gil_disabled'] is False
    matched = 0
    with zipfile.ZipFile(pip_wheel) as archive:
        for path in archive.namelist():
            if path.startswith('pip/') and not path.endswith('/'):
                assert (venv / f'lib/python{minor}/site-packages' / path).read_bytes() == archive.read(path)
                matched += 1
    (REPORTS / f'{prefix}-dependency-diff.json').write_text(json.dumps(dict(changes_vs_b=changes, bootstrap_pip_files_matching=matched), indent=2) + '\n')
    (ROOT / f'runtime-lab/manifests/{prefix}-installed-inventory.txt').write_text(''.join(f'{k}=={v}\n' for k, v in sorted(current['installed'].items(), key=lambda x: x[0].lower())))
    print(prefix, 'installed; only PyYAML differs from B; all 16 native imports and pip check passed')


if __name__ == '__main__':
    os.umask(0o077)
    EVIDENCE.mkdir(exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['before', 'after', 'b1', 'c'])
    action = parser.parse_args().action
    if action in CANDIDATES:
        install(action)
    else:
        previous.EVIDENCE = EVIDENCE
        previous.capture(action)
