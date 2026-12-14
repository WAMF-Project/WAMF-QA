"""Static installed-wheel, licence and ELF inventory; no accelerator loading."""
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
REPORTS = ROOT / 'runtime-lab/reports'


def files_under(path):
    return [p for p in path.rglob('*') if p.is_file() and not p.is_symlink()]


def main():
    output = REPORTS / 's3d2a4-footprint.json'
    assert not output.exists()
    report = {}
    for name in ['c', 'd']:
        venv = LOCAL / f'venvs/candidate-{name}-py314'
        site = venv / 'lib/python3.14/site-packages'
        package = site / 'ai_edge_litert'
        inventory = json.loads((REPORTS / f'candidate-{name}-inventory.json').read_text())
        wheels = json.loads((REPORTS / f'candidate-{name}-wheels.json').read_text())
        record = next(r for r in wheels if r['name'] == 'ai-edge-litert')
        wheel = next((LOCAL / 'downloads').rglob(record['filename']))
        native = []
        for path in sorted(site.rglob('*.so*')):
            if not path.is_file() or path.is_symlink():
                continue
            details = subprocess.run(['readelf', '-d', str(path)], capture_output=True, text=True, check=True)
            needed = [line.split('[')[1].split(']')[0] for line in details.stdout.splitlines() if '(NEEDED)' in line]
            sonames = [line.split('[')[1].split(']')[0] for line in details.stdout.splitlines() if '(SONAME)' in line]
            native.append(dict(path=str(path.relative_to(site)), bytes=path.stat().st_size,
                               sha256=hashlib.sha256(path.read_bytes()).hexdigest(), needed=needed, sonames=sonames))
        licences = []
        with zipfile.ZipFile(wheel) as archive:
            for path in archive.namelist():
                if 'license' in path.lower() or 'notice' in path.lower():
                    data = archive.read(path)
                    licences.append(dict(path=path, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
                                         apache_2_text=b'Apache License' in data and b'Version 2.0' in data))
            members = [dict(path=i.filename, uncompressed_bytes=i.file_size, compressed_bytes=i.compress_size) for i in archive.infolist() if not i.is_dir()]
        all_files = files_under(venv)
        package_files = files_under(package)
        source = (package / 'interpreter.py').read_text()
        compiled_source = (package / 'compiled_model.py').read_text()
        report[name] = dict(installed=inventory['installed'], wheel=record,
                            all_application_wheels_bytes=sum(r['size_bytes'] for r in wheels),
                            venv_regular_file_bytes=sum(p.stat().st_size for p in all_files), venv_regular_files=len(all_files),
                            package_file_bytes=sum(p.stat().st_size for p in package_files), package_files=len(package_files),
                            native_shared_libraries=native, litert_native_libraries=[r for r in native if r['path'].startswith('ai_edge_litert/')],
                            wheel_members=members, licence_files=licences,
                            interpreter_source_sha256=hashlib.sha256(source.encode()).hexdigest(),
                            delegate_source_mentions_external_plugin_entrypoints='tflite_plugin_create_delegate' in source,
                            compiled_model_source_mentions_gpu='HardwareAccelerator' in compiled_source,
                            scope='Static readelf/filesystem/ZIP inspection only; no accelerator imports, loading or devices')
    left = {r['path'] for r in report['c']['litert_native_libraries']}
    right = {r['path'] for r in report['d']['litert_native_libraries']}
    report['native_path_changes'] = dict(added=sorted(right-left), removed=sorted(left-right))
    c_members = {r['path'].split('/',1)[1] for r in report['c']['wheel_members'] if r['path'].startswith('ai_edge_litert/')}
    d_members = {r['path'].split('/',1)[1] for r in report['d']['wheel_members'] if r['path'].startswith('ai_edge_litert/')}
    report['package_member_changes'] = dict(added=sorted(d_members-c_members), removed=sorted(c_members-d_members))
    report['limitations'] = ['Logical regular-file sizes, not filesystem allocation or Docker image size',
                             'Native DT_NEEDED inventory is not a complete third-party SBOM/licence audit',
                             'Library/interface presence does not establish accelerator compatibility']
    output.write_text(json.dumps(report, indent=2) + '\n')
    print('Static footprint and ELF/licence inventory recorded.')


if __name__ == '__main__':
    main()
