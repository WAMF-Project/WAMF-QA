# S3D.2a.3a — Python 3.13 CPU compatibility validation

## Outcome

**Accept candidate B for continued experimental CPU migration testing.** It matches
candidate A and the original baseline exactly on the frozen corpus. No new
Python 3.13-specific regression was observed in the numerical/runtime checks.
This is not production approval or proof of complete WAMF lifecycle compatibility.
Q1 remains unresolved; no classification/validation or WAMF multiprocessing
implementation was changed. Candidate C remains uninstalled.

## A. Candidate environment and inventory

Candidate B: `.runtime-lab/venvs/candidate-b-py313`.

- CPython **3.13.18**, ordinary GIL-enabled Astral build **20261201**.
- Build: `3.13.18 (main, Dec  1 2026, 15:54:21) [Clang 23.1.3 ]`.
- Compiler: **Clang 23.1.3**; cache tag `cpython-313`.
- pip **26.2.2**, NumPy **2.5.5**, LiteRT **2.3.0**, PyYAML **6.0.2**,
  Paho MQTT **2.1.0**. All remaining production pins unchanged.
- All **39 installed distribution versions**, including pip, match candidate A.

The existing candidate B manifest was used without edits. Its historical proposal
comments are preserved; installed status is recorded here and in the inventory.
No test/audit tool was installed into candidate B.

The already provisioned interpreter/archive was reused, without new interpreter
installation, PPA or shell/system changes. Original publisher URLs/checksums are
in `provisioning.json`; its files and the provisioned interpreter remain unchanged.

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

## B. Installation and native compatibility

38 production binary wheels were downloaded, identities/versions checked against
the existing manifest, and SHA-256 verified against exact PyPI release metadata.
The offline resolver dry run succeeded. Offline installation used the resulting
platform-specific hash lock with `--require-hashes`. No source build, dependency
conflict or additional pin change occurred.

`pip check`: **No broken requirements found.**. All **16 native imports** passed,
including LiteRT, NumPy, ml_dtypes, Pillow, PyYAML and network/web accelerators.
Actual model allocation and repeated native inference also succeeded.
The constrained pip artifact matches all 452 installed pip package files.

Fourteen wheel filenames differ from candidate A because of CPython-specific
artifacts: PyYAML, ai-edge-litert, aiohttp, cffi, charset-normalizer, frozenlist, MarkupSafe, ml_dtypes, multidict, numpy, pillow, propcache, pycares, yarl. Version equality
therefore does not imply identical native binaries. This is also a performance
attribution limitation. Remaining artifact identities match candidate A.

Evidence: `candidate-b-inventory.json`, `candidate-b-dependency-diff.json`,
`candidate-b-wheels.json`, and `../manifests/candidate-b-linux-x86_64-cp313.lock.txt`.
Publisher HTTPS metadata/hashes were verified; independent build attestations
were not. Private installer/resolver/import logs remain under
`.runtime-lab/evidence/s3d2a3a/`.

## C. Exact inference comparison

Same frozen 15 images (six synthetic and nine local full frames/crops), bundled
model and embedded labels; no extraction, image/model downloads or conversion.
All hashes are unchanged. Same RGB conversion and default direct resize, uint8
input/output, quantization, float32 confidence arithmetic, stable ranking,
inclusive 0.05 prefilter, five-result limit, background 964 and strict acceptance
thresholds. Four Interpreter threads and the default CPU XNNPACK delegate remain
fixed. Four warmups and fifteen measured invocations per image are unchanged.

All six independent serial runs (three A, three B) match:

- Input image and tensor hashes.
- Model/label hashes, tensor contracts and quantization metadata.
- Complete raw output tensors and byte hashes.
- Every unrounded confidence and confidence dtype.
- Complete rankings, returned categories and background/threshold decisions.

Comparisons are exact, with no numerical tolerance or rounding. Candidate A from
the accepted prior stage is the primary reference. The preserved NumPy 1.26.4
15-image baseline is the secondary reference; the original S3D.2a.1 six-image
baseline also matches exactly. All 19 native outputs per worker are identical.
Final experiment: 90 fixture-run records, 1710 native invocations; 675 measured
invocations per environment. Earlier results were not overwritten.

Evidence: `../../inference-lab/results/candidate-b-comparison.json` and
`s3d2a3a-candidate-a-corpus.json` / `s3d2a3a-candidate-b-corpus.json` in that results
folder. Additional independent run outputs/logs remain private.

## D. Numerical regression

The unchanged suite ran under candidate B: 108 arithmetic cases with all 256
uint8 codes (27,648 code evaluations), 18 metadata cases, 24 threshold probes,
stable ties, five-result boundary, background and noncontiguous tensor checks.
It compiles the actual Kingfisher function ASTs with synthetic dependencies,
without importing or starting the application. Function source hashes match.

Every recorded numerical field matches candidate A exactly, excluding only the
recorded Python version. This includes all float32/float64 values and byte hashes,
metadata outcomes, threshold probes and assertions. **No new Python 3.13-specific
numerical difference was observed.**

Against the original NumPy 1.26.4 baseline, the already documented NumPy 2
strong-scalar promotion, potential near-threshold decision effects, and two
rejection-to-acceptance metadata cases remain. Existing boolean-scale acceptance
and uncontrolled None-scale TypeError also remain. These findings are explicitly
recorded in `../deferred/S3D.2a-Q1.md`, including the need for version-independent
validation semantics. Nothing was normalized/fixed to obtain equality.

Evidence: `numerical-candidate-b.json`, `candidate-b-numerical-comparison.json` in
`../../inference-lab/results/`. All earlier numerical evidence is unchanged.

## E. Positive classification results

The local examples are visually annotated, not an expert-labelled accuracy set.
All original images, source-video identities, actual PTS, crop coordinates and
image hashes remain frozen. At the test threshold 0.7:

| Fixture | Candidate B top prediction | Exact confidence | Decision |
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

Blue Tit, Great Tit and Robin crops exceed 0.7. Magpie crop ranks Pica pica first
but remains below threshold. Full-frame errors and the empty-scene below-threshold
rejection are unchanged. These observations do not establish general bird
accuracy or a positive above-threshold Magpie classification.

## F. Performance and memory

Fresh serial order: **A-B-B-A-A-B**, three independent runs/environment. Identical
corpus, sampling, threads, delegate and timing boundaries. P95 uses nearest rank.
Steady-state timings include frozen Category construction; model load/allocation
are separate from end-to-end classification. Raw timing values are retained.

| Metric, ms | A median | B median | A P95 | B P95 |
|---|---|---|---|---|
| Invoke | 3.465530 | 3.473812 | 3.569898 | 3.588331 |
| PNG/RGB/resize/tensor | 2.097656 | 2.024793 | 26.543737 | 26.228091 |
| Dequantization/ranking/filter/categories/decision | 0.200556 | 0.194729 | 0.239533 | 0.229101 |
| End-to-end classification | 5.777045 | 5.699416 | 30.278140 | 29.963444 |

Invocation latency is effectively unchanged within normal variation. Small
preprocessing/postprocessing/end-to-end differences were observed, but this does
not isolate a Python 3.13 speedup. Candidate A uses Ubuntu CPython 3.12.3/GCC
13.3.0; B uses Astral CPython 3.13.18/Clang 23.1.3, and 14 wheel artifacts differ.
Interpreter/compiler/build/native-wheel effects are confounded.

Per-run invoke medians, A: [3.469242, 3.456559, 3.468021];
B: [3.473349, 3.476338, 3.472772].
Per-run end-to-end medians, A: [5.780081, 5.773128, 5.780905];
B: [5.690876, 5.711588, 5.699416].

Median reported worker peak RSS: A **66256 KiB**,
B **71176 KiB**. Maximum peaks:
A 80000 KiB, B 84960 KiB.
This is approximately 4.805 MiB
higher median peak RSS for B in this harness; it is not a total WAMF memory claim.
Current RSS, per-fixture medians and all independent measurements are in the JSON.

Hardware: Intel(R) Core(TM) i5-8500 CPU @ 3.00GHz, 6 available CPUs.
One-minute load samples range 0.354–0.879;
CPU-busy samples are [27.092685503036705, 23.755942947702057, 23.84957156458267, 26.304579339723112, 26.242071881606766, 23.74226313283606] percent. Services remained
running; no CPU isolation, affinity/governor change or service restart occurred.
Mixed image dimensions dominate upper-tail decode/resize time. Small timing
changes should not be generalized beyond this environment/corpus.

For cumulative reference only, the preserved original Python 3.12/NumPy 1 baseline
had invoke median 3.461686 ms, postprocessing
1.181095 ms and end-to-end
6.695798 ms. Those are historical measurements,
not an additional contemporaneous control; the earlier NumPy improvement must not
be attributed to Python 3.13.

## G. Standalone runtime compatibility

Both A and B passed:

- Five clean interpreter startup/normal-shutdown subprocesses each.
- Repeat loading of all 16 native modules in an isolated child.
- Forced timeout, process-group kill, child reaping and empty owned process group.
- Availability of fork, spawn and forkserver; observed default **fork**.
- Two synthetic manager/worker runs per explicit method, with proxy counter
  roundtrip, correct child interpreter, normal worker and manager exit code 0,
  unchanged default context and no remaining owned group members after exit.

Fork/spawn workers have the controller as direct parent; forkserver workers do
not, in both environments. This confirms a relevant topology distinction, not
compatibility of WAMF's restart ownership assumptions.

Simple startup/exit median elapsed time was A 18.048 ms and
B 68.039 ms (five samples each); these are synthetic startup
observations, not WAMF readiness measurements or an isolated language benchmark.

The initial sandbox attempt denied manager local-socket operations while testing
A. Its logs are preserved in `initial-sandbox-runtime-attempt/`. The approved
unrestricted rerun succeeded with the same harness. This was an execution
restriction, not a Python 3.13 compatibility failure.

No Kingfisher lifecycle code was executed or modified. Native multithreaded fork,
application globals, signal handling, database leases, watchdogs, restart/re-exec
and full helper ownership remain unvalidated in the application architecture.
Evidence: `candidate-b-runtime-probes.json`.

## H. Dependency security

Separate existing `/home/ian/tools/security-audit-venv/bin/pip-audit`, version **2.10.1**, audited
all **39 installed distributions**, including pip, against current PyPI advisories.
Names/versions match the candidate inventory exactly. Exit status 0; zero known
advisories, zero skipped packages. No auditing tool was installed in B.

The complete pinned inventory is supplied with --no-deps/--disable-pip, so no
second application resolver/installation occurs. Generic audit-input hashing
advice does not negate the independently hash-locked application installation.
Coverage excludes interpreter, OS/separately bundled native-library advisories,
unknown vulnerabilities and full model-parser security. See `candidate-b-audit.json`
and `candidate-b-security-summary.json` for time and limits.

## I. New regressions and unresolved concerns

No new failure was found in the tested candidate B CPU/numerical/native/synthetic
runtime paths. Q1 remains unresolved. Complete application regression testing,
configuration/database behavior, application process lifecycle and ARM64 execution
remain untested. GIL-disabled builds were not tested. Timing/memory differences
apply to the complete build environments and cannot be assigned solely to Python.
No error, confidence or classification semantics were changed for passing results.

## J. Files created/modified

New QA sources/docs: `stage3a_prepare.py`, `runtime_probes.py`,
`../deferred/S3D.2a-Q1.md`, `../../inference-lab/compare_candidate_b.py`,
`../../inference-lab/compare_numerical_b.py`; plus candidate B hash lock,
installed-inventory manifest and sanitized results/inventory/audit/report files.
Both component READMEs were appended with stage instructions.

`cpu_baseline.py` changed only the expected Python version guard, version metadata
and independent stderr namespaces. Reversing the recorded narrow patch reproduces
its prior captured source SHA-256 exactly. Classification, preprocessing, validation
and timing semantics were not changed. Existing numerical source is unchanged.

All binaries, venvs, generated media and private evidence stay in `.runtime-lab/`.
No new corpus images or models were created/downloaded in this stage.

## K. Protected integrity

Before/after checks match: 299 tracked DEV files; 5629 regular DEV environment
files; 20 MediaMTX component files; all **18774 earlier local files/symlinks**;
all **37 earlier reviewable evidence/manifest files**; all five source videos.
The baseline and A environments and both previously provisioned interpreter trees
also have identical file membership: no new cache/package files were added there.
Pre-existing AGENTS.md changes remain intact. Old results/private logs were not
reused as writable output targets.

WAMF remains active, PID 878, start time 2026-12-10 17:26:22 GMT. The systemd
MediaMTX unit remains inactive; the feed API confirms birdtest and birdtest2 stopped.
No service/container action, live WAMF execution, source-video modification,
Coral/CUDA/OpenVINO work, C installation, Paho/LiteRT upgrade, commit or push occurred.

## L. Recommendation

**Accept Python 3.13.18 candidate B for continued experimental migration testing.**
The tested CPU pipeline is exactly equivalent to A and the original baseline,
and the standalone runtime checks passed. Production adoption remains conditional
on application regressions and Q1 resolution. This stage does not establish full
Kingfisher multiprocessing compatibility.

## M. Proposed S3D.2a.3b — Python 3.14

After approval, validate the prepared Python 3.14.11 candidate C with NumPy 2.5.5,
LiteRT 2.3.0, PyYAML 6.0.4 and all other pins unchanged. A separate Python 3.13
control with only PyYAML 6.0.4 would isolate that necessary dependency upgrade
before attributing changes to Python 3.14. Keep the same frozen corpus, exact
numerical checks, paired methodology, inventory audit and integrity discipline.
Observe the Python 3.14 default process context and repeat synthetic probes; do
not equate their success with application lifecycle support or implement policy
changes in the CPU experiment. Keep Q1 and lifecycle modernization separate.

Reproduction commands are in both component READMEs. Existing run/snapshot paths
refuse overwrite; use a new approved stage scope for a genuinely independent
repeat. Stop here and await approval.
