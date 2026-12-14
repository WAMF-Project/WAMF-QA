"""Compare the unchanged numerical suite against primary and secondary controls."""
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent / 'results'


def main():
    control = json.loads((DIRECTORY / 'numerical-candidate-a-v2.json').read_text())
    candidate = json.loads((DIRECTORY / 'numerical-candidate-b.json').read_text())
    original = json.loads((DIRECTORY / 'numerical-baseline-v2.json').read_text())
    keys = [key for key in control if key != 'python']
    differences = {key: control[key] != candidate[key] for key in keys}
    assert not any(differences.values()), differences
    result = dict(primary_control='candidate A: Python 3.12.3 / NumPy 2.5.5',
                  candidate='candidate B: Python 3.13.18 / NumPy 2.5.5',
                  exact_primary_fields={key: not value for key, value in differences.items()},
                  arithmetic_cases=108, codes_per_case=256, metadata_cases=18, threshold_probes=24,
                  new_python_specific_differences=[],
                  secondary_original_baseline_changes={key: original[key] != candidate[key] for key in keys if key != 'numpy'},
                  q1_status='deferred; unchanged known NumPy 2 differences and existing validation issues')
    target = DIRECTORY / 'candidate-b-numerical-comparison.json'
    if target.exists():
        assert json.loads(target.read_text()) == result, 'Do not overwrite differing evidence'
    else:
        target.write_text(json.dumps(result, indent=2) + '\n')
    print('All numerical fields equal candidate A except recorded Python version; Q1 remains open.')


if __name__ == '__main__':
    main()
