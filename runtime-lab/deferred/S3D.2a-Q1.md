# S3D.2a-Q1: Quantisation validation consistency

Status: **deferred, unresolved**. No validation changes are authorized by
S3D.2a.3a. Production adoption remains conditional on application regression
testing and an explicit resolution of this item.

The preserved S3D.2a.2 numerical evidence establishes:

- NumPy strong-scalar promotion changes float32 calculations to float64 for
  some NumPy scalar parameter types. This can alter unrounded confidences.
- Carefully adjacent configurable thresholds can consequently change decisions.
  The tested LiteRT Python float/int parameters gave exact CPU equivalence.
- Two metadata cases change from rejection to acceptance: Python 0.1 versus
  float32 0.1, and a one-float64-ULP mismatch around a float32 scale. A full
  one-float32-ULP mismatch remains rejected.
- Boolean scale `True` is accepted by the existing validator in both versions.
- `None` scale produces an uncontrolled TypeError rather than a structured
  ModelValidationError in the existing validator.

Required follow-up: define explicit, version-independent rules for scalar types,
numeric range/finiteness, duplicate quantisation metadata consistency, comparison
precision and malformed metadata errors. Preserve intentional classification
threshold behavior. Implement and review any changes separately; do not normalize
values merely to make migration comparisons pass.

Evidence (preserve unchanged):

- `../../inference-lab/results/numerical-baseline-v2.json`
- `../../inference-lab/results/numerical-candidate-a-v2.json`
- `../../inference-lab/results/candidate-a-numerical-comparison.json`
- `../reports/S3D.2a.2.md`

Python 3.13 testing repeats the same suite, distinguishing these already known
NumPy changes from additional interpreter/build effects. Matching candidate A
does not close Q1.
