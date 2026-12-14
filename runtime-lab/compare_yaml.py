"""Gate candidate C on exact synthetic B/B1 YAML semantic compatibility."""
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent / 'reports'


def main():
    control = json.loads((DIRECTORY / 's3d2a3b-yaml-b.json').read_text())
    candidate = json.loads((DIRECTORY / 's3d2a3b-yaml-b1.json').read_text())
    fields = ['cases', 'source_function_sha256', 'compiled_extension', 'all_expectations_passed']
    report = dict(semantic_equal=all(control[k] == candidate[k] for k in fields),
                  all_expectations_passed=control['all_expectations_passed'] and candidate['all_expectations_passed'],
                  cases=len(control['cases']), dump_bytes_equal=control['dumps'] == candidate['dumps'],
                  compared_fields=fields, changes={'PyYAML': ['6.0.2', '6.0.4']})
    target = DIRECTORY / 's3d2a3b-yaml-gate.json'
    assert not target.exists()
    target.write_text(json.dumps(report, indent=2) + '\n')
    assert report['semantic_equal'] and report['all_expectations_passed'], report
    print(json.dumps(report))


if __name__ == '__main__':
    main()
