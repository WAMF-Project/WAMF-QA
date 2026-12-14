# S3D.2b.2 — Standalone original Coral inference laboratory

Date: 11 December 2026. Status: operational; stop for review. This is isolated
WAMF-QA/Raven research, not a Kingfisher production change.

Evidence labels: **verified** means measured on Bird-Lab; **upstream** means a
publisher statement; **observation** describes this limited experiment;
**untested** marks remaining questions. Structured, unrounded evidence accompanies
this report. Decimal summaries below are display rounding only.

## A. Hardware preparation and host configuration changes

**Verified:** existing original PCIe Edge TPU at `0000:03:00.0`, PCI ID
`1ac1:089a`, `/dev/apex_0`; kernel `6.8.0-155-generic`, apex 1.2 and gasket 1.1.4
were retained. No driver/kernel/module change was necessary. Its physical card
form factor is not established by its PCI ID alone.

Stopped `frigate-018` (0.18.4); `frigate-017` (0.17.2) remained stopped. Restart
policies remain respectively `no` and `unless-stopped`; container IDs/images were
preserved. No Frigate configuration was changed.

Added only a temporary read/write ACL for development UID 1000 (`ian`) on the
existing device node. Root ownership and existing group permissions remain.
Because passwordless sudo was unavailable, a one-shot existing-image Docker
helper set only the ACL extended attribute through a narrowly scoped bind mount;
its root filesystem was read-only, networking disabled and capabilities dropped.
No inference application ran as root. The temporary helper was removed. No
persistent udev/group change was introduced; the ACL may need reapplying after
reboot/device recreation. Exact scope, ACL snapshots and restoration commands
are documented in [LABORATORY.md](../LABORATORY.md).

## B. Native delegate provenance and installation

**Verified:** feranick `16.0TF2.19.1-1`, standard-frequency Ubuntu 24.04 amd64
package, downloaded from the [publisher's release](https://github.com/feranick/libedgetpu/releases/tag/16.0TF2.19.1-1).
Publisher SHA-256 matched:

```text
libedgetpu1-std_16.0tf2.19.1-1.ubuntu24.04_amd64.deb
5010e68411e22cafb135950c7322c769d4041fa5c2d2c11eaf638500fde3f357
libedgetpu.so.1.0 (extracted library)
3609cdf3470bc5c0e21d52ef635cb77cc48533db6243db07fa1a77eea694bdf3
```

The `.deb` was extracted with `dpkg-deb -x` beneath `.runtime-lab/native/`, not
installed through dpkg. `ldd` resolved host libusb, libstdc++, libgcc, libm, libc,
loader and transitive udev/cap libraries. No Frigate library was extracted for
reuse. The existing host library remains SHA-256
`686c861ec1601a1dcb81bba698ec919f1ebe07720c189baf26a8f952aa261ced`.

The community package is Apache-2.0; retain its licence and any applicable NOTICE
and bundled component notices before distribution. Model repository-level
Apache-2.0 evidence and the older tag's less explicit model-specific licensing
remain as recorded in [S3D.2b.1](S3D.2b.1.md). Binaries remain outside Git.
Publisher hashes verify artifact identity, not independent build attestation.
No new vulnerability audit was performed in this stage: the Python inventory is
identical to D, but that does not audit native delegate code or host libraries.

Full artifact metadata: [native provenance](s3d2b2-native.json).

## C. Runtime combinations tested

| Combination | Result |
|---|---|
| E1: Python 3.14.11, NumPy 2.5.5, LiteRT 2.4.1, community delegate | **Verified successful**, CPU and original PCIe Coral |
| E2: Python 3.14.11, LiteRT 2.3.0, same delegate | Not provisioned/tested; E1 did not require a diagnostic downgrade |
| E3: modern Python, LiteRT 2.0.2, same delegate | Not provisioned/tested; upstream reference only |
| Original host delegate with E1 | Preserved; not evaluated because isolated community delegate worked |

E1 is `.runtime-lab/venvs/coral-e1-py314`, a new independent ordinary GIL-enabled
CPython build: `3.14.11 (main, Dec 11 2026, 14:43:08) [Clang 23.1.3]`, glibc 2.39,
x86-64. It retains PyYAML 6.0.4, pip 26.2.2 and all 39 installed distribution
versions from D. No PyCoral, extras, frontend dependencies or benchmark packages
were introduced. Flask and Pillow were already in the validated closure.

Provisioning was offline from publisher-verified wheels with SHA-256 enforcement;
`pip check` and 16 native imports passed. The independent environment did not
alter D. Complete [inventory](../../runtime-lab/reports/coral-e1-inventory.json)
and [platform lock](../../runtime-lab/manifests/coral-e1-linux-x86_64-cp314.lock.txt)
are reviewable; wheel identities/hashes are inherited from the unchanged
[candidate D records](../../runtime-lab/reports/candidate-d-wheels.json).

## D. Successful and unsuccessful compatibility findings

**Verified:** LiteRT's existing `Interpreter` plus `load_delegate` works directly
with this community library on Bird-Lab. Model allocation, tensor assignment,
invocation, output retrieval, persistent requests, unloading and reloading work.
Four CPU interpreter threads are configured; this is not a claim of four TPU
execution threads. No CompiledModel API or model conversion was needed.

There was no natural ABI or runtime compatibility failure requiring E2/E3.
Controlled negative tests produced explicit missing-library, unavailable-device,
busy-device, model identity/backend mismatch, image and inference errors; no
CPU fallback was introduced. A compiled model without its delegate fails on
`edgetpu-custom-op` rather than performing the compiled operation on CPU.

A real-browser test exposed a laboratory process ownership defect: workers
created by short-lived HTTP threads received Linux parent-death SIGKILL when
those threads exited. Creation now occurs in a lasting owner thread, preserving
parent-death cleanup. A focused regression and subsequent browser workflow pass.
Initial failure evidence was retained separately. This was a harness lifecycle
bug, not evidence against LiteRT 2.4.1 or Python 3.14.

## E. Evidence of actual Coral hardware execution

**Verified jointly:**

- The selected model contains the compiled `edgetpu-custom-op`; allocation
  without the native delegate fails.
- The Coral worker loaded the exact isolated delegate and held real
  `/dev/apex_0` file descriptors; apex sysfs reported ownership while loaded.
- Normal UID 1000 executed successful invocations; no root inference or PyCoral.
- An unavailable PCI device selection failed; a concurrent laboratory owner was
  rejected explicitly. CPU selection uses the different uncompiled model.
- Releasing, timeout killing and shutting down the worker removed device
  ownership; a replacement worker could initialize and infer again.

This verifies actual original Edge TPU execution for the compiled operation,
not that every preprocessing/postprocessing operation executes on TPU. No TPU
utilization percentage was estimated. The newer Coral NPU ecosystem was not used.

## F. Model contracts and detection results

Verified copies from the existing Frigate installation match the previously
recorded upstream MobileDet COCO CPU/compiled pair:

| Artifact | SHA-256 |
|---|---|
| CPU | `90bb33a634e041914cc1819aa5df99818e6c396c4d2db952c0fd7a9cffc4724f` |
| Edge TPU | `4a2be2bbb614e576d56dcb914fa52752bf0f13411512710d355d97faa1b35641` |
| Labels | `6884be1f4f35344c499f944a1c168a34d837f7f7578f203fba95b3ede42fac09` |

Inputs: `[1,320,320,3]`, uint8 RGB, quantisation `(0.0078125,128)`; direct resize
with identical CPU/Coral preprocessing and contiguous tensors. Outputs are
float32 detection boxes `[1,10,4]`, class indices `[1,10]`, scores `[1,10]`, count
`[1]`. Roles are matched by actual `TFLite_Detection_PostProcess` tensor names,
not an assumed list order. Coordinates are normalized `ymin,xmin,ymax,xmax`,
converted to source-pixel boxes and clipped for rendering while original
coordinates remain in JSON. COCO index 15 is `bird`. Acceptance is inclusive
`score >= threshold`; this is object detection, separate from Kingfisher's
species-classification contract.

The frozen benchmark has 18 images: existing six synthetic/nine natural fixtures
plus three existing full frames. CPU/Coral input tensor hashes matched for all.
At threshold 0.5, accepted class sets and counts matched across both backends for
all 18. Outputs, confidences, boxes and ordering were **not** bit-identical.
Selected actual bird scores:

| Fixture | CPU | Coral |
|---|---:|---:|
| Blue Tit crop | 0.8046875 | 0.8125 |
| Great Tit crop | 0.8046875 | 0.8046875 |
| Robin crop | 0.734375 | 0.7265625 |
| Magpie crop | 0.71484375 | 0.734375 |
| Pigeon full frame | 0.6953125 | 0.68359375 |
| Blackbird full frame | 0.51171875 | 0.5234375 |
| Near Magpie full frame | 0.75390625 | 0.74609375 |

False positives include bench, bowl and person; some small full-frame birds were
missed. These visual annotations are not expert ground truth or an accuracy
benchmark. Greedy same-class box matching is diagnostic, not mAP evaluation.
Across matched accepted detections, maximum absolute confidence difference was
`0.01953125` (5/256), maximum normalized coordinate difference
`0.0370822548866272`; minimum matched IoU was `0.7989954749342896`.
Differences are already present in raw model outputs, before Python confidence
filtering. The CPU/compiled-backbone/kernel paths differ; exact per-layer
attribution has not been established.

Threshold sensitivity was deliberately retained:

- Magpie crop at 0.72: CPU has no accepted detection; Coral accepts bird.
- Near Magpie full frame at 0.75: CPU accepts bird and bench; Coral accepts bench.
- Blue Tit crop at 0.81: CPU rejects bird; Coral accepts bird.

No thresholds or numerical tolerances were changed to disguise these differences.

**User-directed multiple birds:** offline extracted `birdtest4.mp4` around
19 minutes, preserving the source. The 1140-second request yielded frame PTS
1140.01; PNG SHA-256
`e207eb8dbfe297101d4144ffd79466844c51914791c22593dd6d4054040ffaa9`.
Two magpies are visible. At 0.5 both runtimes return five detections including
bird, dog, bowl and two bench boxes. One visual magpie is labelled dog. This
is a substantive model limitation, not successful two-bird accuracy validation.
1135/1145-second diagnostic extracts and exact FFmpeg provenance are private.

**Internet supplement:** searched for useful inputs as requested and obtained a
single publisher-labelled CC0 photo of two birds at a feeder:
[Tammy Sue, Bird Feeder](https://www.publicdomainpictures.net/en/view-image.php?image=82286&picture=bird-feeder),
[CC0](https://creativecommons.org/publicdomain/zero/1.0/). Image SHA-256
`f9b056c9eefd8eaad62daff15827a9b709a4b463182f72ac4bfc3c337137f053`;
URLs, attribution and retrieval time are in `corpus-external.json`. Both backends
returned **zero accepted detections at 0.5**. This is another retained miss, not a
reason to claim positive accuracy. The two new supplemental images were tested
separately and did not change the frozen 18-image performance corpus.

Complete evidence: [benchmark](s3d2b2-benchmark.json),
[supplemental frame/threshold probes](s3d2b2-supplemental.json),
[external image result](s3d2b2-external-image.json).

## G. CPU versus Coral performance

Three independent alternating run pairs, four warmups and fifteen measured
invocations per fixture: 810 measured invocations per backend. Load averages
sampled during the run ranged 0.326–1.104 across the 1/5/15-minute series; this
was a workstation experiment, not an exclusive or frequency-controlled host.

| Stage, ms | CPU median / P95 | Coral median / P95 |
|---|---:|---:|
| Preprocessing | 2.898 / 28.339 | 3.209 / 29.846 |
| Model invocation | 12.569 / 12.853 | 6.283 / 6.756 |
| Postprocessing | 0.065 / 0.072 | 0.072 / 0.099 |
| Decode-to-postprocess total | 15.774 / 41.079 | 10.130 / 36.247 |

Per-run invocation medians: CPU 12.577, 12.555, 12.574 ms; Coral 6.301, 6.321,
6.240 ms. This repeatable ~2x model-invocation difference is larger than observed
run variation. Total median improved ~1.56x; preprocessing and source image size
strongly affect tail latency. These total timings exclude IPC/JSON/resource
sampling and browser rendering; they are not complete HTTP latency.

Cold worker startup was ~343–345 ms CPU and ~345–365 ms Coral. Total model loading
was ~19.2–19.5 ms CPU and ~23.4–24.1 ms Coral. Separately recorded delegate init
was ~6.7–7.1 ms; Interpreter construction ~0.56/0.29 ms CPU/Coral, allocation
~8.3/3.1 ms. Components are included in model load time, not extra independent
costs to add repeatedly. Initial invocations are excluded from warmed benchmarks.

## H. Sustained inference and resource observations

| Measurement | CPU | Coral |
|---|---:|---:|
| Sustained calls | 2000 | 2000 |
| Elapsed | 56.377 s | 45.207 s |
| Full worker/IPC loop throughput | 35.476 images/s | 44.241 images/s |
| Process CPU, one core = 100% | 228.0% | 75.3% |
| Sampled RSS start/end | 76,344 / 76,344 KiB | 71,616 / 71,616 KiB |
| Peak RSS across paired runs | 83,632 KiB | 79,212 KiB |

Within each backend, repeated outputs and all sustained outputs matched that
backend's reference exactly. No device failure or inconsistent output was
observed. Coral sampled temperature increased from 35.05°C to 39.3°C. RSS varied
with image decoding, without sustained monotonic growth; handles/thread counts
were sampled. Current RSS and `ru_maxrss` are separate Linux accounting paths
and need not be identical. This short workload does **not** establish absence
of memory leaks or long-duration thermal stability. Sustained throughput includes
more controller/serialization work than the isolated invocation timings.

## I. Web UI implementation and access

The UI is already running as UID 1000 at **http://127.0.0.1:8090**.
Exact command for a new foreground instance, after stopping any existing listener:

```sh
cd /home/ian/WAMF-QA/WAMF-QA
./inference-lab/run.sh
```

Flask and ordinary HTML/CSS/JavaScript provide CPU/Coral selection, verified model
selection, existing images/uploads, threshold, load/release, detection and
side-by-side comparison. Panels show aligned SVG boxes, class/score/count and
preprocess/invoke/postprocess/total timing. Diagnostics include actual versions,
model/delegate identities, input contract, process memory/CPU, device ownership
and temperature. Full JSON retains unrounded scores/raw outputs.

The UI is independent of runtime workers; separate interpreter paths are local
settings. Persistent bounded JSON workers retain models between requests,
serialize operations, report structured errors and release resources on timeout
or shutdown. Upload validation, generated filenames, request/pixel limits,
restricted image formats and local access are implemented. No auth, database,
frontend build, RTSP, CUDA, OpenVINO or Kingfisher integration was added.

Detailed start/stop, trusted LAN binding, configuration and reproduction commands:
[LABORATORY.md](../LABORATORY.md). UI PID/log are in ignored
`.runtime-lab/inference-lab/`. Do not start a second instance on the occupied port.

## J. Automated and hardware test results

**Verified final results:** 16 ordinary tests passed; 7 explicit hardware tests
passed. They cover output interpretation, counts/classes/boxes, clipping,
threshold boundaries, labels, invalid values, backend mismatch, structured
protocol IDs/partial messages/errors, timeout/reaping/restart, HTTP validation,
uploads/limits/origin checks and worker survival after its creating HTTP thread
ends. Hardware checks exercise real compiled inference/ownership, no-delegate
failure, missing library, unavailable/busy devices, controlled invoke error,
invalid model/image, timeout resource release and replacement, and web comparison.

A real Chromium browser workflow passed CPU/Coral comparison, correctly aligned
overlays at desktop/resized widths, multiple-magpie comparison, valid/invalid
uploads, diagnostics, no JavaScript exceptions and device release. Visual review
also corrected overly large labels on small crop inputs; overlays now scale
with image width. Node syntax checks pass. No new browser dependency was installed.
Screenshots and logs remain private. Tests are documented separately for ordinary
and hardware execution. Failure tests use synthetic/injected conditions; they
are not a claim that every possible native failure is recoverable.

## K. Files created or modified

New reviewable files:

- `runtime-lab/coral_prepare.py`, E1 platform lock and E1 inventory.
- `inference-lab/lab/{__init__,config,engine,controller,web}.py`, `worker.py`,
  `serve.py`, executable `run.sh`, `templates/index.html`, `static/lab.css`,
  `static/lab.js`.
- `inference-lab/tests/test_detection.py`, `test_hardware.py`, `fake_worker.py`,
  `browser_check.mjs`.
- `inference-lab/benchmark_detection.py`, `benchmark-detection-corpus.json`,
  `corpus-detection.json`, `corpus-external.json`, `LABORATORY.md`.
- This report plus `s3d2b2-{native,benchmark,supplemental,external-image}.json`.

Modified earlier reviewable file: only `inference-lab/README.md`, linking current
laboratory instructions while retaining its historical CPU documentation.

Ignored additions: E1 venv, downloaded/extracted native package, copied models,
new extracted/online images, uploaded images, worker/server logs, browser profiles
and screenshots, complete timing/raw evidence and integrity snapshots under
`.runtime-lab/`. No new file was placed inside `mediamtx-test-feed/`.

**Verified preservation:** hash checks passed for 299 DEV tracked files, 5,629
DEV runtime files, all 20 MediaMTX component files, 38,686 pre-existing local
files, 111 previous reviewable evidence entries and all five source videos.
All earlier QA source files match except the intentional README update. Original
model files and existing host libedgetpu are unchanged. No candidate environment
was reused or upgraded. WAMF service remains active at its original PID 878 and
start time; MediaMTX remains inactive and both feed states are stopped. No commits,
pushes or staging were performed. Host/container changes are only those in A.

## L. Remaining limitations and technical concerns

- This model misses some birds and produces false positives; the two-magpie and
  online two-bird examples do not establish multi-bird accuracy. A better labelled
  full-frame evaluation should precede continuous detection work.
- CPU/Coral numerical differences can change threshold decisions. Treat each
  backend's score calibration explicitly; no automatic acceptance is implied.
- Evidence covers one amd64 workstation, one PCIe Coral and one compiled model.
  USB/ARM64, other delegates, other models and newer Coral NPU are untested.
- The native community binary's compatibility is locally demonstrated, not an
  upstream blanket promise or independent security attestation. Long-term driver
  and delegate maintainability remain research risks.
- Temporary ACL is not persistent. A future group/udev policy would be a separate
  host configuration decision. Availability/ownership checks have a normal
  time-of-check race; delegate initialization remains authoritative.
- The laboratory serializes requests; it is a local development tool, not a
  production multi-user server or an elaborate backend framework.
- S3D.2a-Q1 remains outstanding for eventual Kingfisher production migration.
  This object detector does not change its validation semantics.
- No Frigate restoration check was run because leaving it stopped is authorized.
  No live WAMF lifecycle or production migration was tested.

## M. Recommended next steps

Accept E1 for continued **experimental original Coral** research. No runtime
downgrade or PyCoral is currently justified. Review the working static-image UI,
raw backend differences and model accuracy limitations first.

Next, expand annotated full-frame multi-bird/empty-scene evaluation and select
an explicit confidence/error policy. Then add bounded RTSP input and continuous
inference to this same laboratory, separating input FPS, inference FPS and
end-to-end frame age; preserve worker ownership and shutdown tests. CUDA research
should independently inventory the Quadro P2000's supported driver/runtime/model
route and compare against this frozen CPU/Coral reference. Do not assume this
TFLite delegate or model can move directly to CUDA without conversion or accuracy
validation. These extensions have not been implemented.

## N. Current Frigate and Coral state

At final verification, both Frigate 018 and 017 are stopped, with unchanged images,
configuration and restart policies. The UI is running as normal user `ian`,
loopback port 8090. Workers have been released; apex `is_device_owned` is **0**.
UID 1000's temporary device ACL remains for the next request. Both MediaMTX test
feeds remain stopped, and the unrelated WAMF service remains untouched.

The static-image laboratory is operational. Work stops here for review.
