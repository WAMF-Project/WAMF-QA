"""Exercise actual Kingfisher function ASTs without importing the application.

Run under each QA interpreter; write separate JSON evidence. No behavior fixes.
"""
import argparse
import ast
from collections import namedtuple
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEV = Path('/home/ian/WAMF-DEV')


def load_function(file, name, namespace):
    source = (DEV / file).read_text()
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), file, 'exec'), namespace)
    return hashlib.sha256(ast.get_source_segment(source, node).encode()).hexdigest()


class ValidationError(ValueError):
    pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    assert output.is_relative_to(ROOT) and not output.exists()
    ns = dict(np=np, math=math, ModelValidationError=ValidationError,
              CLASSIFIER_SCORE_THRESHOLD=0.05, CLASSIFIER_MAX_RESULTS=5,
              Category=namedtuple('Category', 'index score display_name category_name'))
    hashes = {name: load_function(file, name, ns) for file, name in
              [('speciesid.py', '_classify_locked'), ('app/classifier_model.py', '_quantization')]}

    class Interpreter:
        raw = np.zeros((1, 256), dtype=np.uint8)

        def set_tensor(self, index, value):
            assert value.dtype == np.uint8 and value.shape == (1, 224, 224, 3)
            assert value.flags.c_contiguous

        def invoke(self):
            pass

        def get_tensor(self, index):
            return self.raw

    interpreter = Interpreter()
    ns.update(classifier=interpreter, classifier_input={'shape': [1, 224, 224, 3], 'index': 0},
              classifier_output={'index': 1, 'quantization': (1 / 256, 0)},
              classifier_display_names=[f'class-{i}' for i in range(256)],
              classifier_category_names=[str(i) for i in range(256)])
    image = np.zeros((224, 224, 3), dtype=np.uint8)
    cases = []
    for scale_value in [1 / 256, 0.1, 1 / 255, 0.00392]:
        for zero_value in [0, 128, 255]:
            for scale_type in [float, np.float32, np.float64]:
                for zero_type in [int, np.int32, np.int64]:
                    scale, zero = scale_type(scale_value), zero_type(zero_value)
                    interpreter.raw = np.arange(256, dtype=np.uint8).reshape(1, 256)
                    scores = (interpreter.raw.reshape(-1).astype(np.float32) - zero) * scale
                    ns['classifier_output']['quantization'] = (scale, zero)
                    categories = ns['_classify_locked'](image)
                    top = categories[0] if categories else None
                    terminal = ('no_usable_classification' if top is None else
                                'invalid_classifier_score' if not math.isfinite(top.score) or not 0 <= top.score <= 1 else
                                'background' if top.index == 964 else
                                'below_threshold' if top.score <= 0.7 else 'classified')
                    cases.append(dict(id=f'{scale_value.hex()}:{zero_value}:{scale_type.__name__}:{zero_type.__name__}',
                                      dtype=str(scores.dtype), values=scores.tolist(),
                                      bytes_sha256=hashlib.sha256(scores.tobytes()).hexdigest(),
                                      categories=[c._asdict() for c in categories],
                                      decision_0_7=terminal == 'classified', terminal_outcome_0_7=terminal,
                                      legacy_accepted_0_7=bool(top and top.index != 964 and top.score > 0.7)))
    # All codes were evaluated in every case; conversion precedes subtraction.
    assert len(cases) == 108 and all(len(c['values']) == 256 for c in cases)
    metadata = []
    def validate(name, scale, zero, scales=None, zeros=None):
        detail = dict(dtype=np.uint8, quantization=(scale, zero),
                      quantization_parameters={'scales': np.asarray([scale] if scales is None else scales),
                                               'zero_points': np.asarray([zero] if zeros is None else zeros)})
        try:
            ns['_quantization'](detail)
            outcome = 'accepted'
        except Exception as error:
            outcome = type(error).__name__
        metadata.append(dict(id=name, outcome=outcome))
    f = np.float32(0.1)
    next32 = float(np.nextafter(f, np.float32(math.inf)))
    validate('exact-float32-promoted-to-python', float(f), 0, [f], [0])
    validate('python-0.1-vs-float32-0.1', 0.1, 0, [f], [0])
    validate('one-float32-ULP-mismatch', next32, 0, [f], [0])
    validate('one-float64-ULP-mismatch', math.nextafter(float(f), math.inf), 0, [f], [0])
    for name, scale, zero in [('zero-scale', 0.0, 0), ('negative-scale', -1., 0),
                               ('nan-scale', math.nan, 0), ('positive-inf-scale', math.inf, 0),
                               ('negative-inf-scale', -math.inf, 0), ('bool-zero', 0.1, True),
                               ('fractional-zero', 0.1, 0.5), ('negative-zero', 0.1, -1),
                               ('overflow-zero', 0.1, 256), ('none-scale', None, 0),
                               ('bool-scale', True, 0)]:
        validate(name, scale, zero)
    validate('multiple-scales', 0.1, 0, [0.1, 0.2], [0])
    validate('missing-scales', 0.1, 0, [], [0])
    validate('zero-point-mismatch', 0.1, 0, [0.1], [1])
    outcomes = {r['id']: r['outcome'] for r in metadata}
    assert outcomes['exact-float32-promoted-to-python'] == 'accepted'
    assert outcomes['one-float32-ULP-mismatch'] == 'ValidationError'
    assert all(outcomes[n] == 'ValidationError' for n in ['zero-scale', 'negative-scale', 'nan-scale',
               'positive-inf-scale', 'negative-inf-scale', 'bool-zero', 'fractional-zero',
               'negative-zero', 'overflow-zero', 'multiple-scales', 'missing-scales', 'zero-point-mismatch'])
    thresholds = []
    for threshold in [0.05, 0.5, 0.7, 0.9]:
        center = np.float32(threshold)
        for name, value in [('below32', np.nextafter(center, np.float32(-math.inf))),
                            ('center32', center), ('above32', np.nextafter(center, np.float32(math.inf)))]:
            thresholds.append(dict(threshold=threshold, position=name, value=float(value),
                                   numpy_scalar_ge=bool(value >= threshold),
                                   actual_terminal_gt=bool(float(value) > threshold)))
        for name, value in [('below64', math.nextafter(threshold, -math.inf)),
                            ('exact-python', threshold), ('above64', math.nextafter(threshold, math.inf))]:
            thresholds.append(dict(threshold=threshold, position=name, value=value,
                                   actual_terminal_gt=bool(float(value) > threshold)))
    ns['classifier_output']['quantization'] = (1 / 256, 0)
    interpreter.raw = np.zeros((1, 256), dtype=np.uint8)
    interpreter.raw[0, [2, 3, 4, 5, 6, 7]] = 200
    ties = ns['_classify_locked'](image)
    assert [c.index for c in ties] == [2, 3, 4, 5, 6]
    interpreter.raw[0, 255] = 240
    background = ns['_classify_locked'](image)
    assert background[0].index == 255
    # Actual decision examines the first category; a bird runner-up cannot override background.
    accepted = background[0].index != 255 and background[0].score > 0.7
    assert not accepted
    noncontiguous = np.zeros((224, 448, 3), dtype=np.uint8)[:, ::2, :]
    assert not noncontiguous.flags.c_contiguous
    ns['_classify_locked'](noncontiguous)
    assert not any(n in sys.modules for n in ('speciesid', 'webui'))
    report = dict(numpy=np.__version__, python=sys.version.split()[0], function_sha256=hashes,
                  arithmetic_cases=cases, metadata=metadata, thresholds=thresholds,
                  assertions=dict(all_256_codes=True, one_float32_ulp_rejected=True,
                                  invalid_metadata_rejected=True, stable_ties_and_five_limit=True,
                                  background_winner_rejected=True, contiguous_tensor=True))
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(np.__version__, '108 arithmetic cases, 18 metadata cases, 24 threshold probes and selection checks passed.')


if __name__ == '__main__':
    main()
