"""Compare unchanged numerical suite outputs against B, retaining Q1 evidence."""
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent / 'results'


def main():
    reference = json.loads((DIRECTORY / 'numerical-candidate-b.json').read_text())
    report = {}
    for name in ['b1', 'c']:
        candidate = json.loads((DIRECTORY / f'numerical-candidate-{name}.json').read_text())
        fields = {k: reference[k] == candidate[k] for k in reference if k != 'python'}
        assert set(reference) == set(candidate)
        report[name] = dict(exact_fields_except_python=fields, all_equal=all(fields.values()),
                            arithmetic_cases=108, codes_per_case=256, metadata_cases=18, threshold_probes=24,
                            q1='Open; previous NumPy 2 differences and validation concerns unchanged')
    output = DIRECTORY / 's3d2a3b-numerical-comparison.json'
    assert not output.exists()
    output.write_text(json.dumps(report, indent=2) + '\n')
    assert all(r['all_equal'] for r in report.values()), report
    print('Both candidates exactly match B except recorded Python version; Q1 remains open.')


if __name__ == '__main__':
    main()
