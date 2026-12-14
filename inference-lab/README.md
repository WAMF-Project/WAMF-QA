# Standalone inference experiments

The current static-image CPU/Coral web laboratory is documented in
[LABORATORY.md](LABORATORY.md); results are in
[reports/S3D.2b.2.md](reports/S3D.2b.2.md).

The earlier baseline work below records a CPU classification baseline without importing WAMF,
opening its database, contacting Frigate/MQTT, or starting MediaMTX playback.
There is no coupling to the MediaMTX test-feed application. The historical baseline sections describe their original CPU-only scope; the
separate object-detection laboratory now supports the original Coral Edge TPU.
CUDA and RTSP remain future work.

## CPU baseline

Run from the repository root after preparing the documented baseline venv:

```sh
/usr/bin/python3.12 -B inference-lab/cpu_baseline.py
```

An explicit QA-owned venv can be selected with `--python`; this baseline harness
checks Python 3.12, NumPy 1.26.4 and LiteRT 2.3.0. Candidate combinations are not
installed or executed by this stage. A later comparison should write a separate
result file rather than overwrite this baseline.
The controller refuses an existing output file; use `--output` for a repeat.

The controller uses only Python's standard library. It copies the existing
bundled model read-only from DEV after checking its known SHA-256, and uses
`fixtures.json` plus the documented pixel formulas in `cpu_baseline.py` to
generate six synthetic PNG images. Generated images/model bytes remain in the
ignored `.runtime-lab/`; no private camera images or unverified downloads are
used. The gradient reproduces Kingfisher's existing synthetic regression input.

Each native inference worker runs in its own process group with a 45-second
controller timeout, kill/reap cleanup on failure, and Linux parent-death SIGKILL.
The worker initializes a CPU Interpreter with **four threads**. It preserves
Pillow RGB conversion and direct default-resampling resize to 224x224, raw uint8
input, uint8 output, float32 dequantization, stable descending score ranking,
the inclusive 0.05 prefilter, five-result limit, background index 964, and strict
`score > threshold` acceptance. It never falls through from a background winner
to a lower-ranked species.

`results/baseline-cpu-py312.json` contains every raw output code, confidence and
rank, plus input/output quantization, label hashes, input-image/tensor hashes,
threshold decisions and timing samples. Timing measures `invoke()` separately
from decoding and allocation: four warmup invocations (including first invoke)
and fifteen measured invocations. All nineteen outputs must match exactly.
The gradient must reproduce background confidence 0.92578125.

These are synthetic contract/determinism measurements, not species accuracy
measurements or a controlled performance benchmark. All current fixture winners
are background. A later approved labelled image corpus is needed for accuracy
and positive species-decision comparisons. No model conversion is performed.

## S3D.2a.2 — NumPy comparison and local corpus

The harness accepts `--numpy-version 2.5.5` for the separate candidate A venv.
It records actual version assertions and native parameter types; model, labels,
RGB/default direct resize, four interpreter threads, CPU delegate, four warmup
and fifteen measured invocations remain fixed. No live WAMF modules are imported.

Local corpus exploration/extraction used:

```sh
.runtime-lab/venvs/baseline-py312/bin/python -B inference-lab/local_corpus.py scout
.runtime-lab/venvs/baseline-py312/bin/python -B inference-lab/local_corpus.py scout --dense
.runtime-lab/venvs/baseline-py312/bin/python -B inference-lab/local_corpus.py build
.runtime-lab/venvs/baseline-py312/bin/python -B inference-lab/local_corpus.py timestamps
```

The build step refuses an existing corpus manifest. It selects visibly identified
Blue Tit, Great Tit, Robin and Magpie frames plus an empty scene. Full frames and
fixed crops are retained: nine local fixtures total. `corpus-s3d2a2.json` records
anonymous source IDs, complete video hashes, requested seek timestamps, frame
hashes, crop boxes and PNG hashes. Exact source paths/FFmpeg commands stay in
ignored `.runtime-lab/corpus-s3d2a2/scout*-private.json`. Seeking is FFmpeg accurate
input seek to the requested seconds. A `copyts/showinfo` extraction independently
records original first-frame PTS and verifies its PNG bytes match the original
extraction. Requested seek time and original PTS are distinct, especially at the
beginning of a video. All extraction was offline, CPU-only; video bytes were not changed.
Images/frames and contact sheets are ignored because redistribution rights are
unverified. Visual annotations are not an expert-labelled accuracy dataset.

The numerical probes run the actual ASTs of Kingfisher's `_classify_locked` and
`_quantization` functions, supplying only NumPy, math, synthetic tensors and
standalone categories. They never import/start WAMF. Source-function hashes are
recorded. These commands produce the final numerical evidence:

```sh
.runtime-lab/venvs/baseline-py312/bin/python -B inference-lab/numerical_regressions.py \
  --output inference-lab/results/numerical-baseline-v2.json
.runtime-lab/venvs/candidate-a-py312/bin/python -B inference-lab/numerical_regressions.py \
  --output inference-lab/results/numerical-candidate-a-v2.json
/usr/bin/python3.12 -B inference-lab/compare_numerical.py
/usr/bin/python3.12 -B inference-lab/test_controller.py
```

Evidence files are not overwritten by the numerical runner. For a repeat, use
new output names and point the comparison at those names. The small arithmetic
fixture has 256 classes; its normal simulated background is the Kingfisher index
964 outside that fixture. A separate background selection probe uses 255 as its
background to verify the same first-category rejection rule. Invalid-probability
matrix cases distinguish the legacy threshold rule from terminal score validation.

Full paired comparison and timing:

```sh
/usr/bin/python3.12 -B inference-lab/compare_candidate_a.py
```

This serial runner uses the existing six synthetic fixtures plus nine local
fixtures in B-A-A-B-B-A order (B = preserved dependency baseline, A = candidate).
Final timing outputs have `-v2` in their names, including frozen category object
construction matching Kingfisher. Earlier exploratory outputs are retained in
ignored `.runtime-lab/evidence/s3d2a2/exploratory/`, not used as the final benchmark.
Existing run files are reused on rerun; to obtain
a new independent benchmark, select new output filenames rather than confuse a
re-summary with new measurements.

Every run executes nineteen invocations per image and asserts exact determinism.
Three runs per environment yield 675 measured invocations each. Exact raw tensors,
confidences, rankings, decisions and hashes are compared without tolerances.
All non-timing synthetic fields also match the preserved S3D.2a.1 baseline.

Performance samples separate PNG decode/RGB/resize/input construction, invoke,
dequantization/ranking/filtering/category construction/decision, and their full
classification total including tensor set/get. Allocation/imports are excluded
from steady-state totals. P95 uses nearest rank. Worker peak/current resident
memory, system load and CPU activity are recorded. Live services remain running;
no CPU isolation or affinity changes were made. Mixed full-frame/crop timings
must not be presented as a general production throughput benchmark.

See `results/candidate-a-comparison.json` and
`results/candidate-a-numerical-comparison.json` for exact comparisons. The latter
preserves scalar-promotion and metadata acceptance differences without fixing or
normalizing Kingfisher behavior. Consult the stage report before treating NumPy 2
as an unconditional drop-in for arbitrary quantization metadata.

## S3D.2a.3a — candidate B and cumulative comparison

The existing CPU worker now accepts an explicit expected `--python-version`
(3.12.3 or 3.13.18). All classification, preprocessing, validation, timing and
decision arithmetic is unchanged. Version metadata and per-run private stderr
namespacing were adjusted so earlier logs cannot be overwritten. The narrow
patch in `../runtime-lab/reports/s3d2a3a-harness.patch` was verified by reversing
it and matching the prior stage's captured source SHA-256.

The same frozen 15 images/model/labels are reused without extraction or changes.
Run the unchanged numerical suite and paired comparison:

```sh
.runtime-lab/venvs/candidate-b-py313/bin/python -B inference-lab/numerical_regressions.py \
  --output inference-lab/results/numerical-candidate-b.json
/usr/bin/python3.12 -B inference-lab/compare_numerical_b.py
/usr/bin/python3.12 -B inference-lab/compare_candidate_b.py
```

Candidate B numerical fields must be compared exactly with
`results/numerical-candidate-a-v2.json`, excluding only the recorded Python
version. The preserved NumPy 1 baseline remains the secondary reference. All
existing arithmetic, metadata, threshold, stable-ranking, result-limit,
background and contiguity checks are retained. Q1 remains deferred.

The paired runner uses fresh A-B-B-A-A-B measurements, three runs/environment,
19 invocations/image (four warmup, fifteen measured), four interpreter threads,
and the existing CPU delegate. It records all exact comparisons against both
candidate A and the original baseline, plus current load, process memory,
median/P95 timings and independent run medians. It preserves results even when
comparison fields differ. Existing output paths cause failure, rather than reuse
or overwrite; a new measurement requires a new run scope.

The comparison tests Python 3.12.3/GCC/Ubuntu against Python 3.13.18/Clang/Astral
and their matching CPython wheels. Observed speed/memory differences cannot be
attributed solely to Python 3.13. This standalone CPU experiment does not execute
WAMF or prove its full multiprocessing architecture compatible.

## S3D.2a.3b — B/B1 and B1/C comparisons

The sole change to `cpu_baseline.py` in this stage permits the exact interpreter
version 3.14.11 in its existing CLI gate. Tensor, classification and timing
semantics remain unchanged. Each pair runs serially in L-R-R-L-L-R order, with
three independent runs per environment, 15 frozen images, four warm-ups and
15 measured invocations per image. Run pairs consecutively without other QA
CPU experiments running. All prior evidence remains untouched.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/compare_stage3b.py --pair b-b1
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/compare_stage3b.py --pair b1-c
PYTHONDONTWRITEBYTECODE=1 .runtime-lab/venvs/candidate-b1-py313/bin/python -B inference-lab/numerical_regressions.py --output inference-lab/results/numerical-candidate-b1.json
PYTHONDONTWRITEBYTECODE=1 .runtime-lab/venvs/candidate-c-py314/bin/python -B inference-lab/numerical_regressions.py --output inference-lab/results/numerical-candidate-c.json
python3 -B inference-lab/compare_numerical_stage3b.py
```

Each pair compares exact tensor hashes, full raw/confidence values, ranking and
decisions with its primary control and the original Python 3.12/NumPy 1 baseline.
The numerical suite is unchanged and compares both candidates against B, excluding
only the recorded Python version. Completed output paths refuse overwrite.
Performance is an observation of complete interpreter/native-wheel builds;
identical package versions do not isolate a Python-language performance effect.

## S3D.2a.4 — Interpreter-based LiteRT comparison

After candidate D's metadata gate and offline installation:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/compare_stage4.py
PYTHONDONTWRITEBYTECODE=1 .runtime-lab/venvs/candidate-d-py314/bin/python -B inference-lab/numerical_regressions.py --output inference-lab/results/numerical-candidate-d.json
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/litert_stage4.py --mode api
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/litert_stage4.py --mode failures
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/litert_stage4.py --mode stability
# Only after verifying/copying the existing local AIY model as described below:
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/litert_stage4.py --mode aiy
```

Keep these native tests serial when interpreting timings. The C-D-D-C-C-D paired
corpus workload retains four warm-ups and 15 measured invocations per image,
three independent runs per environment. Every difference is quantified and full
raw output/confidence evidence retained. No tolerance or threshold is adjusted.
The existing CPU harness changes only its version gate/recorded LiteRT version,
separate construction/allocation timestamps, and records rather than hard-fails
a changed D gradient reference so a difference cannot suppress complete evidence.
Existing C behaviour and classification arithmetic remain unchanged.

`litert_stage4.py` uses bounded QA-owned native subprocesses, disabled core dumps,
parent-death signals and process-group termination/reaping. It records public API
signatures, full metadata/types, selected actual WAMF validation ASTs, invalid
models/arguments, a generated float32 identity tensor that violates WAMF's input
contract, repeated destruction and 4500 sustained invocations across the same
15 preprocessed images. The bounded stability test is not a leak-free guarantee.
No CompiledModel or accelerator delegate is initialized.

AIY mode reuses `cpu_baseline.worker` verbatim, selecting only the verified AIY
model hash; it runs C-D-D-C over the identical 15 fixtures. Before using that
mode, `prepare_stage4_aiy.py` verifies the existing DEV managed artifact against
the catalogue's SHA-256/size and packaged label hashes, copies it privately, and
records its identity. It never downloads or modifies a model.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B inference-lab/prepare_stage4_aiy.py
```

All commands refuse completed output paths. Reproduction requires a new approved
scope or a separate fresh checkout with the same protected local artifacts; do
not delete earlier evidence to make a command rerun.

## Raven classified events

Both Raven launchers now use the existing WAMF species model under Python 3.14,
with a configurable 30-second camera cooldown and retained classified cards.
See [implementation, validation and startup commands](reports/raven-species-classification.md).
