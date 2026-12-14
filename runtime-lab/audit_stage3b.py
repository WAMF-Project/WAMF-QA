"""Audit installed inventories with the pre-existing separate security tooling."""
import datetime
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
TOOL = Path('/home/ian/tools/security-audit-venv/bin/pip-audit')


def main():
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', TMPDIR=str(LOCAL / 'tmp'))
    version = subprocess.check_output([str(TOOL), '--version'], env=env, text=True).strip()
    assert TOOL.resolve().is_file() and version == 'pip-audit 2.10.1'
    summary = {}
    for name in ['b1', 'c']:
        manifest = ROOT / f'runtime-lab/manifests/candidate-{name}-installed-inventory.txt'
        output = ROOT / f'runtime-lab/reports/candidate-{name}-audit.json'
        assert not output.exists()
        command = [str(TOOL), '-r', str(manifest), '--no-deps', '--disable-pip', '--strict', '-s', 'pypi',
                   '--progress-spinner', 'off', '--timeout', '10', '--cache-dir', str(LOCAL / 'cache/audit-s3d2a3b'),
                   '-f', 'json', '-o', str(output)]
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=300)
        (LOCAL / f'evidence/s3d2a3b/audit-{name}.stderr').write_text(result.stderr)
        data = json.loads(output.read_text())
        norm = lambda text: text.lower().replace('_', '-').replace('.', '-')
        expected = {norm(line.split('==')[0]): line.split('==')[1] for line in manifest.read_text().splitlines()}
        covered = {norm(d['name']): d.get('version') for d in data['dependencies'] if 'skip_reason' not in d}
        skipped = [d for d in data['dependencies'] if 'skip_reason' in d]
        advisories = [dict(package=d['name'], advisory=v) for d in data['dependencies'] for v in d.get('vulns', [])]
        summary[name] = dict(tool=str(TOOL), resolved_tool=str(TOOL.resolve()), version=version,
                             checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), returncode=result.returncode,
                             inventory_count=len(expected), covered_count=len(covered), exact_inventory_coverage=expected == covered,
                             skipped=skipped, advisories=advisories)
        assert result.returncode in (0, 1), result.stderr
        assert expected == covered and not skipped
        print(name, 'coverage', len(covered), 'advisories', len(advisories), flush=True)
    target = ROOT / 'runtime-lab/reports/s3d2a3b-security-summary.json'
    assert not target.exists()
    summary['limitations'] = ['Published Python-package advisories only', 'Interpreter/OS/bundled native libraries not audited', 'Unknown vulnerabilities not detected']
    target.write_text(json.dumps(summary, indent=2) + '\n')


if __name__ == '__main__':
    main()
