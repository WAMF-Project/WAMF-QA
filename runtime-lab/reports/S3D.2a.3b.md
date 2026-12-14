# S3D.2a.3b — Python 3.14 and PyYAML compatibility validation

## Outcome and evidence status

**Accept Python 3.14.11 candidate C and PyYAML 6.0.4 for continued experimental
CPU migration testing.** B1 first passed the YAML isolation gate against B; C
was provisioned only after that successful gate. No new classification or numerical
regression was observed. Production adoption remains conditional on Q1 resolution,
full application regressions and an explicit multiprocessing lifecycle decision.

“Verified” below means observed on Bird-Lab Linux x86-64 using these exact builds,
artifacts, synthetic tests and frozen corpus. It is not an ARM64, Docker, full
application or accelerator validation. Metadata compatibility alone was not used
as proof of working inference. Python 3.15 remains deferred. No LiteRT upgrade,
quantisation-validation fix or WAMF lifecycle change was implemented.

## A. Candidate environments and inventories

- B1: `.runtime-lab/venvs/candidate-b1-py313`, **3.13.18 (main, Dec  1 2026, 15:54:21) [Clang 23.1.3 ]**.
- C: `.runtime-lab/venvs/candidate-c-py314`, **3.14.11 (main, Dec 11 2026, 14:43:08) [Clang 23.1.3 ]**.
- Both are ordinary GIL-enabled builds (`Py_GIL_DISABLED` false; runtime GIL enabled).
- Already provisioned Astral interpreters were reused unchanged. Original archive
  identities, publisher URLs and SHA-256 values remain in `provisioning.json`.
- Both use pip **26.2.2**, NumPy **2.5.5**, LiteRT **2.3.0**, PyYAML **6.0.4**
  and Paho MQTT **2.1.0**. B → B1 changes only PyYAML 6.0.2 → 6.0.4;
  B1 → C changes the interpreter/build and required platform wheels, with all
  **39 distribution versions identical**.
- Existing C proposal comments were preserved verbatim. Installed inventories
  and this report establish its current experimental status.

| Distribution | B1 | C |
|---|---|---|
| ai-edge-litert | 2.3.0 | 2.3.0 |
| aiodns | 4.0.4 | 4.0.4 |
| aiohappyeyeballs | 2.7.1 | 2.7.1 |
| aiohttp | 3.14.5 | 3.14.5 |
| aiosignal | 1.4.0 | 1.4.0 |
| APScheduler | 3.11.3 | 3.11.3 |
| attrs | 26.1.0 | 26.1.0 |
| backports.strenum | 1.2.8 | 1.2.8 |
| blinker | 1.9.0 | 1.9.0 |
| certifi | 2026.10.23 | 2026.10.23 |
| cffi | 2.1.1 | 2.1.1 |
| charset-normalizer | 3.5.1 | 3.5.1 |
| click | 8.5.0 | 8.5.0 |
| Flask | 3.1.3 | 3.1.3 |
| flatbuffers | 25.12.19 | 25.12.19 |
| frozenlist | 1.8.0 | 1.8.0 |
| idna | 3.20 | 3.20 |
| itsdangerous | 2.2.0 | 2.2.0 |
| Jinja2 | 3.1.6 | 3.1.6 |
| MarkupSafe | 3.0.3 | 3.0.3 |
| ml_dtypes | 0.5.4 | 0.5.4 |
| multidict | 7.2.1 | 7.2.1 |
| numpy | 2.5.5 | 2.5.5 |
| paho-mqtt | 2.1.0 | 2.1.0 |
| pillow | 13.0.0 | 13.0.0 |
| pip | 26.2.2 | 26.2.2 |
| propcache | 0.5.4 | 0.5.4 |
| protobuf | 7.36.2 | 7.36.2 |
| pycares | 5.2.1 | 5.2.1 |
| pycparser | 3.12 | 3.12 |
| PyYAML | 6.0.4 | 6.0.4 |
| requests | 2.34.2 | 2.34.2 |
| tqdm | 4.70.1 | 4.70.1 |
| typing_extensions | 4.16.0 | 4.16.0 |
| tzdata | 2026.5 | 2026.5 |
| tzlocal | 5.4.4 | 5.4.4 |
| urllib3 | 2.8.0 | 2.8.0 |
| Werkzeug | 3.1.9 | 3.1.9 |
| yarl | 1.25.1 | 1.25.1 |

Full machine-readable records: `candidate-b1-inventory.json`,
`candidate-c-inventory.json`, and corresponding installed-inventory manifests.

## B. Installation and native compatibility — verified

Binary wheels only, without pin drift or source compilation. Every application
artifact filename and SHA-256 matched exact, non-yanked PyPI release metadata.
Original PyPI URLs and wheel sizes are in `candidate-b1-wheels.json` and
`candidate-c-wheels.json`; raw metadata and download/resolver logs stay private.

- B1: 38 verified application wheels, 56,424,138 bytes; C: 38 verified application wheels, 56,371,925 bytes.
- Reused the previously verified pip 26.2.2 wheel offline, SHA-256
  `fd7f4dfa8190e014013b9f08f3e973f4e4c26ffd179a204895533a7254813a70`.
  All **452 installed pip package files** match that wheel in each environment.
- Separate Linux x86-64 CPython 3.13/3.14 hash locks record all 38 application wheels.
- Resolver checks ran offline, followed by offline installation with required
  hashes, no index and no package cache. No application package was installed
  from source and no additional pin was altered.
- `pip check`: **No broken requirements found**, both environments.
- **16/16 native import checks passed** in each: NumPy, Pillow, compiled YAML,
  aiohttp, cffi/backend, pycares, MarkupSafe, ml_dtypes, protobuf, frozenlist,
  multidict, propcache, yarl, charset-normalizer and LiteRT.
- No WAMF modules or audit tools were loaded/installed as application dependencies.
- No installation conflict, native import failure or unapproved alternative arose.

## C. PyYAML findings — verified within synthetic scope

Read-only source inspection covered `app/config_loader.py`, `config_editor.py`,
`config_secrets.py`, `config_persistence.py`, `bootstrap.py` and
`model_catalogue.py`. Relevant code uses `safe_load`/`safe_dump` (commonly
`sort_keys=False`), wraps YAML errors at configuration/secrets boundaries, and
uses `_CatalogueLoader(yaml.SafeLoader)` to reject duplicate or non-string fields.
The harness executes selected actual source ASTs; source-function hashes are
recorded. It never imports the application or reads live configuration/secrets.

**41 cases passed** on B, B1 and C. B/B1 semantic records, source hashes, exception
types/controlled messages and all tested dump bytes match exactly. C matches B1.
No harmless formatting difference was observed in these fixtures.

Coverage includes nested mappings/sequences, Unicode, booleans/numbers/null,
quoted/unquoted YAML 1.1 scalars, timestamps, aliases, empty/comments/null documents,
malformed and multiple-document input, safe dump/load round trips, synthetic
configuration/secrets/catalogue structures, unsupported and Python-object tags,
compiled safe loader/dumper, and controlled config/secrets error wrapping.

Existing behaviours preserved:

- Ordinary `safe_load` duplicate keys use the last value, including nested keys.
- The custom catalogue loader rejects duplicate/non-string keys with
  `ModelCatalogueError`; YAML merge keys are rejected with `ConstructorError`.
- Unquoted `on`/`yes` are booleans and `007` is an integer; quoted forms remain strings.
  A secret password written as unquoted `on` is rejected by the existing string
  validation; quoted `"on"` is accepted.
- Safe loading empty/null input returns `None`; config helper fallback yields
  an empty mapping. Empty secrets are rejected by existing validation.
- Malformed secrets are wrapped in `SecretsValidationError` without disclosing
  the synthetic sentinel in the public exception message. Unsupported/unsafe
  tags are rejected. No unsafe object constructor is executed.
- `yaml.__with_libyaml__` is true and the compiled `.so` extension loads in both
  new environments. WAMF's Python `SafeLoader` selection is unchanged.

The synthetic catalogue tests cover parsing/loader semantics, not the complete
catalogue schema, persistence transactions, UI, migration or credential integration.

## D. Exact CPU inference comparisons — verified

Both serial pairs used L-R-R-L-L-R order, three independent runs per environment,
15 unchanged frozen images (six synthetic and nine full-frame/crop local-media
fixtures), four warm-ups and 15 measured invocations per image, four interpreter
threads and the existing CPU XNNPACK delegate. There were **675 measured invocations
per environment per pair**, 2700 measured and 3420 total native invocations across
the two pairs. Each image's 19 outputs were identical within each process.

Comparisons all passed with **exact values and tensor-byte SHA-256 equality**:

1. Every fresh B/B1 run against preserved B and original Python 3.12/NumPy 1 baseline.
2. Every fresh B1/C run against the frozen B1 control and original baseline.
3. The original six-image baseline synthetic subset against each pair's candidate.

Equal fields: fixture/model/label hashes, contiguous input tensor bytes, input and
output metadata, raw output bytes/values, confidence dtype and full unrounded
confidence values, rankings, top five, filtered categories, background flags,
threshold decisions and thread count. No tolerance or rounding was used in checks.
All independent B1/C runs therefore matched one another exactly as well.

Model: the unchanged Kingfisher `model.tflite`, copied in the earlier stage into
private QA storage; SHA-256
`95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093`.

- `probability-labels-en.txt`: `9931977128c4df7b8f01741509d907f0792bb8687eae1b5eca5068dafe5f3df2` (965 labels).
- `probability-labels.txt`: `24b64c5ed5cff98055d06e9705012c53c232a4aaf2e5cef821ac62282fac012d` (965 labels).

Input `[1,224,224,3]` uint8, quantisation `(0.0078125,128)`; output `[1,965]`
uint8, quantisation `(0.00390625,0)`. RGB conversion and existing direct Pillow
resize remain unchanged. Existing score prefilter 0.05, maximum five results,
background index 964 and strict `score > threshold` decisions remain unchanged.
Full confidence arrays, tensor hashes and decision records remain in results JSON.

## E. Numerical regression — verified

The unchanged suite ran under B1 and C: **108 arithmetic cases × all 256 uint8
codes**, **18 metadata cases**, **24 threshold probes**, equal-confidence ranking,
five-result boundary, background handling and contiguous tensor checks. It covers
zero/nonzero zero points, power-of-two/non-power-of-two scales, Python and NumPy
scalar parameters, float32/float64 promotion, ULP mismatches and nonfinite/invalid
metadata. Every field except the Python version matches B exactly in both new runs.
No new PyYAML- or Python 3.14-specific numerical difference was observed.

**S3D.2a-Q1 remains open and unchanged.** Preserved NumPy 1 → 2 evidence includes
84/108 strong-scalar promotion changes, 63 differing numerical vectors and 42
category-score lists; deliberately adjacent confidence thresholds can change.
The two rejected-to-accepted metadata cases, accepted boolean scale and uncontrolled
`None`-scale TypeError remain documented. No application semantics were changed
to obtain equality. Actual model/LiteRT scalar cases remain exactly equivalent.

## F. Positive classifications — verified outputs, limited accuracy scope

All listed output values and decisions match B, B1, C and original baseline.
The acceptance threshold here is strictly greater than 0.7.

| Frozen fixture | Top label | Exact confidence | Decision |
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

Blue Tit, Great Tit and Robin crops are positive accepted examples. Magpie crop
has the expected top label but remains below threshold. Full-frame confusions and
empty-scene low-confidence results are unchanged. This small corpus establishes
regression equivalence, not a model accuracy benchmark or general species recall.
No image/model download or source-media modification occurred in this stage.

## G. Performance and memory — observations

Same CPU harness/timing boundaries as prior stages. Median/P95 timings below
are milliseconds; RSS is median/maximum per-process peak KiB. Timing display is
rounded only for readability; stored timing samples and confidence comparisons
are not rounded. P95 uses nearest rank. Each row has 675 measured samples.

| Pair / environment | Invocation median/P95 | Preprocessing median/P95 | Postprocessing median/P95 | End-to-end median/P95 | Peak RSS KiB median/max |
|---|---:|---:|---:|---:|---:|
| b-b1 / candidate-b | 3.465634 / 3.576649 | 2.044289 / 25.588823 | 0.192684 / 0.229683 | 5.708486 / 29.289642 | 71072 / 82124 |
| b-b1 / candidate-b1 | 3.468574 / 3.601152 | 2.035502 / 26.333414 | 0.194180 / 0.231534 | 5.672039 / 30.101931 | 71052 / 85124 |
| b1-c / candidate-b1 | 3.469194 / 3.597253 | 2.028431 / 26.269311 | 0.192744 / 0.230578 | 5.696458 / 30.038888 | 71064 / 85120 |
| b1-c / candidate-c | 3.506507 / 3.630466 | 2.047162 / 24.957573 | 0.201007 / 0.235463 | 5.757506 / 28.724652 | 71336 / 85224 |

- B/B1 changes are small and overlap normal run variation; no PyYAML-related CPU
  performance effect is established (the classifier does not parse YAML).
- In this sample, C invocation median is about **1.08% higher** and end-to-end
  median about **1.07% higher** than its paired B1 control. C invocation per-run
  medians are 3.499790, 3.498418 and 3.521322 ms; paired B1 medians are
  3.472709, 3.470274 and 3.463111 ms. This is a small observed environment
  difference, insufficient to claim a meaningful application regression.
- Paired median peak RSS C minus B1 is **272 KiB**; maximum differs by 104 KiB.
  These small process-memory observations are not a production memory guarantee.
- Both standalone builds use Clang 23.1.3 but differ in CPython version/build
  date and native wheel artifacts. Performance is not isolated to language changes.
- Host: Intel(R) Core(TM) i5-8500 CPU @ 3.00GHz,
  6 affinity CPUs, kernel
  `6.8.0-155-generic`. b-b1: one-minute load 0.740–1.340, CPU busy 23.21–24.17%; b1-c: one-minute load 1.214–1.805, CPU busy 22.91–24.32%.
  The server was not quiesced; services were preserved. Fixture preprocessing
  workload differs substantially by full-frame/cropped image, contributing to P95.
- Original baseline and prior A/B results remain unchanged for cumulative reference;
  historical, noncontemporaneous timings should not be attributed to this change.

Interpreter startup plus trivial JSON output and normal shutdown, measured by the
bounded subprocess wrapper (seven samples, P95 is the largest of seven):

| Environment | Median ms | P95 ms |
|---|---:|---:|
| b | 67.908 | 68.557 |
| b1 | 67.818 | 81.260 |
| c | 75.820 | 91.276 |

These include process/stdlib startup and scheduling, with limited sample size.
YAML parsing/serialisation performance was not separately benchmarked.

## H. Python 3.14 multiprocessing — verified synthetic observations

B and B1 actually default to **fork**; C actually defaults to **forkserver**.
All expose fork, forkserver and spawn. The probes query the default before
requesting explicit contexts and verify it remains unchanged. There is no global
`set_start_method` call or application policy selection.

Each environment completed two independent isolated controllers per explicit
method: **18 context runs total**, with a manager proxy, three successive normal
workers, handled SIGUSR1 and SIGTERM, unexpected SIGKILL, and a further working
replacement after SIGKILL. Proxy counter values progress 12 → 17 → 22 → 27.
Managers shut down with exit 0; normal/handled workers exit 0; SIGKILL workers
exit -9 and are reaped. Reports retain controller, manager, worker, OS-parent
and logical multiprocessing-parent PIDs.

| Synthetic observation | fork | forkserver | spawn |
|---|---|---|---|
| Worker OS parent is controller | Yes | **No: forkserver helper** | Yes |
| `multiprocessing.parent_process().pid` is controller | Yes | Yes | Yes |
| Direct-parent predicate with explicitly supplied controller PID | True | **False** | True |
| Parent-mutated module state inherited | Yes | No: import-time state | No: import-time state |
| Non-inheritable raw parent descriptor inherited by integer only | Yes | No | No |
| Parent's custom SIGUSR1 handler inherited | Yes | No | No |

The predicate is the exact AST of `native_restart_available` from
`app/process_control.py`, evaluated with an explicitly supplied owner PID; only
that predicate is executed. This is a synthetic direct-parent test, not WAMF's
restart workflow. Actual spawn/import-based globals also require initialization:
the explicit-owner predicate result does not imply inherited supervisor state.
Read-only source inspection also found OS-parent checks in standalone validation,
backup, MQTT/Frigate probe and model-install workers; their full workflows were
not executed or certified.

The synthetic file descriptor is non-inheritable across exec but copied by fork;
three fork workers read successive `a`, `b`, `c`, advancing the parent's shared
open-file offset to 3. Forkserver/spawn receive no matching inherited descriptor
and the parent offset stays 0. Explicitly passed Pipe and manager proxies work
under all methods. Import-time PID observations likewise differ from the owner
under forkserver/spawn. These demonstrate ownership/state differences, not a fix.

The resource tracker and forkserver can remain alive after manager shutdown until
the short-lived controller exits. All **18 owned process groups were empty** after
controller shutdown, including helpers. Each environment also passed the bounded
0.3-second ready-child timeout test: group SIGKILL, direct-child reap and empty
owned group. No probe signalled production PIDs or unrelated processes.

These findings support a later explicit architecture decision. They do not prove
safe fork after native threads, WAMF signal/re-exec semantics, live MQTT/database
ownership, full startup/shutdown or production worker recovery. No permanent
multiprocessing policy was selected and no lifecycle implementation was changed.

## I. Dependency security — verified audit coverage, limited scope

Separate existing tool: `/home/ian/tools/security-audit-venv/bin/pip-audit`,
verified version **2.10.1**. Nothing was installed into application environments.
Both complete inventories were audited through the PyPI advisory service with
`--no-deps --disable-pip --strict`; exact package/version coverage was checked.

| Inventory | Covered | Skipped | Reported advisories | Tool exit |
|---|---:|---:|---:|---:|
| B1 | 39/39 | 0 | 0 | 0 |
| C | 39/39 | 0 | 0 | 0 |

Audit JSON and UTC timestamps are retained. The tool's generic no-deps warning
is preserved privately; the inventories are fully pinned and exact installed
coverage was independently checked. Known Python-package advisories only: no
interpreter/OS/native SBOM audit and no assurance against unknown vulnerabilities.

## J. Differences, risks and unresolved questions

- No new tested YAML, CPU inference, numerical or native import regression.
- **Verified default-context change** to forkserver and demonstrated OS-parent,
  global state, signal and descriptor differences remain application concerns.
- Q1 requires explicit, version-independent quantisation-validation semantics and
  application regression coverage before production adoption.
- Synthetic YAML AST tests and runtime tests do not replace complete WAMF tests.
- Only this x86-64 host/build/model/corpus is verified; ARM64, Docker, CI deployment,
  additional models, long-duration operation and accelerators remain untested.
- CPU timing differences are small and build/wheel/system-load confounded.
- No dependency alternatives were needed: exact requested pins resolved and ran.

## K. Files created or modified

New reviewable sources:

- `runtime-lab/stage3b_prepare.py`, `yaml_regressions.py`, `compare_yaml.py`,
  `runtime_stage3b.py`, `audit_stage3b.py`, `summarize_stage3b.py`.
- `inference-lab/compare_stage3b.py`, `compare_numerical_stage3b.py`.
- `runtime-lab/manifests/candidate-b1-py313-numpy2.txt`, B1/C platform-specific
  hash locks and installed-inventory manifests.
- B1/C wheel, inventory, dependency-diff and audit JSON; stage YAML B/B1/C records
  and gate; runtime, security and validation reports; narrow harness patch;
  this report.
- `inference-lab/results/s3d2a3b-*` paired comparisons and first-run corpus results;
  `numerical-candidate-b1.json`, `numerical-candidate-c.json` and
  `s3d2a3b-numerical-comparison.json`.

Modified only: both lab READMEs (appended documentation), and one CLI-choice line
in `inference-lab/cpu_baseline.py` adding 3.14.11. The preserved earlier source
and `s3d2a3b-harness.patch` prove no classifier/preprocessing/validation/timing
semantics changed. Existing numerical regression source is unchanged.

New disposable/private artifacts are confined to ignored `.runtime-lab/`:
B1/C environments and wheels, per-release metadata, installation/resolver logs,
paired benchmark/private stderr records, integrity/service snapshots and runtime
logs. No generated images were needed; the frozen corpus was reused.

Exact reproduction commands are appended to both component READMEs. Completed
environments/results/snapshots refuse overwrite; independent repeats need new
stage-scoped paths. The summary validation command is:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/summarize_stage3b.py
```

It validates evidence without rerunning native experiments and refuses to replace
its completed summary output. Ruff 0.17.3 F checks passed for all stage sources;
the two existing controller unit checks passed. Final whitespace/scope checks
exclude local binaries and evidence from Git discovery.

## L. Protected integrity — verified

Before/after protected snapshots match exactly:

- **299** tracked DEV source files and **5629** regular DEV `.venv312` files.
- **20** MediaMTX component files.
- All **23708** earlier local files/symlinks and **53** earlier reviewable
  evidence/manifest files.
- All **five** source videos.

File membership also matches for baseline, A, B and both pre-provisioned interpreter
trees: no new cache/package files were introduced there. DEV HEAD/status and its
pre-existing `AGENTS.md` change are unchanged. The original NumPy numerical evidence
and Q1 document remain unchanged. Local environments/downloads/evidence are ignored
by Git, and reviewable new files remain confined to the two lab components.

WAMF remains active with **PID 878**, original start time
**2026-12-10 17:26:22 GMT**. The systemd MediaMTX unit remains inactive; API states
for **birdtest** and **birdtest2** remain stopped. No services/containers were
restarted or altered, and no playback or source-media modification occurred.
No system Python change, live candidate WAMF execution, LiteRT/Paho upgrade,
quantisation fix, WAMF process change, Coral/CUDA/OpenVINO experiment, commit or push.

## M. Recommendation

**Accept Python 3.14.11 and PyYAML 6.0.4 for continued experimental CPU migration
testing.** PyYAML isolation passed before C provisioning; C's tested classifier
contract is exactly equivalent to B1/B/original baseline. Installation and native
extension compatibility were exercised, not merely inferred from metadata.

This is experimental acceptance, with production still conditional on Q1,
application regressions and the multiprocessing decision. Python 3.14 remains the
preferred migration target on the evidence gathered; no permanent fork/forkserver
policy or deployment change is approved by this CPU experiment.

## N. Proposed S3D.2a.4 — LiteRT 2.4.1

After approval, create a new isolated Python 3.14.11 environment from candidate C,
changing **only LiteRT 2.3.0 → 2.4.1**. First verify exact release provenance,
wheel availability and dependency metadata/closure. If additional package changes
are required, report them before altering further pins.

Use C as the primary control and the original baseline as a cumulative reference.
Repeat the frozen exact 15-image comparisons, complete numerical suite, native
imports, paired timings/RSS/startup, inventory audit and protected integrity checks.
Record delegate selection, tensor metadata, raw outputs, unrounded scores, ranking,
thresholds, determinism and relevant interpreter API changes. Preserve C unchanged.
Keep Coral/CUDA/OpenVINO, Q1 implementation and application process policy outside
that stage unless separately approved. Python 3.15 stays deferred.

**Stopped after this report; awaiting approval for further work.**
