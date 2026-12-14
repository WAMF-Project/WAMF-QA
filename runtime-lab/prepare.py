"""Read-only baseline capture and official provisioning metadata; no app imports."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
DEV = Path('/home/ian/WAMF-DEV')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def fetch(url, target):
    request = urllib.request.Request(url, headers={'User-Agent': 'WAMF-QA-runtime-lab'})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
    target.write_bytes(data)
    return data


def snapshot():
    paths = subprocess.check_output(['git', '-C', str(DEV), 'ls-files', '-z']).decode().split('\0')
    source = {p: digest(DEV / p) for p in paths if p and (DEV / p).is_file()}
    environment = {str(p.relative_to(DEV)): digest(p) for p in sorted((DEV / '.venv312').rglob('*'))
                   if p.is_file() and not p.is_symlink()}
    component = {str(p.relative_to(ROOT)): digest(p) for p in sorted((ROOT / 'mediamtx-test-feed').rglob('*'))
                 if p.is_file() and '.git' not in p.parts}
    return {'dev_source': source, 'dev_environment': environment, 'mediamtx_component': component,
            'dev_head': subprocess.check_output(['git', '-C', str(DEV), 'rev-parse', 'HEAD']).decode().strip(),
            'dev_status': subprocess.check_output(['git', '-C', str(DEV), 'status', '--porcelain']).decode()}


def metadata():
    dest = LOCAL / 'downloads'
    dest.mkdir(exist_ok=True)
    release_path = dest / 'uv-release.json'
    release = json.loads(release_path.read_text() if release_path.exists() else
                         fetch('https://api.github.com/repos/astral-sh/uv/releases/latest', release_path))
    version = release['tag_name']
    name = 'uv-x86_64-unknown-linux-gnu.tar.gz'
    asset = next(a for a in release['assets'] if a['name'] == name)
    raw = fetch(f'https://raw.githubusercontent.com/astral-sh/uv/{version}/crates/uv-python-managed/download-metadata.json',
                dest / 'python-download-metadata.json')
    catalogue = json.loads(raw)
    selected = {}
    for wanted in ['3.13.18', '3.14.11']:
        matches = [(k, v) for k, v in catalogue.items()
                   if '.'.join(str(v.get(a)) for a in ('major', 'minor', 'patch')) == wanted
                   and v.get('name') == 'cpython' and not v.get('prerelease')
                   and v.get('os') == 'linux' and v.get('arch') == {'family': 'x86_64', 'variant': None}
                   and v.get('libc') == 'gnu' and v.get('variant', 'default') in ('default', None)]
        if len(matches) != 1:
            pbs = json.loads(fetch('https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest',
                                   dest / 'pbs-release.json'))
            prefix = f'cpython-{wanted}+'
            assets = [a for a in pbs['assets'] if a['name'].startswith(prefix)
                      and a['name'].endswith('-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz')]
            if len(assets) != 1 or not assets[0].get('digest', '').startswith('sha256:'):
                raise RuntimeError(f'No exact supported ordinary distribution: {wanted}')
            a = assets[0]
            major, minor, patch = map(int, wanted.split('.'))
            key = f'cpython-{wanted}-linux-x86_64-gnu'
            entry = dict(name='cpython', arch={'family': 'x86_64', 'variant': None}, os='linux', libc='gnu',
                         major=major, minor=minor, patch=patch, prerelease='', variant=None,
                         build=pbs['tag_name'], url=a['browser_download_url'], sha256=a['digest'].split(':')[1])
            matches = [(key, entry)]
        selected[wanted] = dict(key=matches[0][0], **matches[0][1])
    result = {'uv_version': version, 'uv_url': asset['browser_download_url'],
              'uv_digest': asset.get('digest'), 'python_catalogue_sha256': hashlib.sha256(raw).hexdigest(),
              'python': selected}
    (dest / 'selection.json').write_text(json.dumps(result, indent=2) + '\n')
    (dest / 'selected-python-catalogue.json').write_text(json.dumps({v['key']: {k: x for k, x in v.items() if k != 'key'}
                                                                  for v in selected.values()}, indent=2) + '\n')
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['before', 'after', 'metadata'])
    args = parser.parse_args()
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    evidence = LOCAL / 'evidence'
    evidence.mkdir(exist_ok=True)
    if args.action == 'metadata':
        metadata()
    else:
        result = snapshot()
        (evidence / f'integrity-{args.action}.json').write_text(json.dumps(result, indent=2) + '\n')
        if args.action == 'after':
            before = json.loads((evidence / 'integrity-before.json').read_text())
            assert result == before, 'Protected source/environment/component changed; inspect private evidence'
        print('Protected snapshot', args.action, 'captured:', {k: len(v) for k, v in result.items() if isinstance(v, dict)})


if __name__ == '__main__':
    main()
