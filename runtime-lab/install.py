"""Provision only the approved interpreters and the unchanged 3.12 baseline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
from urllib.parse import unquote, urlsplit

from prepare import LOCAL, ROOT, digest, fetch


def environment():
    temp = LOCAL / 'tmp'
    temp.mkdir(exist_ok=True)
    return dict(PATH=os.defpath, LANG='C.UTF-8', TMPDIR=str(temp),
                PYTHONDONTWRITEBYTECODE='1', PIP_CONFIG_FILE='/dev/null',
                UV_CACHE_DIR=str(LOCAL / 'cache'), UV_PYTHON_INSTALL_DIR=str(LOCAL / 'python'),
                UV_PYTHON_BIN_DIR=str(LOCAL / 'bin'), UV_NO_MODIFY_PATH='1',
                XDG_CACHE_HOME=str(LOCAL / 'cache'), XDG_DATA_HOME=str(LOCAL / 'data'),
                XDG_CONFIG_HOME=str(LOCAL / 'config'))


def run(command, log, *, env=None):
    with log.open('w') as stream:
        subprocess.run([str(x) for x in command], cwd=ROOT, env=env or environment(),
                       stdout=stream, stderr=subprocess.STDOUT, check=True)


def interpreters():
    downloads = LOCAL / 'downloads'
    selection = json.loads((downloads / 'selection.json').read_text())
    archive = downloads / 'uv-x86_64-unknown-linux-gnu.tar.gz'
    if not archive.exists():
        fetch(selection['uv_url'], archive)
    assert digest(archive) == selection['uv_digest'].removeprefix('sha256:')
    checksum = downloads / 'uv.sha256'
    fetch(selection['uv_url'] + '.sha256', checksum)
    assert checksum.read_text().split()[0] == digest(archive)
    tools = LOCAL / 'tools'
    tools.mkdir(exist_ok=True)
    with tarfile.open(archive) as bundle:
        bundle.extractall(tools, filter='data')
    uv = tools / 'uv-x86_64-unknown-linux-gnu/uv'
    version = subprocess.check_output([str(uv), '--version'], env=environment(), text=True).strip()
    assert version.split()[1] == selection['uv_version']
    catalogue = {}
    for wanted, entry in selection['python'].items():
        url = entry['url']
        assert url.startswith('https://github.com/astral-sh/python-build-standalone/releases/download/')
        target = downloads / unquote(urlsplit(url).path.rsplit('/', 1)[1])
        if not target.exists():
            fetch(url, target)
        assert digest(target) == entry['sha256'], f'Python checksum mismatch: {wanted}'
        catalogue[entry['key']] = {k: v for k, v in entry.items() if k != 'key'}
        catalogue[entry['key']]['url'] = target.as_uri()
    local_catalogue = downloads / 'verified-local-catalogue.json'
    local_catalogue.write_text(json.dumps(catalogue, indent=2) + '\n')
    env = environment()
    env['UV_PYTHON_DOWNLOADS_JSON_URL'] = local_catalogue.as_uri()
    run([uv, '--no-config', 'python', 'install', '--no-bin', '3.13.18', '3.14.11'],
        LOCAL / 'evidence/python-install.log', env=env)
    reports = ROOT / 'runtime-lab/reports'
    reports.mkdir(exist_ok=True)
    selection['uv_binary_version'] = version
    selection['verification'] = 'Official HTTPS release metadata and publisher SHA-256; not independent Sigstore attestation verification.'
    (reports / 'provisioning.json').write_text(json.dumps(selection, indent=2) + '\n')
    print('Verified and provisioned', version, 'and the two exact CPython versions.')


def baseline():
    venv = LOCAL / 'venvs/baseline-py312'
    if not venv.exists():
        subprocess.run(['/usr/bin/python3.12', '-B', '-m', 'venv', str(venv)],
                       env=environment(), check=True)
    python = venv / 'bin/python'
    run(['sh', ROOT / 'runtime-lab/scripts/bootstrap-pip.sh', python],
        LOCAL / 'evidence/pip-bootstrap.log')
    wheels = LOCAL / 'downloads/wheels-baseline-py312'
    wheels.mkdir(exist_ok=True)
    run([python, '-m', 'pip', '--isolated', '--disable-pip-version-check', 'download',
         '--index-url', 'https://pypi.org/simple', '--only-binary=:all:', '--no-cache-dir',
         '-r', ROOT / 'runtime-lab/manifests/baseline-py312.txt', '-d', wheels],
        LOCAL / 'evidence/wheel-download.log')
    import email
    import zipfile
    records = []
    for wheel in sorted(wheels.glob('*.whl')):
        with zipfile.ZipFile(wheel) as archive:
            name = next(n for n in archive.namelist() if n.endswith('.dist-info/METADATA'))
            meta = email.message_from_bytes(archive.read(name))
        package, version = meta['Name'], meta['Version']
        upstream = json.loads(fetch(f'https://pypi.org/pypi/{package}/{version}/json',
                                   LOCAL / 'evidence' / f'pypi-{package}.json'))
        artifact = next(u for u in upstream['urls'] if u['filename'] == wheel.name)
        sha = digest(wheel)
        assert sha == artifact['digests']['sha256']
        records.append(dict(name=package, version=version, filename=wheel.name,
                            sha256=sha, url=artifact['url'], size_bytes=wheel.stat().st_size))
    assert len(records) == 38, f'Unexpected closure size: {len(records)}'
    lock = ROOT / 'runtime-lab/manifests/baseline-linux-x86_64-cp312.lock.txt'
    lock.write_text('# Exact verified Linux x86-64 CPython 3.12 wheel lock.\n' + ''.join(
        f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}\n" for r in records))
    report = ROOT / 'runtime-lab/reports/baseline-wheels.json'
    report.write_text(json.dumps(records, indent=2) + '\n')
    run([python, '-m', 'pip', '--isolated', '--disable-pip-version-check', 'install', '--no-cache-dir',
         '--no-index', '--find-links', wheels, '--only-binary=:all:', '--require-hashes',
         '-r', lock, '--report', LOCAL / 'evidence/baseline-install.json'],
        LOCAL / 'evidence/baseline-install.log')
    run([python, '-m', 'pip', 'check'], LOCAL / 'evidence/pip-check.txt')
    print('Baseline installed from 38 hash-verified wheels; dependency consistency passed.')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['interpreters', 'baseline'])
    action = parser.parse_args().action
    interpreters() if action == 'interpreters' else baseline()
