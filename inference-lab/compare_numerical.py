"""Classify observed NumPy differences without tolerances or changing behavior."""
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent / 'results'


def main():
    baseline = json.loads((DIRECTORY / 'numerical-baseline-v2.json').read_text())
    candidate = json.loads((DIRECTORY / 'numerical-candidate-a-v2.json').read_text())
    assert baseline['function_sha256'] == candidate['function_sha256']
    differences = []
    hypothetical = []
    for a, b in zip(baseline['arithmetic_cases'], candidate['arithmetic_cases']):
        assert a['id'] == b['id']
        if a != b:
            differences.append(dict(id=a['id'], baseline_dtype=a['dtype'], candidate_dtype=b['dtype'],
                                    max_absolute_difference=max(abs(x - y) for x, y in zip(a['values'], b['values'])),
                                    values_exactly_equal=a['values'] == b['values'], categories_exactly_equal=a['categories'] == b['categories'],
                                    default_threshold_decision_equal=a['decision_0_7'] == b['decision_0_7']))
        if a['categories'] and b['categories']:
            old, new = a['categories'][0]['score'], b['categories'][0]['score']
            if old != new and 0 < old <= 1 and 0 < new <= 1:
                threshold = (old + new) / 2
                hypothetical.append(dict(case=a['id'], old_confidence=old, new_confidence=new,
                                         illustrative_threshold=threshold, old_gt=old > threshold, new_gt=new > threshold,
                                         qualification='NumPy scalar metadata and a deliberately adjacent configurable threshold; not observed with tested LiteRT Python scalars'))
    python_cases = [(a, b) for a, b in zip(baseline['arithmetic_cases'], candidate['arithmetic_cases'])
                    if a['id'].endswith(':float:int')]
    assert len(python_cases) == 12 and all(a == b for a, b in python_cases)
    metadata = [dict(id=a['id'], baseline=a['outcome'], candidate=b['outcome'])
                for a, b in zip(baseline['metadata'], candidate['metadata']) if a != b]
    thresholds = [dict(baseline=a, candidate=b) for a, b in zip(baseline['thresholds'], candidate['thresholds']) if a != b]
    report = dict(arithmetic_case_count=108, codes_per_case=256, python_scalar_cases_exact=12,
                  dtype_or_value_changes=differences, confidence_category_changes=sum(not d['categories_exactly_equal'] for d in differences),
                  default_threshold_decision_changes=sum(not d['default_threshold_decision_equal'] for d in differences),
                  metadata_changes=metadata, scalar_threshold_changes=thresholds,
                  illustrative_configurable_threshold_changes=hypothetical,
                  existing_validation_issues=[dict(id=a['id'], outcome=a['outcome']) for a in baseline['metadata']
                                              if a['id'] in ['bool-scale', 'none-scale']],
                  conclusions=['Strong NumPy scalar promotion differences are expected; Python float/int cases are exact.',
                               'Two metadata consistency checks change from rejection to acceptance; not merely display changes.',
                               'One float32 ULP mismatch remains rejected; smaller mismatches can be masked.',
                               'Direct NumPy scalar threshold probes differ, but actual terminal decisions convert to Python float.',
                               'No Kingfisher behavior was changed to normalize these differences.'])
    (DIRECTORY / 'candidate-a-numerical-comparison.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Arithmetic changes:', len(differences), '; category value changes:', report['confidence_category_changes'],
          '; metadata acceptance changes:', len(metadata), '; Python-scalar cases all exact.')


if __name__ == '__main__':
    main()
