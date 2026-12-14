# S3D.2a.2 — NumPy 2 compatibility validation

## A. Candidate environment and inventory

Candidate A is isolated at `.runtime-lab/venvs/candidate-a-py312`. System CPython
3.12.3 (GCC 13.3.0), pip 26.2.2, LiteRT 2.3.0 and all other production versions
are unchanged. The only version difference from the QA baseline is NumPy
1.26.4 -> **2.5.5**. Neither B nor C was installed.

The existing candidate A production manifest was used without edits. The complete
closure is 38 production distributions plus pip. Full versions/build/native import
results are in `candidate-a-inventory.json`; the asserted diff is in
`candidate-a-dependency-diff.json`.

| Installed distribution | Version |
|---|---|
| ai-edge-litert | 2.3.0 |
| aiodns | 4.0.4 |
| aiohappyeyeballs | 2.7.1 |
| aiohttp | 3.14.5 |
| aiosignal | 1.4.0 |
| APScheduler | 3.11.3 |
| attrs | 26.1.0 |
| backports.strenum | 1.2.8 |
| blinker | 1.9.0 |
| certifi | 2026.10.23 |
| cffi | 2.1.1 |
| charset-normalizer | 3.5.1 |
| click | 8.5.0 |
| Flask | 3.1.3 |
| flatbuffers | 25.12.19 |
| frozenlist | 1.8.0 |
| idna | 3.20 |
| itsdangerous | 2.2.0 |
| Jinja2 | 3.1.6 |
| MarkupSafe | 3.0.3 |
| ml_dtypes | 0.5.4 |
| multidict | 7.2.1 |
| numpy | 2.5.5 |
| paho-mqtt | 2.1.0 |
| pillow | 13.0.0 |
| pip | 26.2.2 |
| propcache | 0.5.4 |
| protobuf | 7.36.2 |
| pycares | 5.2.1 |
| pycparser | 3.12 |
| PyYAML | 6.0.2 |
| requests | 2.34.2 |
| tqdm | 4.70.1 |
| typing_extensions | 4.16.0 |
| tzdata | 2026.5 |
| tzlocal | 5.4.4 |
| urllib3 | 2.8.0 |
| Werkzeug | 3.1.9 |
| yarl | 1.25.1 |

## B. Installation and consistency

37 previously verified wheels were reused with SHA-256 rechecking. The exact
NumPy artifact is `numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl` with SHA-256
`704d819265e5d1064d932968e9ee85fff2103ccc78c05b878c06943ba27b8507`. It was checked against current PyPI release metadata.
No source builds or additional dependency changes occurred. An offline resolver
dry run succeeded; the hash lock then installed offline with `--require-hashes`.
`pip check`: **No broken requirements found.**. All 16 native imports passed, followed by real
model allocation/inference under NumPy 2.5.5. No installation conflict or native
ABI failure was observed. The constrained pip wheel also matches all 452 installed
pip package files in candidate A. No test/auditing packages were added to the venv.

Artifacts: `candidate-a-wheels.json`, `candidate-a-inventory.json`,
`../manifests/candidate-a-linux-x86_64-cp312.lock.txt`. Private resolver/install
reports and logs remain in `.runtime-lab/evidence/s3d2a2/`.
Publisher HTTPS metadata and artifact hashes were checked; independent build
attestations were not verified. Reused wheels retain their prior provenance.

## C. Synthetic inference comparison

The unchanged bundled model/labels, six deterministic PNG fixtures, RGB conversion,
default direct resize, uint8 tensors, float32 dequantization, stable ranking,
0.05 inclusive filter, five-result limit and background index 964 were retained.
Interpreter: four threads, default CPU XNNPACK, no external accelerator delegate.
Each image receives four warmups and fifteen measured invocations.

Candidate A exactly matches the immutable S3D.2a.1 baseline on all six synthetic
inputs: image/tensor hashes, model/label hashes, input/output contracts and
quantization, raw uint8 tensors, every unrounded confidence, dtype, rankings,
returned categories and threshold/background decisions. No numerical tolerance
was used. Confidence comparisons use exact serialized values, not rounded displays.

Across the final six serial runs (three per environment), all 15 fixtures also
match exactly, with identical output on all 19 invocations per worker. This is
90 fixture-run records and 1710 native invocations in the final paired experiment.
Earlier exploratory runs were retained privately and excluded from final timings.

## D. NumPy-specific numerical regression

The standalone test compiles the actual ASTs of Kingfisher's `_classify_locked`
and `_quantization`, with synthetic dependencies; it does not import/start WAMF.
Source-function hashes match between environments. Each environment evaluated:

- 108 cases covering every uint8 code (27,648 code evaluations), four scales,
  three zero points, Python float/NumPy float32/float64 scales and Python
  int/NumPy int32/int64 zero points.
- 18 quantization metadata cases, including nonfinite/invalid values, malformed
  arrays and float32/float64 ULP mismatches.
- 24 threshold probes immediately below/at/above thresholds, stable ties,
  the five-result boundary, background rejection and noncontiguous input handling.

All 12 cases using Python float/int parameters matched exactly, as did the actual
LiteRT corpus. The tested LiteRT Interpreter returns **Python float/int** scalar
quantization parameters in both environments.

Observed differences, retained without normalization:

1. **84/108 cases change float32 -> float64** with strong NumPy scalar parameters.
   63 full confidence vectors change numerically; 42 returned category-score lists
   differ. The largest tested absolute difference is
   1.1444091789769573e-06.
   These are expected promotion changes, not display-only differences.
2. Default 0.7 terminal decisions remain equal in the matrix, but deliberately
   adjacent configurable thresholds demonstrate potential changes with strong
   scalar metadata. For example, confidence changes from
   **0.49803924560546875** to **0.4980392156862745**;
   at threshold **0.49803923064587163**, acceptance changes from
   true to false. This was not observed with the tested native parameter types.
3. Two metadata consistency cases change from rejection to acceptance:
   Python 0.1 compared with float32 0.1, and a one-float64-ULP mismatch around a
   float32 scale. A full one-float32-ULP mismatch is still rejected. This weakens
   strict equality validation for those crafted metadata values; it is a real
   behavioral difference requiring an explicit policy before general promotion.
4. Direct NumPy scalar comparisons at 0.7/0.9 change, but terminal classification
   first converts the confidence to Python float. The actual terminal comparisons
   in these probes remain unchanged. The inclusive 0.05 filter was preserved.
5. Existing validator edge behavior is unchanged: boolean scale `True` is accepted;
   `None` scale raises TypeError instead of ModelValidationError. Enumerated zero,
   negative, nonfinite scales, invalid zero points and malformed arrays are rejected.
   These are existing validation issues, not newly introduced NumPy defects.

See `../../inference-lab/results/candidate-a-numerical-comparison.json` and the
full `numerical-*-v2.json` files. No Kingfisher source behavior was changed.
Upstream explanation: https://numpy.org/neps/nep-0050-scalar-promotion.html

## E. Local positive corpus

Four visibly identified species and an empty scene were obtained from existing
local videos. No external image/model downloads occurred. Full frames and fixed
bird crops are retained, giving nine local images plus six synthetic images.
Labels were assigned by visual inspection, not expert dataset annotation.
Every selected example is retained, including low confidence/misclassified frames.
This tiny selected corpus is not an accuracy benchmark.

All image/source bytes and rights-unverified media stay Git-ignored. The reviewable
`../../inference-lab/corpus-s3d2a2.json` records anonymous source IDs, complete video
SHA-256, requested timestamps, actual decoded first-frame PTS, extraction settings,
full-frame hashes, crop boxes and final image hashes. Private records retain exact
source paths and commands. `copyts/showinfo` independently verified each first
frame and produced PNG bytes identical to the original extraction.

| Fixture | Source | Requested seconds | Original PTS seconds | Crop XYXY |
|---|---|---|---|---|
| blue-tit-full | source01 | 240 | 240.033 | None |
| blue-tit-crop | source01 | 240 | 240.033 | [470, 150, 650, 340] |
| great-tit-full | source01 | 300 | 300.033 | None |
| great-tit-crop | source01 | 300 | 300.033 | [150, 160, 460, 350] |
| robin-full | source02 | 420 | 420.016 | None |
| robin-crop | source02 | 420 | 420.016 | [340, 120, 550, 310] |
| magpie-full | source03 | 120 | 120.02 | None |
| magpie-crop | source03 | 120 | 120.02 | [160, 0, 380, 175] |
| empty-feeder-full | source01 | 0 | 5.73301 | None |

The first frame at requested zero has source PTS 5.73301; seek offsets and original
PTS are deliberately recorded separately.

At test threshold 0.7, baseline and candidate give identical results:

| Fixture | Top predicted scientific name | Exact confidence | Decision |
|---|---|---|---|
| blue-tit-full | Picoides pubescens | 0.40625 | below_threshold |
| blue-tit-crop | Cyanistes caeruleus | 0.796875 | classified |
| great-tit-full | Cyanocitta cristata | 0.16796875 | below_threshold |
| great-tit-crop | Parus major | 0.9375 | classified |
| robin-full | Erithacus rubecula | 0.2265625 | below_threshold |
| robin-crop | Erithacus rubecula | 0.76953125 | classified |
| magpie-full | Quiscalus mexicanus | 0.17578125 | below_threshold |
| magpie-crop | Pica pica | 0.3671875 | below_threshold |
| empty-feeder-full | Passer domesticus | 0.1796875 | below_threshold |

Blue Tit, Great Tit and Robin crops correctly exceed 0.7. Magpie crop ranks Pica
pica first but stays below 0.7. Full-frame errors and empty-scene rejection are
unchanged by NumPy. Do not claim a validated above-threshold Magpie classification
or general bird accuracy from this experiment.

## F. Performance and process memory

Final order: baseline-candidate-candidate-baseline-baseline-candidate. Same 15
images and method in all runs, three runs/environment, 675 measured invocations
per environment. Final timing includes frozen Category construction matching
Kingfisher. P95 is nearest rank. Steady-state end-to-end includes decode, RGB,
resize, input/tensor set, invoke, tensor get, dequantization, ranking, filtering,
category creation and threshold decision; native import/allocation are separate.

| Metric, ms | Baseline median | Candidate median | Baseline P95 | Candidate P95 |
|---|---|---|---|---|
| Model invoke | 3.461686 | 3.462767 | 3.569511 | 3.593177 |
| PNG decode/RGB/resize/tensor | 2.065533 | 2.088524 | 26.970948 | 26.043658 |
| Dequantize/rank/filter/categories/decision | 1.181095 | 0.201814 | 1.252213 | 0.231088 |
| End-to-end classification | 6.695798 | 5.766543 | 31.659604 | 29.808862 |

Invocation differs by approximately 0.001 ms and has no meaningful measured change.
Preprocessing differences are small relative to variation. Postprocessing is
consistently lower: baseline per-run medians range
1.173230–1.184124 ms,
candidate 0.201506–0.202230 ms.
The observed end-to-end reduction is consistent with that postprocessing result;
it is not a faster LiteRT model-invocation claim.

Median reported worker peak RSS: baseline **71516 KiB**,
candidate **66144 KiB**. Maximum observed peaks:
85044 and 79740 KiB respectively.
Current RSS and all samples are in the JSON. These are fresh inference-worker
measurements, not total WAMF/service memory.

Host: Intel(R) Core(TM) i5-8500 CPU @ 3.00GHz, 6 available CPUs.
One-minute load samples range 0.647–1.254;
aggregate CPU busy across runs ranges 25.3–30.5%.
Existing services remained running; no CPU isolation, governor or affinity changes
were made. Mixed PNG sizes dominate upper-tail preprocessing. These observations
are limited to this host, corpus and harness, not a production throughput guarantee.

## G. Dependency security

Existing separate tool `/home/ian/tools/security-audit-venv/bin/pip-audit` version **2.10.1** audited all
**39 installed distributions**, including pip, against current PyPI advisories.
Exit status 0; **zero known advisories, zero skipped packages**. Audit names/versions
were asserted equal to the complete candidate inventory. No auditing tool was
installed in candidate A. See `candidate-a-audit.json` and
`candidate-a-security-summary.json` for time/scope.

The generic --no-deps warning concerns audit input guidance; the complete installed
closure was explicitly supplied and application installation used hashes. This
audit does not cover unknown vulnerabilities, OS/native-library SBOMs or prove
safety of all model parsers. No unresolved package advisory was reported.

## H. Behavioral concerns

The tested native CPU pipeline is exactly equivalent. Strong-scalar promotion and
two crafted metadata acceptance changes prevent claiming universal equivalence
for arbitrary parameter types. Invalid-metadata policy should be explicitly
reviewed before production adoption. Existing boolean/None scale issues should
be tracked without describing them as NumPy regressions. No fixes were applied.

## I. Files created/modified

Modified QA-only files: `runtime-lab/README.md`, `inference-lab/README.md`, and
`inference-lab/cpu_baseline.py`. New sources: `runtime-lab/stage2_prepare.py`,
`inference-lab/numerical_regressions.py`, `inference-lab/compare_numerical.py`,
`inference-lab/local_corpus.py`, `inference-lab/compare_candidate_a.py`.
New evidence includes the hash lock, installed-inventory audit manifest, corpus
metadata and sanitized inventory/audit/comparison/results/report files.
Environments, downloads, private source paths, video frames, contact sheets,
raw extraction logs and exploratory results remain in ignored `.runtime-lab/`.

## J. Protected integrity

Before/after SHA-256 checks match: 299 tracked DEV files, 5629 regular DEV venv
files, 4541 regular QA baseline venv files, 20 MediaMTX component files, all five
source videos, and all captured baseline evidence/manifests. Original QA baseline
results were not overwritten. Pre-existing DEV AGENTS.md changes remain intact.
WAMF service PID 878/start time is unchanged; systemd MediaMTX remains inactive.
The local feed API confirms birdtest and birdtest2 stopped. No RTSP playback,
service/container restart, live application execution, multiprocessing change,
Coral/CUDA/OpenVINO work, B/C installation, commit or push occurred.

Two controller tests pass (real timeout/reaping and path containment). Source AST
parsing and Ruff 0.17.3 F checks pass. This stage did not install test tools into
candidate A or run the full application suite. See `s3d2a2-validation.json`.

## K. Recommendation

**Accept NumPy 2.5.5 for continued migration validation of the tested CPU pipeline.**
It is installable with the unchanged LiteRT/dependency stack, native inference
works, and tested classifications are exactly equal. Production promotion remains
conditional on application regression testing and an explicit decision on strict
quantization metadata validation. Do not call it an unconditional behavioral drop-in
for every possible scalar/metadata combination.

## L. Proposed S3D.2a.3

After approval, validate candidate B (Python 3.13.18, NumPy 2.5.5, LiteRT 2.3.0)
with the same frozen artifacts and comparison methodology. Hold other pins fixed,
including PyYAML 6.0.2. Keep metadata-validation hardening as a distinct reviewed
change/test decision before production promotion. Do not combine it with LiteRT,
Python 3.14 or multiprocessing modernization. Candidate C remains the later
preferred Python 3.14 target.

Reproduction commands are in the two component READMEs. Existing evidence runners
refuse overwrites or explicitly reuse completed measurements; choose new output
names for genuinely new independent runs. Work stops here pending approval.
