# Python runtime experiments

This component owns interpreter provisioning and dependency compatibility work.
It is independent of `mediamtx-test-feed/` and does not start WAMF or services.

S3D.2a.1 installed only the unchanged production baseline in a new Python 3.12
environment. Python 3.13.18 and 3.14.11 were provisioned without application
packages. Candidate manifests are proposals and must not be installed until the
next approved stage. Python 3.15 and OpenVINO were not installed.

## Layout

- `manifests/`: captured baseline, complete proposals, optional development
  closures, and the platform-specific hash lock.
- `scripts/bootstrap-pip.sh`, `constraints-tooling.txt`: byte-for-byte snapshots
  of Kingfisher's constrained bootstrap and tooling constraints.
- `reports/`: sanitized inventories, package identities/hashes and provenance.
- `../.runtime-lab/`: ignored local interpreters, baseline venv, archives, wheels,
  generated fixtures, model copy, caches, temporary files and private logs.
- `../inference-lab/`: independently usable CPU harness and synthetic results.

All generated local paths are beneath WAMF-QA. `.runtime-lab/` is created with
mode 0700. No PPA, system installation, shell startup change, service action,
default-interpreter replacement or application import is involved.

## Provenance and provisioning

uv was absent from PATH. The selected version is **0.13.14**, downloaded from
the official `astral-sh/uv` GitHub release. Its SHA-256 matches both the release
asset digest and the publisher's checksum file. This is publisher/checksum
verification, not independent Sigstore attestation verification.

CPython archives come from official `astral-sh/python-build-standalone`
releases. Exact versions, build dates, URLs and SHA-256 values are in
`reports/provisioning.json`. The uv release catalogue contains 3.13.18 but not
3.14.11. The latter was selected from the official PBS release metadata, with
its published digest. Both archives were verified before execution. uv used
its documented custom catalogue option to install the verified local archives,
with `--no-bin`, `--no-config` and QA-owned install/cache locations.

The provisioning scripts use standard-library Python. To reproduce in a fresh
QA checkout, first establish the ignore rules, then run from the repository root:

```sh
/usr/bin/python3.12 -B runtime-lab/prepare.py before
/usr/bin/python3.12 -B runtime-lab/prepare.py metadata
/usr/bin/python3.12 -B runtime-lab/install.py interpreters
/usr/bin/python3.12 -B runtime-lab/install.py baseline
/usr/bin/python3.12 -B runtime-lab/make_manifests.py
```

The initial `before` snapshot must not be overwritten during an active stage.
For an exact reprovision, retain the recorded ignored `selection.json` and
release metadata, rather than select a new upstream `latest` release.

The baseline installer bootstraps pip **26.2.2** using the captured approved
script, requires binary wheels, verifies wheel digests against PyPI, generates
the hash lock, installs offline with `--require-hashes`, and runs `pip check`.
The 38 runtime versions must remain exact; installation must fail instead of
silently relaxing a pin. No test or lint packages are installed in this venv.

To inspect this baseline without importing WAMF:

```sh
.runtime-lab/venvs/baseline-py312/bin/python -B runtime-lab/inventory.py
```

The original `WAMF-DEV/.venv312` is never a package installation target. Integrity
snapshots hash all tracked DEV files, regular DEV environment files and the
existing MediaMTX component. `prepare.py after` asserts these snapshots match.

## Deferred research

Python 3.14 is the migration target; 3.13 is an intermediate control. Python
3.15 is deferred until suitable supported LiteRT distributions exist. OpenVINO
is a potential future WAMF-QA/Raven model-only research candidate; no integration
or detector abstraction is authorized or introduced here.

## S3D.2a.2 — candidate A

Candidate A alone is now installed at `.runtime-lab/venvs/candidate-a-py312`.
The original proposal manifests are preserved, including their historical
comments. The installed inventory and dependency diff, rather than those old
comments, record this stage's status. B and C remain uninstalled.

From the repository root, the environment preparation commands were:

```sh
/usr/bin/python3.12 -B runtime-lab/stage2_prepare.py before
/usr/bin/python3.12 -B runtime-lab/stage2_prepare.py install
```

Do not overwrite the existing `before` snapshot. The installer is restricted to
candidate A. It reuses 37 previously verified artifacts, checks their hashes,
downloads/verifies only NumPy 2.5.5, records an offline resolver dry run, writes
`manifests/candidate-a-linux-x86_64-cp312.lock.txt`, installs offline with hashes,
runs `pip check` and the bounded native inventory, and asserts the sole version
difference from baseline is NumPy. No audit/test tools are added to the venv.

Audit tooling was verified at `/home/ian/tools/security-audit-venv/bin/pip-audit`,
version 2.10.1. The complete installed inventory (including pip) was audited:

```sh
PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/.runtime-lab/tmp" \
  /home/ian/tools/security-audit-venv/bin/pip-audit \
  -r runtime-lab/manifests/candidate-a-installed-inventory.txt \
  --no-deps --disable-pip --strict -s pypi --progress-spinner off --timeout 10 \
  --cache-dir .runtime-lab/cache/audit-s3d2a2 \
  -f json -o runtime-lab/reports/candidate-a-audit.json
```

`--no-deps` is intentional: the audit input enumerates all 39 installed
distributions. This avoids a second resolver/application installation. pip-audit
emits a generic suggestion about hashing audit inputs; the actual package
installation already used the verified hash lock. The audit found no known
advisories or skipped packages. It is not a scan of OS libraries or a guarantee
against unknown vulnerabilities.

`stage2_prepare.py after` checks DEV, its environment, the complete MediaMTX
component, all five source videos, the preserved QA baseline environment, and
existing baseline evidence/manifests against the starting hashes. No live WAMF
application execution or full application regression suite is part of this stage.

## S3D.2a.3a — Python 3.13 candidate B

Current experimental status: candidate B is installed separately at
`.runtime-lab/venvs/candidate-b-py313`; candidate A and the original baseline
remain unchanged. Earlier stage notes above describe their historical state.
Candidate C remains uninstalled. The deferred validation item is recorded in
`deferred/S3D.2a-Q1.md`; this stage makes no quantisation validation changes.

Reproduction in a fresh approved stage scope, from the repository root:

```sh
/usr/bin/python3.12 -B runtime-lab/stage3a_prepare.py before
/usr/bin/python3.12 -B runtime-lab/stage3a_prepare.py install
/usr/bin/python3.12 -B runtime-lab/runtime_probes.py
```

The before snapshot must not be overwritten. The installer uses only the already
provisioned ordinary GIL-enabled CPython 3.13.18 (Astral build 20261201, Clang
23.1.3), the existing candidate B manifest and pip 26.2.2. All 38 production wheel
identities and hashes are verified against exact PyPI release metadata, then
resolved and installed offline from the platform-specific hash lock. All 39
installed versions, including pip, must match candidate A exactly. Pip package
files are also checked against the previously verified bootstrap wheel.

Runtime probes use isolated synthetic manager/worker state only. They check five
normal interpreter start/exit cycles, native loading, a bounded timeout/reap test,
and two manager/worker runs for each explicit fork/spawn/forkserver context in
each environment. They observe the default without calling set_start_method.
Every owned process group must disappear after completion. The sandbox initially
denied manager socket creation; the approved unrestricted rerun succeeded.
Initial denial logs are retained separately under the stage's private evidence.
These observations do not establish WAMF lifecycle, signal, restart/re-exec or
multithreaded native-fork compatibility.

The verified separate pip-audit tool remains version 2.10.1. The audit command was:

```sh
PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/.runtime-lab/tmp" \
  /home/ian/tools/security-audit-venv/bin/pip-audit \
  -r runtime-lab/manifests/candidate-b-installed-inventory.txt \
  --no-deps --disable-pip --strict -s pypi --progress-spinner off --timeout 10 \
  --cache-dir .runtime-lab/cache/audit-s3d2a3a \
  -f json -o runtime-lab/reports/candidate-b-audit.json
```

The complete inventory is supplied explicitly; no tools are installed in the
candidate. This is a known Python-package advisory audit, excluding interpreter,
OS and separately bundled native-library security coverage.

After measurements, `stage3a_prepare.py after` verifies all captured earlier local
files/symlinks and reviewable evidence, DEV/component files and source videos.
Snapshots and completed result paths refuse overwrite. Use a new stage/run scope
for actual repetition rather than overwrite old measurements.

## S3D.2a.3b — independent PyYAML and Python 3.14 checks

B1 uses the pre-provisioned GIL-enabled Python 3.13.18 with only PyYAML changed
from 6.0.2 to 6.0.4. C uses the pre-provisioned Python 3.14.11 with B1's package
versions. The existing C proposal is preserved; installed inventories and reports
record validation status. No WAMF application modules are imported.

Run from the repository root, in this order, for a **fresh stage**. Completed
snapshots, environments and results refuse overwrite; preserve them and choose
new stage-scoped paths for a separately approved repeat. Network access is needed
for PyPI downloads/metadata and auditing. Runtime probes need local IPC access.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage3b_prepare.py before
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage3b_prepare.py b1
PYTHONDONTWRITEBYTECODE=1 .runtime-lab/venvs/candidate-b-py313/bin/python -B runtime-lab/yaml_regressions.py --output runtime-lab/reports/s3d2a3b-yaml-b.json
PYTHONDONTWRITEBYTECODE=1 .runtime-lab/venvs/candidate-b1-py313/bin/python -B runtime-lab/yaml_regressions.py --output runtime-lab/reports/s3d2a3b-yaml-b1.json
python3 -B runtime-lab/compare_yaml.py
# C provisioning asserts that the preceding B/B1 YAML gate passed.
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage3b_prepare.py c
PYTHONDONTWRITEBYTECODE=1 .runtime-lab/venvs/candidate-c-py314/bin/python -B runtime-lab/yaml_regressions.py --output runtime-lab/reports/s3d2a3b-yaml-c.json
# Run inference commands in inference-lab/README.md before runtime probes.
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/runtime_stage3b.py
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/audit_stage3b.py
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage3b_prepare.py after
```

Provisioning reuses the SHA-verified pip 26.2.2 wheel offline, verifies all 38
application wheels against exact PyPI release metadata, writes a platform-specific
hash lock, checks the offline resolver, installs offline with required hashes,
and checks the 39-distribution inventory and 16 native imports. No pin may drift.

The YAML harness executes selected source ASTs for the custom catalogue loader,
configuration loading and secrets parsing/validation, with synthetic fixtures.
It tests YAML behaviour, not full catalogue-schema or application integration.
The process harness records the actual default context before requesting explicit
contexts; it does not change the global policy. It exercises three worker
replacements, manager proxies, synthetic descriptors/import state, the actual
read-only direct-parent predicate AST, controlled signals, unexpected SIGKILL,
a replacement after SIGKILL, timeout cleanup and helper processes. It never runs
Kingfisher's lifecycle. Q1 remains open and unchanged.

## S3D.2a.4 — LiteRT 2.4.1 CPU validation

Candidate D reuses the verified GIL-enabled Python 3.14.11 interpreter, changing
only LiteRT from candidate C's 2.3.0 to 2.4.1. No extras are enabled. Preflight
reads the exact wheel METADATA and evaluates every Requires-Dist marker against
C's installed inventory before D exists; missing Requires-Python is recorded as
unspecified, not treated as proof of compatibility. Installation verifies all
binary wheels against exact PyPI release SHA-256 values, writes a CPython 3.14
Linux x86-64 hash lock, runs the offline resolver, then installs offline with hashes.
The existing verified pip 26.2.2 wheel is reused offline.

From the repository root, in a fresh approved stage scope:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage4_prepare.py before
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage4_prepare.py preflight
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage4_prepare.py install
# Run the inference-lab stage-4 commands serially as documented there.
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/footprint_stage4.py
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/audit_stage4.py
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/stage4_prepare.py after
```

Completed environments, locks, snapshots and results are preserved: these commands
are intentionally not overwrite/reinstall commands for completed evidence.
The checked-in D manifest supplies the complete unchanged C closure except LiteRT.
Network access is needed for preflight/download metadata and the separate audit.
Static footprint inspection uses existing `readelf`; it does not execute or load
accelerator libraries. Logical installed bytes differ from disk allocation and
Docker-layer/image size. Advisory coverage excludes interpreter/OS/native SBOMs.
All binaries, generated identity/invalid models and private logs remain ignored.

After the final protected snapshot, validate the collected stage evidence without
rerunning native code (completed summary output refuses overwrite):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B runtime-lab/summarize_stage4.py
```
