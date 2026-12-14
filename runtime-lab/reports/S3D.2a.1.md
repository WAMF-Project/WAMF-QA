# S3D.2a.1 — preparation and CPU baseline

## Outcome

Completed in WAMF-QA. Python 3.14 is the preferred target; 3.13 is a control.
No candidate dependency combination was installed. OpenVINO and Python 3.15
remain deferred. The existing MediaMTX component and protected DEV files match
before/after SHA-256 snapshots.

## Layout and provenance

`runtime-lab/` owns provisioning/manifests/reports; `inference-lab/` owns the
standalone CPU harness, synthetic fixture definitions and sanitized results.
`.runtime-lab/` is Git-ignored and mode 0700, holding interpreters, baseline venv,
downloads, model copy, generated fixtures, caches, temporary files and private logs.
No future accelerator directories were created.

uv was absent. Official uv 0.13.14 was checked against its release asset digest
and publisher checksum. CPython 3.13.18 build 20261201 and 3.14.11 build 20261211
were verified against official Astral SHA-256 values before uv installation.
Both are ordinary GIL-enabled x86-64 GNU/Linux builds using Clang 23.1.3.
The uv catalogue path changed to `uv-python-managed`; its catalogue lacked
3.14.11, resolved through the official PBS release metadata and a verified local
custom catalogue. No substitute interpreter version was selected.
See `provisioning.json` for exact URLs/hashes and the attestation limitation.

## Reproduced dependency baseline

System CPython 3.12.3 (GCC 13.3.0) created a separate QA venv. Constrained pip
26.2.2 installed the exact 38 production pins using only verified wheels, then
offline hash-locked installation. `pip check`: **No broken requirements found.**.
All 16 native imports passed. All production versions and pip match DEV.
Seven test packages and optional Ruff 0.17.1 in DEV are intentionally absent.
No additional setuptools package was introduced.

The pip wheel hash and 452 matching installed package files are recorded in
`bootstrap-wheel.json`; all runtime wheel names, URLs, sizes and SHA-256 values
are in `baseline-wheels.json`. `baseline-inventory.json` records the complete
installed inventory and build details.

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
| numpy | 1.26.4 |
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

## CPU results

Model SHA-256: `95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093`.
Input: uint8 `[1,224,224,3]`, scale 0.0078125, zero 128.
Output: uint8 `[1,965]`, scale 0.00390625, zero 0.
Pillow RGB conversion and direct default resize, stable descending ranking,
inclusive 0.05 filter, five-result cap, background 964, strict threshold acceptance.
Four interpreter threads; CPU/default XNNPACK, no external accelerator delegate.

Each of six synthetic fixtures ran in a bounded independent native subprocess,
with four warmup and fifteen measured invocations. All 19 outputs matched per
fixture; a second independent run matched all non-timing fields exactly.
The known Kingfisher gradient regression matched background confidence 0.92578125.

| Fixture | Winning index | Confidence | Median invoke ms |
|---|---|---|---|
| black | 964 | 0.5703125 | 3.337 |
| white | 964 | 0.109375 | 3.410 |
| kingfisher-gradient | 964 | 0.92578125 | 3.352 |
| portrait-checker | 964 | 0.6796875 | 3.368 |
| grayscale | 964 | 0.70703125 | 3.388 |
| rgba | 964 | 0.9140625 | 3.322 |

All winners are background, rejected at the recorded thresholds. These are
contract/determinism observations, not accuracy claims. Timings are not isolated
from system load. Full raw tensors, float32 confidences, every class rank, label
hashes, image/tensor hashes, decisions and timing samples are preserved in
`../../inference-lab/results/baseline-cpu-py312.json`. No real private images or
unverified models were downloaded. Model licensing/provenance limitations from
the existing bundled artifact remain; its bytes are not placed in reviewable Git content.

## Candidate proposals

Each production manifest contains all 38 exact pins; each optional development
manifest adds the existing seven test pins unchanged.

- A: Python 3.12, NumPy 2.5.5, LiteRT 2.3.0; all other baseline pins retained.
- B: Python 3.13.18, NumPy 2.5.5, LiteRT 2.3.0; all other pins retained.
- C: Python 3.14.11, NumPy 2.5.5, PyYAML 6.0.4, LiteRT 2.3.0; all other pins retained.

These proposals were not installed, resolved or executed. NumPy 2.5.5 later
requires coordinating Docker/CI's Python 3.11 baseline. No multiprocessing code
was changed.

## Validation and protected status

Two controller tests passed: timeout kills/reaps its actual child, and external
output paths are rejected. Python sources parsed and Git diff whitespace checks
passed. This isolated stage does not run the live WAMF application or its full
test suite. Protected hashes match: 299 tracked DEV files, 5629 regular DEV venv
files and 20 MediaMTX component files. DEV remains at
`c65c30db6f37b1267a4858a41fca328f3342298c`, with its existing AGENTS.md modification.
WAMF service remains active with PID 878 and unchanged start time; the systemd
MediaMTX unit remains inactive. The test-feed status API confirms both birdtest
and birdtest2 are stopped. No service/container actions, commits or pushes occurred.

## Failures, limits and next stage

Initial metadata lookup used an old uv source path (404); the current published
path was used. The current catalogue schema was inspected and handled, and its
missing exact 3.14.11 entry was supplied from official PBS metadata. Initial
sandboxed service inspection could not reach the system bus; approved read-only
inspection succeeded. No dependency installation or inference failures occurred.
Publisher hashes were verified; independent Sigstore attestations were not.
Only Linux x86-64 and the existing bundled model were executed. ARM64, AIY artifact,
positive species decisions, accuracy and accelerator support remain untested.

Next S3D.2a.2: create a separate Python 3.12 environment using candidate A, hold
LiteRT/model/Pillow/fixtures/threads fixed, and compare complete tensors, numeric
validation, ranking, threshold behavior and timing against this immutable baseline.
Do not install B/C or change process architecture in that isolated NumPy stage.
