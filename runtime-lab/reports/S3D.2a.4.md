# S3D.2a.4 — LiteRT 2.4.1 CPU inference validation

## Outcome and evidence status

**Accept LiteRT 2.4.1 candidate D for continued experimental CPU migration
validation.** The frozen original-model corpus matches candidate C and the original
baseline exactly. The separately verified AIY Birds V1 model also matches between
C and D. No new API, numerical or model-failure regression was observed.

Verified findings apply to Bird-Lab Linux x86-64, these exact package/build/model
identities and bounded standalone tests. Performance and memory are observations,
not guarantees. Upstream claims are separately linked below. ARM64, Docker,
full WAMF lifecycle, original Coral Edge TPU, GPU/CUDA and long-duration stability
remain untested. Q1 and application regression/multiprocessing decisions remain
production migration requirements.

## A. Candidate D environment and inventory

Location: `.runtime-lab/venvs/candidate-d-py314`, ignored by Git.

- **3.14.11 (main, Dec 11 2026, 14:43:08) [Clang 23.1.3 ]**, ordinary GIL-enabled, matching candidate C's previously
  verified interpreter. No Python installation or system Python change occurred.
- pip **26.2.2**, NumPy **2.5.5**, PyYAML **6.0.4**, LiteRT **2.4.1**.
- **Only `ai-edge-litert` changes**, from 2.3.0 to 2.4.1; all other 38 installed
  distribution versions, including Paho MQTT **2.1.0**, remain identical to C.
- No optional NPU/accelerator/model-utils/development extra was enabled.

| Installed distribution | Version |
|---|---|
| ai-edge-litert | 2.4.1 |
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
| PyYAML | 6.0.4 |
| requests | 2.34.2 |
| tqdm | 4.70.1 |
| typing_extensions | 4.16.0 |
| tzdata | 2026.5 |
| tzlocal | 5.4.4 |
| urllib3 | 2.8.0 |
| Werkzeug | 3.1.9 |
| yarl | 1.25.1 |

Full inventory and diff: `candidate-d-inventory.json`,
`candidate-d-dependency-diff.json`, and `candidate-d-installed-inventory.txt`.

## B. Pre-install metadata, installation and native compatibility

The preflight ran **before D existed**, using exact publisher-verified wheel
METADATA. All seven active requirements are unchanged from 2.3.0:
`backports.strenum`, `flatbuffers`, `numpy>=1.23.2`, `tqdm`, `typing-extensions`,
`protobuf`, `ml_dtypes`. Every pinned version in C satisfies them. All optional
requirements and markers were recorded, including Intel nightly, Qualcomm,
MediaTek and model-utils dependencies; none was enabled. The optional Qualcomm
SDK markers/version bounds changed for Windows ARM64, outside this experiment.

The wheel omits `Requires-Python` and `License-Expression`; those fields were
recorded as unspecified. An initial preflight checker assumed Requires-Python was
present and stopped before environment creation. That harness assumption was
corrected; absence is not compatibility evidence. Supported wheel tags, actual
imports and inference supply the practical evidence.

Selected LiteRT artifact:

- `ai_edge_litert-2.4.1-cp314-cp314-manylinux_2_27_x86_64.whl`
- SHA-256 `19716ebfd236841370fd150039d1a4e704699ce415e87f3449c4c12627edd67c`
- **21,128,640 bytes**, non-yanked exact PyPI 2.4.1 release artifact.

[PyPI 2.4.1 files](https://pypi.org/project/ai-edge-litert/2.4.1/#files) and recorded
publisher URLs/hashes establish provenance. This is HTTPS publisher-hash
verification, not an independent reproducible-build or signature attestation.

All **38 application wheels** were checked against exact PyPI release metadata,
then the complete pinned closure was resolved offline and installed offline with
`--require-hashes --only-binary=:all: --no-index`. No source compilation, additional
pin change or package substitution occurred. pip 26.2.2 was bootstrapped offline
from its earlier verified wheel; all **452 installed pip package files** match it.

`pip check` passed. **16/16 native imports passed**, including LiteRT, NumPy,
Pillow, compiled YAML, aiohttp, cffi/backend, pycares, MarkupSafe, ml_dtypes,
protobuf, frozenlist, multidict, propcache, yarl and charset-normalizer. All 39
installed versions were verified. The application environment contains no new
benchmark/security tools.

Platform lock: `candidate-d-linux-x86_64-cp314.lock.txt`.
PyPI metadata also lists `ai_edge_litert-2.4.1-cp314-cp314-manylinux_2_27_aarch64.whl`;
that is **metadata-only ARM64 availability**, not tested compatibility. The x86-64
wheel's glibc 2.27 platform floor is satisfied by this Ubuntu 24.04/glibc 2.39 host.
No Docker image or alternate architecture was built/tested.

## C. Interpreter API and native runtime differences

The exercised API surface covers construction with model path/four threads,
allocation, input/output details, input assignment, invocation, output retrieval
and destruction. Signatures, all tensor-detail fields and parameter types match
C exactly. Both wheels contain **byte-identical `interpreter.py`**, SHA-256
`e52a1fbfaa10a8fd66192f05f5a764b5585de14f7e8d0790fbb61c94a4cac05a`; native binaries differ and were tested.

Both use the existing default AUTO resolver/CPU XNNPACK path without changed
execution flags. CPU stderr contains only the same XNNPACK creation INFO line.
Private diagnostic operation listings are identical, including **two DELEGATE
nodes**. No external delegate was loaded; no CompiledModel API was initialized.
The diagnostic private listing is not an application API dependency.

Invalid input dtype, input shape and tensor index return identical `ValueError`
types/messages. Recorded Python warnings are empty on both. Weak references
confirm Interpreter wrapper collection; repeated lifecycle/resource observations
are in section H. CPU-process mapped-library basenames match and contain the
interpreter wrapper, `libLiteRt.so` and `libpywrap_litert_common.so`; no Edge TPU,
CUDA, WebGPU accelerator or vendor accelerator library was loaded by these tests.

No required adaptation to WAMF's tested Interpreter contract was found. The
[general Interpreter reference](https://developers.google.com/edge/api/tflite/python/tf/lite/Interpreter)
documents `quantization` as deprecated in favour of `quantization_parameters`.
It remains present and unchanged in both tested versions. This is existing API
debt, not a new 2.4.1 break; no quantisation logic was migrated. The installed
source's TensorFlow Interpreter deletion message is conditional on a non-LiteRT
package and was not emitted here. The general reference's zero/negative thread
allowance does not describe these installed wrappers: actual 2.3.0/2.4.1 checks
reject zero and -1; WAMF's explicit four threads works unchanged.

Upstream context, not CPU model evidence:
[2.4.1 release notes](https://github.com/google-ai-edge/LiteRT/releases/tag/v2.4.1)
list attention-cache NaN and Adreno GPU watchdog fixes.
[2.4.0 release notes](https://github.com/google-ai-edge/LiteRT/releases/tag/v2.4.0)
include versioned vendor compiler/dispatch ABIs and packaging/build changes.
Those vendor ABI changes concern modern backends; they do not establish either
compatibility or incompatibility for the legacy external Edge TPU delegate.

## D. Exact original-model classification comparisons

C-D-D-C-C-D order; **three independent runs per environment**, the same frozen
15 images, four warm-ups and 15 measured invocations per image, four threads,
same RGB/direct resize/raw-uint8 preprocessing and CPU delegate settings.
There were **675 measured invocations per environment**, 1710 total native
invocations. Every image's 19 outputs matched within its process.

All runs match the preserved C corpus and original Python 3.12/NumPy 1 baseline
exactly. The original six-synthetic-image subset also matches. Equal fields include
input bytes, raw output bytes, full unrounded confidences and dtype, all tensor
and quantisation metadata, rankings/top five/categories, background and threshold
decisions, model/labels/fixture hashes and interpreter thread count. No tolerance,
confidence rounding or threshold change was used in comparison.

For every compared fixture, including each D run:

| Difference measure | Result |
|---|---:|
| Changed output elements | 0 |
| Maximum raw quantised difference | 0 |
| Maximum confidence difference | 0 |
| Winning-class changes | 0 |
| Top-five ranking changes | 0 |
| Background-decision changes | 0 |
| Threshold decision changes at 0.05/0.5/0.7/0.9 | 0 |

Full arrays and per-fixture difference records are retained in results JSON.
There is no observed numerical difference requiring kernel/delegate attribution.

Original model SHA-256:
`95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093`.
Display-label SHA-256:
`9931977128c4df7b8f01741509d907f0792bb8687eae1b5eca5068dafe5f3df2`.
Category-label SHA-256:
`24b64c5ed5cff98055d06e9705012c53c232a4aaf2e5cef821ac62282fac012d`.

Bundled model input index 170, `[1,224,224,3]` uint8, quantisation `(0.0078125,128)`;
output index 171, `[1,965]` uint8, `(0.00390625,0)`. Shapes/signatures, scalar
quantisation and background index 964 remain unchanged.

Positive/local-media results below match C and the original baseline exactly;
acceptance is strictly greater than 0.7:

| Fixture | Top label | Exact confidence | Decision |
|---|---|---:|---|
| blue-tit-full | Picoides pubescens | 0.40625 | below_threshold |
| blue-tit-crop | Cyanistes caeruleus | 0.796875 | classified |
| great-tit-full | Cyanocitta cristata | 0.16796875 | below_threshold |
| great-tit-crop | Parus major | 0.9375 | classified |
| robin-full | Erithacus rubecula | 0.2265625 | below_threshold |
| robin-crop | Erithacus rubecula | 0.76953125 | classified |
| magpie-full | Quiscalus mexicanus | 0.17578125 | below_threshold |
| magpie-crop | Pica pica | 0.3671875 | below_threshold |
| empty-feeder-full | Passer domesticus | 0.1796875 | below_threshold |

All six synthetic fixtures retain background as winner. Full-frame confusions,
low-confidence Magpie and empty-scene results are unchanged. This establishes
regression equivalence, not accuracy, recall or suitability for all bird images.

## E. Numerical regression, metadata and Q1

The unchanged suite under D is **identical to C in every field**: 108 arithmetic
cases × all 256 uint8 codes, 18 metadata cases, 24 threshold probes, equal-score
ranking, five-result boundary, background handling and contiguous tensors.
The suite retains scalar promotion, nonfinite/invalid values and ULP probes.

Actual input/output `quantization` elements remain **builtins.float and
builtins.int**; `quantization_parameters.scales` stays float32 and `zero_points`
stays int32. The actual selected WAMF `_quantization` AST accepts both tensor
details. AIY's actual scalar types are the same. No new strong NumPy-scalar return
type was introduced, so no Q1 promotion concern becomes newly relevant to these
actual model outputs in 2.4.1.

**S3D.2a-Q1 stays outstanding and unchanged.** Earlier NumPy strong-scalar promotion
and adjacent-threshold evidence, two rejected-to-accepted metadata cases, boolean
scale acceptance and uncontrolled None-scale TypeError remain preserved. These
valid model metadata checks do not resolve malformed-metadata semantics or prove
all future models/delegates return equivalent metadata. No validation fix occurred.

## F. Model validation and failure behaviour

Each case ran in a bounded standalone child with disabled core dumps, parent-death
signal, separate stderr/stdout evidence, process exit status and reaping checks.
All C/D records match exactly. There were **zero unexpected native terminations**.
Caught exceptions yield normal child exit 0; the intentional timeout yields -9.

| Case | Observed result, both versions |
|---|---|
| Missing model | ValueError: could not open/null model allocation |
| Empty model | ValueError: zero-length mmap/null allocation |
| 8-byte and 1024-byte truncations | ValueError: invalid Flatbuffer |
| Invalid format | ValueError: invalid Flatbuffer |
| No model / both model sources | ValueError |
| Threads 0 / -1 / string / float | ValueError |
| Threads True | Accepted, existing bool-as-int behaviour |
| Unknown constructor keyword | TypeError |
| Wrong input dtype/shape or invalid output index | ValueError |
| Valid synthetic float32 `[1,1]` identity model | Native inference returns `[[0.25]]`; actual WAMF managed-tensor AST raises ModelValidationError `input_contract` |
| Allocated-interpreter timeout | Ready child killed after 2-second bound; -9, reaped, empty owned group |

The identity/invalid models are disposable new QA artifacts. Existing models were
never truncated or edited. Exact exception messages, Python warnings (none), native
INFO logs, generated-artifact hashes and statuses are retained. These representative
cases are not exhaustive malformed-model fuzzing or full application validation.

## G. AIY Birds V1 — verified local artifact and separate comparison

A local managed copy is now available at DEV's `data/models/bird/aiy-v1/`.
It was read-only verified against the existing catalogue:
**3,621,418 bytes**, SHA-256
`1dea79841cd7d767515c928ed5010ec49df57bef37aaa894f70b44eaa45d1cab`. It was copied unchanged to private QA evidence.
No model download occurred. Both associated WAMF label hashes match section D,
with 965 entries/background 964; LICENSE, NOTICE and original label hashes are
recorded in `s3d2a4-aiy-identity.json`.

The identical existing CPU worker was reused with only the approved model/hash
selected. **C-D-D-C**, two independent runs per runtime, the same 15 images and
19 invocations/image: **1140 native invocations**. Every C/D input/output tensor,
metadata field, unrounded confidence, ranking, background and threshold decision
matches exactly, within and between runs. Scalar types remain Python float/int.

AIY input index **0**, `[1,224,224,3]` uint8, `(0.0078125,128)`;
output index 171, `[1,965]` uint8, `(0.00390625,0)`. The different input index from
the bundled model is handled through existing tensor details. Results are compared
within AIY across runtimes, not asserted equal to a different model's baseline.

| AIY fixture | Top label | Exact confidence | Decision at >0.7 |
|---|---|---:|---|
| blue-tit-full | Picoides pubescens | 0.421875 | below_threshold |
| blue-tit-crop | Cyanistes caeruleus | 0.77734375 | classified |
| great-tit-full | Cyanocitta cristata | 0.16796875 | below_threshold |
| great-tit-crop | Parus major | 0.9296875 | classified |
| robin-full | Erithacus rubecula | 0.2109375 | below_threshold |
| robin-crop | Erithacus rubecula | 0.7578125 | classified |
| magpie-full | Quiscalus mexicanus | 0.18359375 | below_threshold |
| magpie-crop | Pica pica | 0.37109375 | below_threshold |
| empty-feeder-full | Passer domesticus | 0.16015625 | below_threshold |

All six synthetic inputs have background winners. AIY confidences differ from
the bundled model (for example Blue Tit crop 0.77734375 versus 0.796875), while
C versus D is exact for each model. Model identity/graph differences are separate
from runtime migration; this small corpus is not an accuracy comparison.

## H. Performance, sustained inference and memory

Same serial paired methodology and timing boundaries. Timing display below uses
six decimal places; stored samples and equality checks retain full values.
P95 uses nearest rank; each environment has 675 measured samples.

| Environment | Invocation median/P95 ms | Preprocess median/P95 ms | Postprocess median/P95 ms | End-to-end median/P95 ms | Peak RSS KiB median/max |
|---|---:|---:|---:|---:|---:|
| candidate-c | 3.496657 / 3.615732 | 1.992288 / 25.204717 | 0.200257 / 0.232379 | 5.692144 / 29.003715 | 71540 / 82556 |
| candidate-d | 3.494212 / 3.588571 | 2.002827 / 24.792383 | 0.199463 / 0.232022 | 5.704631 / 28.592002 | 69216 / 79616 |

Fresh-process setup, 45 observations per environment. Existing combined setup
boundary remains; separate construction/allocation timestamps were added:

| Environment | Construction median/P95 ms | Tensor allocation median/P95 ms | Combined setup median/P95 ms |
|---|---:|---:|---:|
| candidate-c | 0.578059 / 0.623631 | 5.875126 / 6.101441 | 6.455099 / 6.720816 |
| candidate-d | 0.609232 / 0.638277 | 3.884389 / 4.033705 | 4.499484 / 4.681406 |

Invocation and end-to-end differences are small and overlap normal per-run
variation: no meaningful inference throughput improvement/regression is established.
Tensor allocation was lower in this sample (5.875126 → 3.884389 ms), and median
peak process RSS lower by **2324 KiB**. These are observed complete-runtime build
differences, not a guarantee for other models, loads or platforms.

Per-run medians are retained for all four classification metrics in the paired
comparison JSON; all construction/allocation samples are in raw run JSON.
Host: Intel(R) Core(TM) i5-8500 CPU @ 3.00GHz,
6 affinity CPUs,
kernel `6.8.0-155-generic`. One-minute load ranged
0.353–1.176; run CPU busy
22.99–24.41%. Services were preserved; the host was not quiesced.
Preprocessing P95 reflects the varied full-frame/crop corpus and system conditions.
Historical baseline results remain unchanged and were not retimed or presented
as contemporaneous performance controls.

**Lifecycle/sustained test:** 30 consecutive construction/allocation/invocation/
destruction cycles per runtime, then 4500 invocations cycling all 15 identically
preprocessed inputs, bounded by a 180-second controller timeout. Every output
hash matches the C reference. All 30 weak-referenced wrappers and the final
wrapper were collected. No native warnings or unexpected exit occurred.

| Runtime | 4500-invocation duration s | RSS after first → last destruction, KiB | Sustained checkpoint RSS KiB | RSS after final destruction KiB |
|---|---:|---:|---:|---:|
| C | 15.292185 | 63128 → 63136 | 66592–66592 | 63136 |
| D | 15.335234 | 61060 → 61176 | 64632–64632 | 61176 |

Post-warmup cycle RSS varied by only 8 KiB in each runtime. During the 10 sustained
checkpoints, each runtime's RSS was flat. File descriptors/threads returned to
**4/1** after destruction, from **5/4** with an active interpreter. Raw peak RSS,
current RSS, all lifecycle samples and timed setup arrays are retained. Linux
`ru_maxrss` and `/proc` RSS use different approximate accounting paths; treat them
as separate observations, not interchangeable exact totals.

This ~15-second sustained workload and 30 cycles **do not establish absence of
memory leaks or long-term production stability**. Allocator/native mapping retention
is possible; longer endurance and application shutdown tests remain outstanding.

## I. Dependency footprint, native libraries, licensing and deployment

| Runtime | LiteRT wheel bytes | All 38 app wheels bytes | Installed LiteRT package bytes | Entire venv regular-file bytes |
|---|---:|---:|---:|---:|
| C | 21,781,596 | 56,371,925 | 61,446,931 | 217,833,686 |
| D | 21,128,640 | 55,718,969 | 57,582,263 | 213,970,425 |

The LiteRT compressed wheel is **652,956 bytes smaller**; installed package files
are **3,864,668 bytes smaller**. Full environment bytes are logical regular-file
sums, exclude shared interpreter symlink targets, and include local installed
metadata/caches. They are neither physical disk usage nor eventual Docker image
size. No Docker build/container change occurred; final image layers, interpreter,
base OS, cache retention and deployment architecture require separate measurement.

Both wheels contain **22 LiteRT shared libraries**. Static readelf and hashes
cover every installed native library, with DT_NEEDED and SONAME entries. D adds
`_pywrap_litert_model.so` and removes the Samsung compiler plugin; package-member
changes include new litert_model/wrapper modules and removal of several generated
protobuf helper files. No additional distribution is required by the tested path.
These optional bundled surfaces were inspected statically, not initialized.

The same Apache 2.0 LICENSE file is present byte-for-byte in both wheels
(SHA-256 `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4`).
No separate wheel NOTICE was present. Preserve supplied licences and applicable
attributions when packaging; [Apache 2.0 section 4](https://www.apache.org/licenses/LICENSE-2.0)
sets redistribution conditions, including NOTICE retention where supplied.
This file/ELF inventory is not a complete bundled-component SBOM or third-party
licence audit. AIY's embedded LICENSE/NOTICE are separate from the runtime licence;
the original bundled model's provenance/licence uncertainty remains unchanged.

## J. Dependency security

Verified separate `/home/ian/tools/security-audit-venv/bin/pip-audit` **2.10.1**,
not installed into D. The PyPI advisory audit covered D's exact full installed
inventory using `--no-deps --disable-pip --strict`:
**39/39 covered, zero skipped, zero reported advisories, exit 0**.
JSON, coverage checks and UTC timestamp are in the stage security summary.

Known package advisories only: interpreter/OS/native bundled components and
unknown vulnerabilities are outside coverage. The generic no-deps warning is
preserved privately; all installed inventory entries were independently matched.

## K. Read-only accelerator interface observations

**Verified package observations:** generic `load_delegate(library, options=None)`
and `experimental_delegates` remain available with identical Python wrapper code.
The wrapper references external plugin create/destroy entry points. Neither wheel
bundles libedgetpu. Both contain `libLiteRtWebGpuAccelerator.so`, plus vendor
compiler/dispatch libraries and the modern CompiledModel surface. D's vendor
library path changes are in section I. No CUDA/Edge TPU library appears in the
CPU-process mappings; no GPU/vendor accelerator library was loaded.

**Upstream claims:** the [Python CompiledModel guide](https://developers.google.com/edge/litert/next/python)
documents GPU selection with `HardwareAccelerator.GPU`. That is a different API
path from this experiment and was not exercised. Wheel/library presence alone
does not prove CUDA, GPU backend, driver or WAMF model compatibility.

**Original Coral Edge TPU:** [Coral's historical Interpreter instructions](https://coral.ai/docs/edgetpu/tflite-python/)
use an external libedgetpu delegate and an Edge-TPU-compiled model. Those older
TensorFlow Lite instructions do not certify LiteRT 2.4.1 binary/delegate compatibility.
The verified AIY artifact here is a CPU model, not an asserted Edge TPU compiled
artifact. Generic API presence and CPU equivalence are preparation only; native
ABI, delegate loading, partitioning, compiled model identity and hardware execution
must be established in a separately approved experiment.

**Newer Coral NPU:** Google's [Coral NPU project](https://github.com/google-coral/coralnpu)
describes open RISC-V accelerator IP for SoC integration. That ecosystem is distinct
from the original USB/M.2 Edge TPU and supplies no compatibility proof for it.
No accelerator delegate load, device access, CUDA/Coral/OpenVINO inference or
CompiledModel migration occurred during this stage.

## L. Files created or modified and reproduction

New reviewable sources:

- `runtime-lab/stage4_prepare.py`, `footprint_stage4.py`, `audit_stage4.py`,
  `summarize_stage4.py`.
- `inference-lab/compare_stage4.py`, `litert_stage4.py`, `prepare_stage4_aiy.py`.
- D production manifest, CPython 3.14/x86-64 wheel hash lock and installed inventory.
- D preflight, inventory, wheel, dependency-diff and audit reports; stage API,
  failure, AIY identity/comparison, stability, footprint, security, validation,
  narrow source patch and this report.
- `inference-lab/results/s3d2a4-*`, four separately recorded AIY corpus runs,
  `numerical-candidate-d.json` and numerical comparison summary.

Modified: the two component READMEs (appended commands/documentation), and
`cpu_baseline.py` (exact LiteRT version argument/metadata, separate setup timestamps,
and nonfatal D gradient-reference recording to preserve any changed-output evidence).
Classification arithmetic, preprocessing, thresholds, corpus and existing numerical
suite remain unchanged. Existing C retains its original gradient-reference assertion.
The complete source diff is `s3d2a4-harness.patch`.

All new environments/wheels/generated models/private stdout/stderr and integrity
snapshots reside in ignored `.runtime-lab/`. No model, image, video, wheel or shared
library was added to reviewable Git files. No image extraction was needed.
Commands are documented in both component READMEs, including offline installation
steps and required ordering. Completed outputs refuse overwrite; independent
reproduction needs a fresh approved scope with the same protected local artifacts.
The summary script validates collected evidence without rerunning native code.

## M. Protected repository, environment and service integrity

Before/after hashes match exactly: **299 DEV tracked files**, **5629 DEV environment
regular files**, **20 MediaMTX component files**, **33,515 earlier local files/symlinks**,
**84 prior reviewable evidence/manifests**, and all **five source videos**.
File membership also matches for baseline/A/B/B1/C and both independently
provisioned interpreter trees: no new package/cache files there. The previously
untracked managed AIY model was separately hash-checked after testing and remains
unchanged. Existing DEV HEAD/status and pre-existing AGENTS.md changes are preserved.

WAMF stays active with **PID 878**, original start **2026-12-10 17:26:22 GMT**.
The MediaMTX unit stays inactive; both feed API states remain **stopped**.
No services/containers were modified/restarted, no playback or live candidate WAMF
execution occurred, and no source video/existing model was edited. No Paho upgrade,
Q1 fix, WAMF multiprocessing change, detector abstraction, commit or push occurred.

## N. Recommendation

**Accept LiteRT 2.4.1 for continued experimental CPU migration validation.** It
installs with the unchanged dependency closure, runs both verified models, and
preserves exact tested classification behaviour. No required Interpreter adaptation
or new native/API failure was identified. Setup/memory observations are favourable,
while steady-state invocation performance remains effectively unchanged here.

This is not production or accelerator approval. Q1, full application regressions,
Python 3.14 multiprocessing architecture, deployment/ARM64 checks, model provenance
and longer stability testing remain outstanding as applicable.

## O. Proposed S3D.2b — original Coral Edge TPU

After approval:

1. Establish the actual original Edge TPU type, driver/runtime/libedgetpu versions,
   provenance and device ownership. Preserve Frigate and all active services; if
   a device is shared, agree isolation before accessing it. No such device access
   or ownership claim was made in this stage.
2. Locate and verify an Edge-TPU-compiled counterpart with matching label order,
   tensor contract and licence. Do not treat this AIY CPU model as TPU-ready.
   Seek approval for any necessary model downloads/system changes.
3. Create separate ignored experiment environments, preserving C/D. Probe generic
   external delegate loading with bounded subprocesses before inference; capture
   ABI errors, native exits and cleanup. Compare 2.3.0 and 2.4.1 independently if
   needed, without silently adding PyCoral or changing package pins.
4. Verify actual hardware execution/partitioning and CPU fallback, then compare
   the same frozen inputs, raw tensors, unrounded confidence/ranking/decisions,
   timing, sustained stability and memory. Quantify differences without automatic
   tolerances or accepting changed classification decisions without review.
5. Record portability/deployment and runtime/licence/security constraints. Keep
   CUDA, OpenVINO, newer Coral NPU and WAMF architecture changes separate.

**Stopped after this investigation report; awaiting approval.**
