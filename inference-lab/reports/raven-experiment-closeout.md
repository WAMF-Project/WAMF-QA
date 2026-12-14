# Raven feasibility experiment — final closeout

**Closed successfully, 14 December 2026. All agreed proof-of-concept objectives achieved.**
The user approved the ignore rules, complete file inventory and four-commit
preservation/publication strategy. This
summary supersedes historical statements such as “ready for manual testing”,
“CUDA future work” and requests for further feasibility stages in earlier reports.
Those reports and unsuccessful attempts remain preserved as historical evidence.

The user confirms manual end-to-end validation of **both Coral and CUDA detection
with shared LiteRT species classification under Python 3.14.11**: both correctly
identified wood pigeons (`Columba palumbus`) with accurate bounding boxes. This is
the final acceptance observation, supplied at closeout; no additional manual-run
timings or accuracy dataset are inferred from it. No hardware experiment,
dependency installation, prototype feature or refactor was performed for closeout.
WAMF-DEV and Kingfisher were not modified. After approval, the next development
activity is **Kingfisher migration to Python 3.14**; whole-application compatibility
still belongs to that separate activity.

## Validated architecture

```text
Separate MediaMTX test-feed publisher (existing, independently managed)
  rtsp://bird-lab:8555/birdtest — compressed H.264 video
    -> go2rtc 1.10.0, one maintained/preloaded upstream connection, stream copy
       -> native MSE/fMP4 WebSocket direct LAN preview :11984 (optional browser)
       -> independent loopback RTSP :18554/qa_preview
          -> FFmpeg RGB decode -> bounded latest-frame scheduling, target 5 FPS
             -> Coral MobileDet OR CUDA SSDLite detector
                -> exact inference frame + highest-confidence bird crop
                   -> bounded asynchronous shared LiteRT CPU classifier
                      -> retained annotated event cards/status :11985
```

“Independent RTSP ingestion” means the processing consumer has its own loopback
RTSP connection and lifetime, independent of the browser. go2rtc shares a single
upstream camera connection. Detection and classification start without a browser,
continue while optional video is viewed, and continue after it closes. Preview
copies/remuxes compressed video; only the inference path decodes it. No continual
JPEG preview encoding is needed. Cards use the actual completed inference frame,
native-coordinate boxes and completion timestamps, rather than a newer polled
frame. There is no synchronised overlay on the live preview.

Shared classification uses one persistent owned subprocess in the Coral Python
environment for either detector. It encloses/clips fractional bird boxes, converts
the crop to RGB, performs direct Pillow BICUBIC 224×224 resize, and supplies
contiguous `(1,224,224,3)` uint8 data. Input/output quantization is
`(0.0078125,128)` / `(0.00390625,0)`. Embedded labels contain 965 entries, background
index 964. Ranking is stable, with up to five candidates at score ≥0.05;
acceptance requires a non-background winner **strictly above 0.7** by default.
Rejected/background candidates remain visible as Unconfirmed.

## Validated platform and identities

| Component | Validated configuration |
|---|---|
| Bird-Lab | Linux x86-64, Ubuntu 24.04.5 LTS; Intel Core i5-8500 @ 3 GHz, six logical CPUs |
| Python | CPython 3.14.11, standard GIL, both detector environments and shared classifier |
| Coral | Original PCIe Edge TPU, `/dev/apex_0`, explicit `pci:0`; LiteRT Interpreter external delegate, no PyCoral or CPU fallback |
| Coral native delegate | Isolated community `libedgetpu1-std 16.0tf2.19.1-1.ubuntu24.04`; system library/driver unchanged |
| Coral detector | Compiled MobileDet COCO, 320×320 uint8, full frame, confidence threshold 0.5 |
| CUDA | NVIDIA Quadro P2000, 5120 MiB, capability 6.1; driver 580.196.07 |
| CUDA detector | SSDLite320 MobileNetV3 Large COCO_V1; native RGB transported to GPU, model transform/box mapping, threshold 0.5 |
| CUDA packages | torch 2.10.0+cu126; torchvision 0.25.0+cu126; runtime wheel 12.6.77 (torch CUDA 12.6); cuDNN wheel 9.10.2.21 (runtime 91002); cuda-bindings 12.9.4 |
| Shared classifier | ai-edge-litert 2.4.1, CPU/XNNPACK, four threads; NumPy 2.5.5; Pillow 13.0.0 |
| Media | go2rtc 1.10.0 (e220416), unmodified pinned VideoRTC; host FFmpeg 6.1.1-3ubuntu5 |

Full dependency versions and wheel hashes remain in
[`coral-e1-linux-x86_64-cp314.lock.txt`](../../runtime-lab/manifests/coral-e1-linux-x86_64-cp314.lock.txt),
[`cuda-requirements.txt`](../cuda-requirements.txt), the runtime inventories, and
the private classifier dependency inventories. Both environments passed `pip check`.
The CUDA environment does not require LiteRT; the shared classifier uses Coral's
environment. The CUDA binding version is not the installed toolkit version.

| Artifact | SHA-256 |
|---|---|
| Coral compiled detector | `4a2be2bbb614e576d56dcb914fa52752bf0f13411512710d355d97faa1b35641` |
| Isolated delegate ELF | `3609cdf3470bc5c0e21d52ef635cb77cc48533db6243db07fa1a77eea694bdf3` |
| CUDA detector weights | `a79551df90c79834bcd3bb3845ef9d966b5449a3a9b2833ae8404778ca5d65d2` |
| Shared bundled species model | `95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093` |
| go2rtc ELF | `8f62906778a00f4ea99d596f840f214ff413a8d7533d570ee978499e09fc0f5a` |
| Upstream VideoRTC JS | `3fc4141c0a1540f02b13c9d3a23619ca3886a6d3f021ac8d7454f118796e88fa` |

## Measurements and acceptance evidence

The successful **600-second Windows Wi-Fi direct LAN** preview is preserved at
`.runtime-lab/go2rtc-v1.10.0-eckt3u63/`: matching browser/server records report
`completed_deadline`, 600006.4 ms, 1280×720, 17862 presented frames / 17855
callbacks, 36 native drops, 360.6 ms startup, maximum between-callback gap
950.0 ms, 19 native stalls totalling 2039.0 ms, 154889664 media bytes, one
connection attempt/open, zero media errors, recoveries or control failures, and
verified cleanup. Final playback was active, with 0.609 s received-edge distance.
This is successful preview feasibility, not a claim of zero stalls or measured
source-to-screen latency. The earlier interrupted SSH/Wi-Fi run `ju9pymdl` and
its observer limitations remain preserved and are not substituted for this run.

| Final shared-classifier smoke observation | Coral | CUDA |
|---|---:|---:|
| Processed frames before browser / after unattended second event | 8 / 151 | 8 / 152 |
| Completed events / classification failures | 2 / 0 | 2 / 0 |
| Bird-positive results suppressed by cooldown | 149 | 126 |
| Event interval | 30.023 s | 30.100 s |
| Recent detector FPS | 4.995 | 4.996 |
| First detection confidence | 72.66% | 92.75% |
| First / second wood-pigeon species confidence | 96.09% / 96.48% | 82.42% / 95.70% |
| Observed classifier execution | 4.34–7.51 ms | 4.21–8.49 ms |

The classifier preflight executed the real model 19 times (four warmup, 15
measured), median 3.55 ms. Six parity fixtures matched actual WAMF preprocessing
bytes and ranked LiteRT results exactly, using read-only AST-selected functions.
Both final hardware/browser smokes confirmed events before browser access and
after leaving the page, image/frame/crop-tensor hash agreement, stable worker and
decoder PIDs, and a single upstream camera connection. Automated screenshots/DOM
show labels and boxes; the user's subsequent physical manual inspection supplies
the final acceptance stated above.

Earlier controlled CPU/Coral MobileDet measurements (810 warmed invocations each)
recorded invocation median/P95 12.569/12.853 ms CPU and 6.283/6.756 ms Coral;
decode-to-postprocess totals 15.774/41.079 and 10.130/36.247 ms. They exclude
IPC/browser costs. The CUDA compatibility probe recorded 210.0 ms first forward,
43.1/42.8 ms subsequent forwards, CUDA convolution/NMS and CUDA model outputs.
The integrated CUDA smoke sampled 34.7–95.4 ms model calls, ~5.1 FPS, 9% GPU
utilisation and 126 MiB worker VRAM (131 MiB GPU-wide). These are different
workloads/models and sparse observations, not a Coral/CUDA accuracy or speed
ranking, production capacity test or long-term memory guarantee.

Final recorded regression suite: **136 Python tests, 127 passed, nine explicit
hardware/RTSP opt-ins skipped; all four JavaScript test files passed**. Focused
checks include crops/coordinates, confidences, bounded async queue, cooldown,
camera isolation, retention, shutdown and media lifecycle. Host rerun passed
after sandbox socket restrictions; those sandbox errors are preserved separately.
Syntax and dependency consistency checks passed. These results are preserved
from implementation validation, not rerun or added to cumulatively for closeout.

### Evidence map

| Preserved source | Purpose |
|---|---|
| [Coral POC](S3D.2b.4-raven-coral-poc.md) / [visual cards](S3D.2b.4-raven-visual-detections.md) | Hardware execution, preview independence, exact-frame boxes, cleanup |
| [CUDA POC](S3D.2b.4-raven-cuda-poc.md) / [preflight](S3D.2b.4-raven-cuda-preflight.md) | Python 3.14 CUDA compatibility, package/model provenance and measured resources |
| [Species implementation](raven-species-classification.md) | Final shared-classifier contracts, parity, regression and both backend smokes |
| [Direct LAN implementation](S3D.2b.4-go2rtc-direct-lan.md) / [earlier interrupted-run review](S3D.2b.4-go2rtc-manual-wifi-review-20261213.md) | Transport design/security and historical measurement caveats |
| `.runtime-lab/go2rtc-v1.10.0-eckt3u63/` | Successful full direct LAN preview; supersedes earlier pending-manual-preview status |
| `.runtime-lab/go2rtc-v1.10.0-kxm9gngy/`, `...-u74r4fiq/` | Final Coral/CUDA classified event raw evidence |
| `.runtime-lab/evidence/raven-classifier/` | Parity, preflight, installed dependencies, test logs and independent cleanup |
| `.runtime-lab/raven-cuda-python314-_gmfs3l3/` | CUDA installation report, compatibility probe and validation |
| `.runtime-lab/evidence/raven-closeout-20261214/` | New read-only audit outputs and before/after host verification |
| [Curated closeout evidence](raven-closeout-evidence.json) | Safe selected metrics, source hashes, manual acceptance and host cleanup summary |
| [Exact Git inventory](raven-closeout-git-inventory.json) | Per-file inclusion inventory, sizes/hashes and exclusion categories |

Raw/private evidence remains local and ignored, including unsuccessful attempts.
Curated JSON summaries, model identities, dependency locks, numerical comparison
results and implementation reports are intentional preservation artifacts even
when generated by scripts. They remain trackable. No existing evidence was deleted
or overwritten. Keep the ignored tree as a private archive; Git alone will not
reconstruct it. No new external backup was made by this closeout.

## Reproducible environment and startup

The preserved Bird-Lab environments are ready to reuse. Do not recreate or install
over them. The following setup recipe is for a **fresh isolated QA checkout** with
the archived `.runtime-lab` inputs restored, Python 3.14.11 standard-GIL interpreter,
compatible host drivers/device permissions, FFmpeg and user-systemd available.
No installation commands below were executed during closeout.

```sh
set -eu
cd ~/WAMF-QA/WAMF-QA
# Fresh checkout only; refuse to replace either existing environment.
test ! -e .runtime-lab/venvs/coral-e1-py314
test ! -e .runtime-lab/venvs/cuda-py314
.runtime-lab/python/cpython-3.14.11-linux-x86_64-gnu/bin/python3.14 -m venv .runtime-lab/venvs/coral-e1-py314
.runtime-lab/venvs/coral-e1-py314/bin/python -m pip install --no-index --find-links .runtime-lab/downloads/wheels-candidate-d-py314 --only-binary=:all: --require-hashes -r runtime-lab/manifests/coral-e1-linux-x86_64-cp314.lock.txt
.runtime-lab/venvs/coral-e1-py314/bin/python -m pip check
.runtime-lab/python/cpython-3.14.11-linux-x86_64-gnu/bin/python3.14 -m venv .runtime-lab/venvs/cuda-py314
.runtime-lab/venvs/cuda-py314/bin/python -m pip install --only-binary=:all: --require-hashes -r inference-lab/cuda-requirements.txt
.runtime-lab/venvs/cuda-py314/bin/python -m pip check
```

CUDA's manifest uses exact upstream wheel URLs/hashes; it requires network access
or a matching private wheel archive. The original install report records resolved
versions/provenance. Historical Coral provisioning is in
[`coral_prepare.py`](../../runtime-lab/coral_prepare.py); it intentionally refuses
existing outputs and should not be rerun against preserved evidence/manifests.
Interpreter/bootstrap provenance is in `runtime-lab/reports/python-3.14.11.json`
and `bootstrap-wheel.json`; earlier preparation commands remain in
[`runtime-lab/README.md`](../../runtime-lab/README.md).

Restore/verify the pinned artifacts above at these exact paths before startup:

- `.runtime-lab/models/bundled-1.tflite` and embedded labels (shared classifier).
- `.runtime-lab/detection-models/edgetpu_model.tflite`, `cpu_model.tflite` and
  `labelmap.txt`; their hashes are in `inference-lab/lab/config.py`.
- `.runtime-lab/native/feranick-16.0tf2.19.1/usr/lib/x86_64-linux-gnu/libedgetpu.so.1.0`.
  The archived `.deb` can be extracted with `dpkg-deb -x` into that private native
  directory, without installing a host package. Package SHA-256 is
  `5010e68411e22cafb135950c7322c769d4041fa5c2d2c11eaf638500fde3f357`.
- `.runtime-lab/cuda-models/ssdlite320_mobilenet_v3_large_coco-a79551df.pth`.
- `.runtime-lab/go2rtc-cache/v1.10.0/go2rtc_linux_amd64.tar.gz`; the harness checks
  its pinned identity and extracts a per-run executable. Upstream URL/hash and
  player validation are retained in `go2rtc_eval/harness.py` and run identities.

A Git-only clone intentionally lacks these binaries/media and private settings.
Restore the archived artifacts rather than silently choose newer packages/models.
With the separate RTSP feed already available, **run one backend at a time**:

```sh
cd ~/WAMF-QA/WAMF-QA
sh inference-lab/raven-coral.sh --event-cooldown 30
# After stopping Coral and waiting for cleanup verified:
sh inference-lab/raven-cuda.sh --event-cooldown 30
```

Open `http://192.168.1.98:11985/` on the authorised laptop; optional native preview
is `http://192.168.1.98:11984/live.html`. Detection/classification already run.
Use `--allowed-client WINDOWS_IPV4` if the laptop changes from 192.168.1.58.
`--species-threshold` defaults to 0.7; `--seconds` is bounded 20–900, default 600.
Stop with foreground Ctrl+C or the finite deadline; wait for `cleanup verified`.
The launchers reuse temporary ports and refuse conflicting accelerator ownership.
No launch was needed for closeout.

## Limitations and future work

- The 30-second per-camera cooldown is temporary event suppression, measured from
  admission; it can miss new arrivals, selects one bird per event, and provides no
  tracking or temporal consensus. Queue is bounded to one in-flight event.
- Cards are volatile: 12 events / 8 MiB; cooldown/history reset on restart.
  Recording, clips, durable event storage and persistence are deferred.
- Temporary unauthenticated, unencrypted trusted-LAN exposure only. Media binds
  192.168.1.98:11984 without a client IP allowlist; status binds :11985 with the
  laptop/server allowlist; restream is loopback :18554. Same-origin checks are
  not authentication. Restricted modules/routes, bounded run lifetime and
  go2rtc's 512-MiB/128-task/NoNewPrivileges containment remain laboratory guards.
  Known upstream RTSP allocation and source/SSRF concerns preclude treating this
  as production security approval. Historical password files must stay private.
- Production scalability, multiple cameras/viewers, resilience, long-term memory
  behaviour and deployment security are untested. No general accuracy benchmark,
  Coral/CUDA equivalence, source-to-screen latency or hardware decode claim.
  Native player visibility suspension and observer terminal-gap/heartbeat limits
  remain documented; they do not make processing browser-dependent.
- **OpenVINO CPU/iGPU evaluation and benchmarking on older CPUs are future Raven
  investigations, not unfinished requirements or closeout blockers.**

## Shutdown verification

At **2026-12-14 12:16:52 UTC**, host-level inspection confirmed no Raven/go2rtc,
detector, decoder, classifier or monitor processes and no listeners on 8090,
11984, 11985, 18554 or the old 21984 test port. No `wamf-go2rtc-qa-*` user units
were loaded. `/dev/apex_0` had no fuser owner; NVIDIA compute-process query was
empty, utilisation 0%, VRAM 3 MiB (idle baseline, not an experiment allocation).
No experiment RTSP reader remained in the host socket record.

Closeout discovered the older laboratory `serve.py` process PID **1228152** on
0.0.0.0:8090. Its exact QA command identity was checked, then SIGTERM invoked its
existing shutdown handler; the PID disappeared and its listener closed.
The separate publisher PID **1812934**, owned by the test-feed application, still
streams `/videos/birds-720p30-gop30-20min.mp4` to MediaMTX. MediaMTX/test-feed
services/listeners are independently owned and were deliberately left running.
Existing WAMF-DEV processes were also left untouched. Host-before/after JSON
provides the raw verification; the initial sandbox check could not see host
resources and was not used as shutdown proof.

## Git preservation review and approved commit contents

Initial state: **16 tracked files, 265 untracked files, no tracked modifications
or staged changes**. Existing history is four commits, ending at `0f29bb2`.
`inference-lab/` and `runtime-lab/`, including implementation reports and manifests,
were untracked at initial review. New closeout files are additional to those
counts, giving 268 approved additions and 284 total preserved files. The companion
inventory records the final file hashes. The 16 originally tracked files remain
unchanged. No untracking or history rewriting is authorised or required.

| Inclusion/exclusion inventory | Proposed treatment |
|---|---|
| Existing 16 tracked files, principally MediaMTX source/tests/docs | Retain unchanged; no tracked generated files or credentials identified |
| Root `.gitignore` | Approved additions applied; preserve in the first commit |
| `inference-lab/` Python/JS/shell/CSS/HTML source, tests, corpus manifests, README/LABORATORY | Include; retain upstream player README/LICENSE/provenance |
| `runtime-lab/` provisioning, inventory, comparison/audit scripts, tooling constraints and scripts | Include; needed for reproduction |
| `runtime-lab/manifests/*`, `inference-lab/cuda-requirements.txt` | Include exact manifests, inventories, locks and hashes |
| Both `reports/` trees, runtime deferred report, `inference-lab/results/*.json` | Include curated implementation/validation/numerical evidence, including historical failures and patches |
| This closeout and its two curated JSON companions | Include; selected safe evidence crosses the private/Git boundary explicitly |
| `.runtime-lab/` (~14 GiB) | Keep privately, exclude all: venvs, interpreters, downloaded wheels/binaries/models/native libraries, media, run directories, raw benchmark samples, browser captures, configs, logs, PID files, old passwords and tokens |
| `.ruff_cache/`, lab/test-feed Python caches | Exclude; disposable tooling output |
| `mediamtx-test-feed/.env` | Retain locally, exclude; do not copy values into reports |
| Future raw captures/benchmarks | Write under `.runtime-lab/evidence/`, never blanket-ignore curated report/result JSON |

At initial review the root ignore covered `.runtime-lab/` and caches only within the two
laboratories. The feed's nested ignore covers `.env`, `.venv/`, `__pycache__/` and
`*.pyc`. Ruff's cache has its own generated ignore; rely on a root rule as well.
There is no configured global excludes file and `.git/info/exclude` contains only
comments. The current layout excludes downloaded go2rtc, weights, accelerator
artifacts, test videos and runtime configs because all are beneath `.runtime-lab/`.
The approved rules extend protection for common accidental alternate locations.

### Approved `.gitignore` diff (applied during preservation)

```diff
--- a/.gitignore
+++ b/.gitignore
@@ -4,3 +4,49 @@
 /inference-lab/**/__pycache__/
 /runtime-lab/**/.pytest_cache/
 /inference-lab/**/.pytest_cache/
+
+# Conventional Python environment names, including .venv314 / venv314.
+.venv*/
+venv/
+venv3*/
+# Python/test/tool caches anywhere in this repository.
+__pycache__/
+*.py[cod]
+.pytest_cache/
+.ruff_cache/
+.mypy_cache/
+.coverage
+.coverage.*
+htmlcov/
+/coverage.xml
+# Dependencies and browser-generated output, never source test scripts.
+node_modules/
+/inference-lab/test-results/
+/inference-lab/playwright-report/
+/inference-lab/.playwright/
+# Alternate private runtime/output roots; keep curated reports/results visible.
+/.runtime/
+/.tmp/
+/inference-lab/.runtime/
+/runtime-lab/.runtime/
+/inference-lab/downloads/
+/runtime-lab/downloads/
+/inference-lab/generated-media/
+/inference-lab/diagnostic-captures/
+/inference-lab/benchmark-runs/
+# Root/lab-local transient files; fixture directories remain trackable.
+/*.log
+/*.pid
+/*.sock
+/inference-lab/*.log
+/inference-lab/*.pid
+/inference-lab/*.sock
+/runtime-lab/*.log
+/runtime-lab/*.pid
+/runtime-lab/*.sock
+# Local credentials; example templates remain reviewable.
+.env
+.env.*
+!.env.example
+!.env.sample
+/.runtime-secrets/
```

Environment patterns cover conventional Python 3.14 names, with arbitrary-named
experiment venvs still covered by `.runtime-lab/`. Cache/coverage patterns remove
disposable outputs across components. Node dependencies and scoped browser outputs
cannot hide regression scripts. Named alternate runtime/download/media/capture/run
directories cover accidental output outside the standard archive. Runtime configs,
go2rtc executables, model weights and native artifacts must stay in those private
roots; there is deliberately no global `*.yaml`, `*.json`, `*.txt`, `*.bin`,
`*.png`, `*.mp4`, `*.tflite` or `*.pth` rule to hide source, manifests or legitimate
fixtures. `.env` rules protect local environments while permitting explicit
examples. `.runtime-secrets/` is a designated private config/key/token directory;
credentials must not be placed in arbitrary source paths. Browser screenshots,
traces and raw benchmark output belong in private runtime/output roots even when
their extensions could also describe a legitimate fixture. Existing redundant
lab-cache rules may be retained to keep this diff additive and focused.

No already-tracked file matches the proposed ignore additions. Adding rules would
not untrack existing files; no `git rm --cached` is required or proposed here.
Preservation stages only the approved explicit file lists, with staged path,
content, credential and size checks before each commit. The ignored evidence tree
is never force-added. Positive/negative ignore cases were repeated successfully
after applying the approved rules; all 284 approved/preserved files remain trackable.
The proposed inventory includes all prior runtime feasibility work supporting
Raven rather than losing its provenance in a Raven-only source selection.

### Sensitive information and repository history

All initial tracked/untracked candidates and every blob reachable from **all local
Git refs** were checked for private-key headers, common provider tokens,
credential-bearing URLs and secret assignments; suspicious assignments were then
inspected. No real secret was found in candidates or reachable history. Hits were
runtime token generation/access, redacted passwords and explicit synthetic test
credentials (`user:pass`, `user:secret`, `SYNTHETIC-*`). Tests exercising redaction
and secret parsing remain included. Local LAN IPs, usernames, filesystem paths,
model URLs and hashes are operational metadata, not credentials; they are visible
in preserved reports. Private `.env` contents and historical run passwords/tokens
were not promoted to Git. No claim is made that pattern scanning detects every
possible secret format or inspects remote-only/unreachable deleted history.

Reachable history contains **33 distinct blobs**, largest **20826 bytes**; no
large media, models, environments or diagnostic captures were found there.
The largest proposed existing candidate is
`inference-lab/results/numerical-baseline-v2.json` (**804927 bytes**); repeated
~680–750 kB numerical/corpus results are intentionally curated evidence, not an
unexpected binary payload. No initial candidate exceeds 1 MiB. The ignored tree
contains large installed CUDA/Python environments and downloaded artifacts; it
must remain private. No sensitive/large historical artifact requiring untracking
or history remediation was identified.

## Closeout disposition

**No genuine experiment blocker remains.** All feasibility acceptance requirements
are met, resources are released and implementation/evidence remain preserved.
The user approved four logical commits and a normal push to `origin/main`.
Pre-publication fetch and direct remote inspection matched local HEAD
`0f29bb223da76e8fea35dd19ee4406884056fa2b`; no divergence was present.
The approved commit sequence is:

1. `chore: exclude private QA runtime artifacts and local environments`
2. `test: preserve Python runtime feasibility tooling and validation`
3. `feat: preserve Raven feasibility prototype and regression evidence`
4. `docs: formally close the Raven feasibility experiment`

The final inventory omits only its own size/hash to prevent circular content.
It records all other final file sizes and SHA-256 hashes, including `.gitignore`;
Git provides the committed blob hash for the inventory itself. Commit and remote
HEAD identities are verified through Git after creation/publication rather than
embedded recursively in their own commit. Private fixture/model/media restoration
requirements remain documented above; no private inputs or evidence are removed.
Production limitations and future Raven investigations are recorded scope
boundaries, not outstanding experiment requirements. Kingfisher migration is not
started by this preservation activity.
