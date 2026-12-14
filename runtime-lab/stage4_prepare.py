"""S3D.2a.4 metadata gate, isolated candidate D and protected snapshots."""
import argparse
import email
import json
import os
import subprocess
import zipfile

from prepare import ROOT, LOCAL, digest, fetch
from install import environment, run
from concurrent.futures import ThreadPoolExecutor
import stage3a_prepare as previous

EVIDENCE = LOCAL / 'evidence/s3d2a4'
REPORTS = ROOT / 'runtime-lab/reports'


def preflight():
    target = REPORTS / 'candidate-d-preflight.json'
    assert not target.exists()
    metadata_path = EVIDENCE / 'pypi-ai-edge-litert-2.4.1.json'
    release = json.loads(metadata_path.read_bytes() if metadata_path.exists() else fetch('https://pypi.org/pypi/ai-edge-litert/2.4.1/json', metadata_path))
    python = LOCAL / 'venvs/candidate-c-py314/bin/python'
    code = '''import json,sys
from pip._vendor.packaging.tags import sys_tags
from pip._vendor.packaging.utils import parse_wheel_filename
release=json.load(sys.stdin)
tags=list(sys_tags()); rank={t:i for i,t in enumerate(tags)}
found=[]
for a in release['urls']:
 if a['packagetype']=='bdist_wheel' and not a['yanked']:
  matches=set(parse_wheel_filename(a['filename'])[3])&rank.keys()
  if matches: found.append((min(rank[t] for t in matches),a))
assert found, 'No supported binary wheel'
print(json.dumps(min(found,key=lambda a:a[0])[1]))'''
    selection = subprocess.run([str(python), '-B', '-c', code], input=json.dumps(release), capture_output=True, text=True, env=environment(), check=True)
    artifact = json.loads(selection.stdout)
    wheel = LOCAL / 'downloads' / artifact['filename']
    if not wheel.exists():
        fetch(artifact['url'], wheel)
    assert digest(wheel) == artifact['digests']['sha256']
    with zipfile.ZipFile(wheel) as archive:
        data = archive.read(next(p for p in archive.namelist() if p.endswith('.dist-info/METADATA')))
    (EVIDENCE / 'ai-edge-litert-2.4.1-METADATA.txt').write_bytes(data)
    metadata = email.message_from_bytes(data)
    assert metadata['Name'] == 'ai-edge-litert' and metadata['Version'] == '2.4.1'
    requirements = metadata.get_all('Requires-Dist', [])
    check_code = '''import importlib.metadata as m,json,sys
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.specifiers import SpecifierSet
import platform
job=json.load(sys.stdin)
assert platform.python_version() in SpecifierSet(job['requires_python'] or '')
records=[]
for text in job['requirements']:
 r=Requirement(text); active=r.marker is None or r.marker.evaluate({'extra':''})
 try: installed=m.version(r.name)
 except m.PackageNotFoundError: installed=None
 records.append(dict(requirement=text,name=r.name,active_without_extras=active,installed=installed,
                     satisfied=not active or (installed is not None and installed in r.specifier)))
print(json.dumps(dict(requirements=records,closure_valid=all(r['satisfied'] for r in records),
                     control_requires_dist=m.requires('ai-edge-litert'))))'''
    check = subprocess.run([str(python), '-B', '-c', check_code], input=json.dumps(dict(requirements=requirements, requires_python=metadata['Requires-Python'])),
                           capture_output=True, text=True, env=environment(), check=True)
    report = dict(name=metadata['Name'], version=metadata['Version'], requires_python=metadata['Requires-Python'],
                  provides_extra=metadata.get_all('Provides-Extra', []), **json.loads(check.stdout),
                  wheel=dict(filename=wheel.name, sha256=digest(wheel), url=artifact['url'], size_bytes=wheel.stat().st_size),
                  project_urls=release['info'].get('project_urls'), licence=release['info'].get('license'),
                  wheel_licence_expression=metadata['License-Expression'],
                  optional_extras_enabled=False, installed_environment_created=False)
    target.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    assert report['closure_valid'], 'Stop: additional dependency changes require investigation/reporting'


def install():
    gate = json.loads((REPORTS / 'candidate-d-preflight.json').read_text())
    assert gate['closure_valid'] and not gate['optional_extras_enabled']
    name = 'd'
    version, minor, directory, manifest_name = ('3.14.11', '3.14', 'candidate-d-py314', 'candidate-d-py314-litert241.txt')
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
    control = json.loads((REPORTS / 'candidate-c-inventory.json').read_text())
    changes = {k: dict(control=v, candidate=current['installed'].get(k)) for k, v in control['installed'].items() if current['installed'].get(k) != v}
    assert changes == {'ai-edge-litert': {'control': '2.3.0', 'candidate': '2.4.1'}}, changes
    assert len(current['installed']) == 39 and current['installed']['pip'] == '26.2.2'
    assert current['gil_disabled'] is False
    matched = 0
    with zipfile.ZipFile(pip_wheel) as archive:
        for path in archive.namelist():
            if path.startswith('pip/') and not path.endswith('/'):
                assert (venv / f'lib/python{minor}/site-packages' / path).read_bytes() == archive.read(path)
                matched += 1
    (REPORTS / f'{prefix}-dependency-diff.json').write_text(json.dumps(dict(changes_vs_c=changes, bootstrap_pip_files_matching=matched), indent=2) + '\n')
    (ROOT / f'runtime-lab/manifests/{prefix}-installed-inventory.txt').write_text(''.join(f'{k}=={v}\n' for k, v in sorted(current['installed'].items(), key=lambda x: x[0].lower())))
    print(prefix, 'installed; only LiteRT differs from C; all 16 native imports and pip check passed')


if __name__ == '__main__':
    os.umask(0o077)
    EVIDENCE.mkdir(exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['before', 'preflight', 'install', 'after'])
    action = parser.parse_args().action
    if action in ['before', 'after']:
        previous.EVIDENCE = EVIDENCE
        previous.capture(action)
    elif action == 'preflight':
        preflight()
    else:
        install()
