# S3D.2b.1 — Original PCIe Coral Edge TPU feasibility

## Decision and evidence labels

**A proportionate native-delegate experiment is feasible to prepare, but a
supported Python 3.14/LiteRT 2.4.1 hardware route is not yet established.**
Use the existing Interpreter API and a pinned community libedgetpu binary,
without PyCoral, in independent QA environments. Test compatibility rather than
assuming it from Frigate or the shared `libedgetpu.so.1` name. Keep candidate D
as the preferred CPU control. No Kingfisher detector implementation is proposed.

Evidence labels in this report:

- **Local verified:** read-only host/container metadata, hashes and static model parsing.
- **Upstream:** publisher release/source/package metadata; claims are not local tests.
- **Community:** reports from another project/platform; diagnostic context only.
- **Untested:** delegate creation, hardware execution and standalone detection.

Date: 2026-12-11. All new documentation is in `inference-lab`; private observations
are in ignored `.runtime-lab/evidence/s3d2b1/`. No accelerator node was opened by
QA, no Interpreter was constructed, and no model inference occurred. Frigate's
existing detector continued running/holding its device. The user's later allowance
to stop Frigate temporarily was recorded; a stop was unnecessary and not performed.

## A. Hardware and driver inventory — local verified

| Item | Finding |
|---|---|
| PCIe device | `0000:03:00.0`, Global Unichip/Coral Edge TPU |
| Vendor/device and subsystem | `1ac1:089a`, subsystem `1ac1:089a` |
| Driver | apex; dependency gasket |
| Kernel | Ubuntu `6.8.0-155-generic`, x86-64 |
| IOMMU group | 11 |
| Node | `/dev/apex_0`, character device `120:0` |
| Permissions | `0660 root:root`; no additional ACL entries |
| Observed status | `ALIVE`, `is_device_owned=1`, temperature reading 36300, approximately 36.3°C |
| Physical form factor | Exact M.2/mini-PCIe product/SKU not established from PCI enumeration alone |

Loaded module versions and source IDs match the on-disk modules:

- apex **1.2**, `BCFB09A9C4DC598D3A05A9C`.
- gasket **1.1.4**, `584E4F871D5CD164F02B2D2`.
- Files: `/lib/modules/6.8.0-155-generic/updates/dkms/{apex,gasket}.ko.zst`.
- Installed source package **gasket-dkms 1.0-18**, registered as **gasket/1.0**
  in DKMS for kernels 6.8.0-151 and 6.8.0-155. Package, DKMS and module version
  numbers describe different layers and must not be conflated.
- DKMS `AUTOINSTALL=YES`; package installation recorded 2026-08-30. Installed
  source is `/usr/src/gasket-1.0`; it is not a Git checkout. Package metadata credits
  Coral/Google. `dpkg --verify` reports no package-file mismatches.
- There is no enabled Coral apt source in current policy; a disabled source file
  remains. Original downloaded DEB identity and exact patch/build provenance are
  not recovered. Matching package checksums are not independent publisher authentication.

Modules carry an on-disk local machine signature, but loaded taint flags are
`OE`. Boot diagnostics record out-of-tree/untrusted-signature taint; Secure Boot
is **disabled**. This is existing state, not an experiment failure. The boot log
shows device enablement and a temperature/non-throttling message, with no relevant
fault in the filtered current-boot entries. No exhaustive historical hardware
reliability claim follows from that filter.

The packaged udev rule requests group `apex`; `/etc/group` has no apex entry and
the actual node remains root-owned. The operator is not root and has no matching
node ACL/group. Membership in `plugdev` addresses the USB rule, not this PCIe node.
**Unprivileged standalone host access is currently blocked.** No permissions changed.

Kernel upgrades are a maintenance boundary for this out-of-tree DKMS driver.
The archived [Google driver](https://github.com/google/gasket-driver) and
[community 1.0-18.4 release](https://github.com/feranick/gasket-driver/releases/tag/1.0-18.4)
provide context for newer kernel API changes. The latter documents updates for
6.13+ and tests on newer kernels; that is upstream evidence only. No driver update
is needed for this investigation and none is proposed as a prerequisite on this
currently operating kernel. Enabling Secure Boot or changing kernels needs its
own driver/signing validation.

Initial sandbox observations hid `/dev/apex_0` and Docker access. Read-only host
inspection outside the sandbox established the real node and container state;
the sandbox's missing node was not treated as missing hardware.

## B. Existing ownership, Frigate and runtime availability

### Containers and ownership — local verified

| Container | Image/runtime version | State | Restart policy | Coral access |
|---|---|---|---|---|
| `frigate-018` | `0.18.4-tensorrt`; API `0.18.4-e078001` | Running, healthy | `no` | Privileged; explicit `/dev/apex_0:rwm` |
| `frigate-017` | `0.17.2-tensorrt` | Stopped, exit 143 | `unless-stopped` | Privileged; same device mapping |

Both use the same physical accelerator and must remain mutually exclusive.
A cached **0.18.3-tensorrt** image is also installed, without a running container
for that version. Eleven existing container identities/states were recorded.
The two Frigate containers were the observed privileged/directly mapped Coral
consumers; Docker control itself is broader administrative access, not a narrow
accelerator permission grant.

Active 0.18 image digest:
`sha256:dde27a9ade0b31466e1b9f35b6f41af5b46dde9dd5f36e3fedf87c9a10965974`.
Container ID begins `684d38eb5e77`; init host PID **828726**, start
`2026-12-11T19:18:25.589445921Z`. The 0.17 image digest begins `8a364092b035`;
its stopped container ID begins `b72b31178882`.

The live detector is `coral`, type **edgetpu**, device **pci**, model
`/edgetpu_model.tflite`, RGB/NHWC SSD 320×320. Its container PID **721** holds
five descriptors to `/dev/apex_0` and maps libedgetpu. Docker's host process list
shows the corresponding detector at PID **829591**. Sysfs reports owned/alive.
This demonstrates current device ownership. The reported inference-speed value
10.0 is an existing Frigate statistic, not a newly measured benchmark or proof
of recent QA inference; cameras/streams were not activated for verification.

A host-wide privileged `fuser` scan was unavailable (`sudo -n` needs a password).
Direct descriptor evidence inside Frigate establishes this owner; it does not
claim an exhaustive privileged host process inventory. Sysfs ownership is readable
without opening the node and is useful for the future handover.

### Host native runtime — local verified

**libedgetpu is installed on the host, not only in Frigate.**

- Package **libedgetpu1-std 16.0, amd64**, installed 2026-08-30.
- Resolved library `/usr/lib/x86_64-linux-gnu/libedgetpu.so.1.0`, reachable through
  `/lib/x86_64-linux-gnu/libedgetpu.so.1` and the loader cache.
- **1,185,264 bytes**, SHA-256
  `686c861ec1601a1dcb81bba698ec919f1ebe07720c189baf26a8f952aa261ced`.
- Package metadata names Google/Coral and the original repository. Current apt
  policy sees only the installed status entry; no enabled update source was found.
- ELF SONAME `libedgetpu.so.1`; exports both external delegate create/destroy
  entry points and `edgetpu_version`. Symbols were read statically, not called.
- DT_NEEDED: libusb-1.0, libstdc++, libm, libgcc_s, libpthread, libc and ELF loader.
  Required symbol versions reach **GLIBC_2.17**, **GLIBCXX_3.4.22**, **CXXABI_1.3.9**.
  No Python shared-library dependency appears. OS ABI resolution is distinct from
  delegate/TfLiteDelegate compatibility, which remains untested.
- No host maximum-frequency package was found.

### Active container native runtime — local verified, inspected in place

Frigate uses **libedgetpu1-max 16.0tf2.17.1-1.bookworm**, **tflite-runtime 2.17.1**,
Python **3.11**, NumPy **1.26.4**; no ai-edge-litert or PyCoral distribution was
found. Its library is **1,185,136 bytes**, SHA-256
`f5f9db070207e26b5829d5987693589febb4878f9b5587fb26ecd0de324416cc`.
Required symbol versions reach GLIBC_2.34/GLIBCXX_3.4.30. It is a different binary
from the host's original 16.0 library.

The version-pinned [Frigate dependency script](https://github.com/blakeblackshear/frigate/blob/v0.18.4/docker/main/install_deps.sh)
references feranick's **16.0TF2.17.1-1** bookworm max package, corroborating provenance.
No container library was extracted for reuse or loaded by QA. The stopped 0.17
container's package internals were not inspected by starting it.

[Coral's software documentation](https://coral.ai/software/) explains that std/max
frequency differences apply to USB accelerators; PCIe uses driver temperature-based
frequency control and the variants behave the same in that respect. There is no
reason to install a max variant merely because Frigate's image contains one.

## C. Native runtime alternatives and maintainability

| Route | Exact release/status | Binaries/architectures | Dependencies, licence and assessment |
|---|---|---|---|
| Original Google libedgetpu | Runtime **16.0** / `release-grouper`, 2021-07-26; repository archived 2025-10-14 | Historical Linux x86-64/ARM packages and legacy platform bundles | Native C/C++/libusb, Apache-2.0; host copy available as diagnostic control, not preferred long-term maintenance route |
| feranick libedgetpu | Latest non-prerelease **16.0TF2.19.1-1**, 2025-09-17; repository not archived, last push same date at inspection | Ubuntu 22.04/24.04 and Debian packages; amd64, arm64, armhf; macOS Intel/Silicon bundles | Native library, no Python extension required; Apache-2.0. Best published community candidate found, but no recent release or support SLA should be inferred |
| Frigate's pinned community build | **16.0TF2.17.1-1.bookworm** plus TFLite Runtime **2.17.1**, locally operating | Existing amd64 container | Useful working reference; do not transplant its library into host QA or equate its runtime pair with modern LiteRT |
| Direct LiteRT external loading | Installed LiteRT **2.3.0** and **2.4.1** expose the existing Interpreter delegate API | Existing CPython 3.14/x86-64 wheels; native delegate separate | No PyCoral/new Python dependency; preferred integration mechanism, not a libedgetpu distribution or compatibility guarantee |
| PyCoral historical diagnostic | Google **2.0.0**, 2021-07-26; repository archived 2025-07-03 | Legacy Python/architecture-specific builds | Apache-2.0; native bindings tie Python/NumPy/TFLite builds together. No suitable original CPython 3.14 distribution established; unnecessary for the first experiment |

Sources: [original runtime/archive](https://github.com/google-coral/libedgetpu),
[original release](https://github.com/google-coral/libedgetpu/releases/tag/release-grouper),
[community release](https://github.com/feranick/libedgetpu/releases/tag/16.0TF2.19.1-1),
[PyCoral archive](https://github.com/google-coral/pycoral).

The community release was built against TensorFlow **2.19.1** and recommends
**ai-edge-litert 2.0.2**. Its release text also states training-version/Keras bounds.
These are publisher claims, not certification for LiteRT 2.3.0/2.4.1 or this legacy
TF1 MobileDet artifact. Frigate demonstrates an older matched pair, not that newer
release. These separate version lines cannot be compared numerically as if LiteRT
2.4.1 were older TensorFlow 2.4.1.

Candidate binary for a later approved experiment:

`libedgetpu1-std_16.0tf2.19.1-1.ubuntu24.04_amd64.deb`, **389,316 bytes**;
publisher SHA-256
`5010e68411e22cafb135950c7322c769d4041fa5c2d2c11eaf638500fde3f357`.
ARM64 equivalent is published with SHA-256
`308479366bd0c1b78b732a8eb5e60dc329c618917a0b4c8f0b19b1a50e9ca5c8`.
Release metadata was inspected; **neither package was downloaded**. Before future
use, verify the downloaded artifact, package control, actual ELF dependencies and
licences. The source control file lists libc6/libgcc1/libstdc++6/libusb; exact binary
symbol floors were not established without obtaining the binary.

A simple later approach is to unpack the verified DEB into an ignored QA native
library directory, execute no maintainer scripts, and load its absolute library
path. This avoids replacing the host or Frigate runtime. It is a proposed use of
a publisher-provided distro binary; Ubuntu ABI and delegate behaviour still need
validation. No source build is justified merely to force a passing result.

No other maintained Python/native binary route with demonstrated 2.3.0/2.4.1
compatibility was qualified. Erlang/BEAM tooling is not a proportionate Python
runtime replacement. Avoid adding an inference framework to solve this native
library boundary.

## D. LiteRT compatibility evidence and limits

**Local static evidence:** C and D retain the same `load_delegate` wrapper and
`experimental_delegates` Interpreter parameter; the installed host library exposes
matching plugin entry-point names. These observations establish API availability,
not struct/C++ ABI, custom-op registration or hardware compatibility. No delegate
was created in this stage. Candidate D's accepted CPU classification evidence is
unaffected but provides no accelerator proof.

**Upstream:** the community release names LiteRT 2.0.2, not 2.3.0/2.4.1. Current
[Frigate detector source](https://github.com/blakeblackshear/frigate/blob/dev/frigate/detectors/plugins/edgetpu_tfl.py)
allows a LiteRT import fallback, while this actual container uses TFLite Runtime.
The source fallback does not specify a successful modern-version matrix.

**Community reports:** a [Frigate discussion](https://github.com/blakeblackshear/frigate/issues/10056)
reports LiteRT working without a sufficiently precise version/platform matrix.
[tflite_beam](https://github.com/cocoa-xu/tflite_beam) reports USB Coral tests on
macOS ARM64 and discusses LiteRT 2.3.0; this is another language, ABI build and
platform. Neither establishes Bird-Lab PCIe/CPython 3.14 compatibility.

| Native runtime | LiteRT 2.3.0 / Python 3.14 | LiteRT 2.4.1 / Python 3.14 |
|---|---|---|
| Host original 16.0 | Untested | Untested |
| Community 16.0TF2.19.1-1 | Untested; recommendation covers 2.0.2 | Untested; no specific upstream success found |
| Frigate 16.0TF2.17.1 + TFLite 2.17.1 | Different locally observed stack | Different locally observed stack |

A native delegate has no CPython wheel ABI of its own, so modern Python is not
inherently blocked by PyCoral's old wheels. The TfLite delegate/custom-op ABI and
runtime pairing are the material uncertainty. Do not treat identical symbol names
or successful shared-library dependency resolution as proof. No permanent runtime
choice beyond a controlled experiment is supported yet.

The [new Coral NPU](https://github.com/google-coral/coralnpu) is a separate RISC-V
accelerator-IP ecosystem. LiteRT vendor-NPU interfaces and Tensor SDK documentation
are not evidence for this original PCIe Edge TPU.

## E. Detection model candidates and local availability

### First choice: existing SSDLite MobileDet COCO pair

**Local verified, inside the existing Frigate image:**

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `/edgetpu_model.tflite` | 5,371,304 | `4a2be2bbb614e576d56dcb914fa52752bf0f13411512710d355d97faa1b35641` |
| `/cpu_model.tflite` | 4,281,768 | `90bb33a634e041914cc1819aa5df99818e6c396c4d2db952c0fd7a9cffc4724f` |
| `/labelmap.txt` | 1,054 | `6884be1f4f35344c499f944a1c168a34d837f7f7578f203fba95b3ede42fac09` |

The [Frigate v0.18.4 build](https://github.com/blakeblackshear/frigate/blob/v0.18.4/docker/main/Dockerfile)
selects Google's `ssdlite_mobiledet_coco_qat_postprocess[_edgetpu].tflite` from
`google-coral/test_data` tag `release-frogfish`, resolving to commit
**c21de4450f88a20ac5968628d375787745932a5a**.
The locally computed Git blob identities **match Google's tree exactly**:
TPU `30f3596246495ab0fa40877a38ac15f6730adaa6`;
CPU `66f6f3a5422fa1d5bb3eb23d3170016617e02d86`.
The labelmap also matches the version-pinned Frigate source's SHA-256. These are
verifiable source identities plus locally computed SHA-256 pins, not a separately
published Google SHA-256 manifest or binary signature.

No files were extracted, copied or downloaded for this check. A small read-only
struct parser inspected existing FlatBuffers in place; no Interpreter or device
was initialized. The paired model metadata is:

- Input: **uint8 `[1,320,320,3]`**, RGB/NHWC; scalar scale **0.0078125**, zero **128**.
- Compiled model input index 7; CPU input index 328. Discover indices from metadata.
- Compiled outputs: float32 boxes **`[1,10,4]`**, classes **`[1,10]`**, scores
  **`[1,10]`**, count **`[1]`**, identified by Detection_PostProcess output names.
- CPU output declarations have empty shape vectors in the serialized graph.
  Their post-allocation dimensions remain unverified; do not hard-code them from
  this static parse. The corresponding postprocessing operator/output names exist.
- Compiled graph has two custom operators: **edgetpu-custom-op** and
  **TFLite_Detection_PostProcess**. The former establishes compiled status; the
  latter permits expected CPU-side postprocessing without implying CPU backbone fallback.
- Label **15 = bird** in this map, corresponding to COCO category ID 16. This is
  not YOLO's compact 80-class index 14 and not WAMF's 965-species map.
- Boxes use the SSD normalized ymin/xmin/ymax/xmax contract documented by the
  [reference detection adapter](https://github.com/google-coral/pycoral/blob/master/pycoral/adapters/detect.py).
  That semantic interpretation still requires actual-output validation in S3D.2b.2.

This is a broad **object detector**, not AIY Birds/species classification. It
supports a bird class, not species identification. The existing PCIe Edge TPU is
an appropriate hardware class for its single compiled segment; actual allocation
under modern LiteRT remains untested.

### Alternatives — upstream candidates, not locally validated binaries

| Model | Compiled/CPU source identity at the same official commit | Input / expected output | Assessment |
|---|---|---|---|
| SSD MobileNet V2 COCO, TF1 postprocess | TPU blob `e45e5c7e2b0de011b923483af0fc507c177b0c28` (6,946,352 B); CPU `a825bcdef58b2d01b4cd3326285e4442bbdae464` (6,226,008 B) | 300×300×3; expected uint8/four SSD postprocess outputs; exact types/shapes to inspect | Reasonable second model if MobileDet has a compatibility issue; not downloaded/local |
| SSD MobileNet V1 COCO postprocess | TPU `c0a3f9a802cad8f18e33944d12ca2406b79d3917` (7,416,696 B); CPU `709e65460b0fbab242134224706b9b567e387fa5` (6,935,560 B) | 300×300×3; same expected SSD family contract, unverified binary details | Older, simple diagnostic alternative; not first choice |
| EfficientDet-Lite0 | Official compiled/CPU links exist; no local artifact/hash pinned here | 320×320, COCO; exact output contract unverified | More complex/slower published reference; defer initial experiment |

[Coral's model table](https://coral.ai/models/object-detection/) provides these
families, CPU equivalents and COCO labels, and labels them demonstration models.
Its measurements are not Bird-Lab forecasts. SSD V1/V2 and MobileDet need no new
model conversion or compiler for the existing precompiled variants. EfficientDet
and newer YOLO export paths add contract/export/licence questions; no verified
precompiled modern YOLO artifact was established, so no exporter/framework is
recommended for the first experiment.

**Licensing:** the [archived model repository's licence](https://github.com/google-coral/test_data/blob/master/LICENSE)
is Apache-2.0; COPYRIGHT lists exceptions for test images, with no selected-model
exception found. This is repository-level licensing evidence, not a model-specific
licence embedded in these older artifacts. The selected historical tag lacks its
own LICENSE file, so retain current publisher licence/attribution and record that
provenance distinction before external redistribution. Do not infer model rights
from Frigate's software licence or redistribute unrelated training/test images.
[Apache section 4](https://www.apache.org/licenses/LICENSE-2.0) governs attribution,
licence copies and supplied NOTICE handling. Keep model binaries and private QA
images outside Git. No redistribution occurs in this investigation.

No suitable detection model was found in the host QA/DEV model directories: the
host copies encountered are species classifiers or prior synthetic invalid models.
**A verified detection pair is already local inside Frigate**, so a later approved
experiment can obtain a private immutable copy from that image instead of downloading
models. The prohibition on extracting container libraries for reuse remains intact.

## F. Minimal proposed environments — not created

| Priority | Independent QA environment | Native delegate | Purpose |
|---|---|---|---|
| 1 | CPython 3.14.11, LiteRT 2.4.1, NumPy 2.5.5, PyYAML 6.0.4; D's other pins unchanged | Pinned community Ubuntu 24.04 std build, unpacked privately | Preferred modern detection feasibility candidate |
| 2 | Same Python/dependencies, LiteRT 2.3.0; C's pins unchanged | **Same exact native library** | Isolate LiteRT changes if candidate 1 fails or differs |
| Conditional | Earlier modern Python only after a concrete compatibility failure | A publisher-documented pairing | Separate Python-extension/runtime issues; not a default third environment |

Preserve C/D unchanged, with fresh venvs and platform hash locks in the existing
ignored lab structure. No new directory/venv was scaffolded during this investigation.
The host original 16.0 library can be a conditional **native-library** diagnostic
in the same isolated workers; it need not create another Python environment or
become a long-term recommendation. Separate native version tests by absolute path.

Additional Python dependencies: **none proposed**. NumPy/Pillow already cover
input construction and output interpretation; stdlib covers process bounds,
timing, hashing and evidence. No PyCoral, TensorFlow, OpenCV or detector abstraction
is necessary. Additional native artifact: the verified publisher libedgetpu binary;
existing system libusb/libstdc++/glibc dependencies must be checked before use.
Installing dev headers, a compiler or global apt packages is unnecessary for
external delegate loading. If no published binary works with the modern pair,
report the limitation instead of building unsupported forks or downgrading to an
obsolete interpreter merely to force a result.

## G. Temporary ownership procedure — proposal only

The user has authorised a temporary Frigate stop if useful. It was not needed
here. The later hardware test must stop the owning detector; concurrent versions
sharing this Coral remain prohibited. The permission change/access mechanism is
separate from that stop authorisation and remains unresolved.

1. Re-capture then-current container IDs, image digests, policies, start/running
   state, detector/API health, configuration hashes and kernel-log cursor. Do not
   assume today's IDs/state remain current. Prepare the complete QA harness and
   verified artifacts before the outage.
2. Resolve node access explicitly before inference. A least-privilege temporary
   ACL on only this node, with the original ACL saved/restored, is a possible
   later separately authorised change; it is not authorised or applied by this
   investigation. A deliberately approved privileged single worker is another
   access choice. Do not run the live application as root as a workaround.
3. At today's state, stop **only existing frigate-018** gracefully, with a bounded
   stop timeout. Keep frigate-017 stopped and policies/config unchanged. Use the
   existing container, not `compose up`, image recreation or a version switch.
4. Verify frigate-018 stopped, its detector exited and sysfs ownership became 0.
   Where privileged descriptor inspection is available, confirm no remaining
   holder; permission-denied output must not be interpreted as an unused device.
   Abort if ownership does not clear. Do not reset/reload the driver to force it.
5. Run one bounded QA worker at a time against the single explicitly selected
   PCIe device. No Frigate container may start while QA owns it. Keep teardown
   and restoration under a parent/controller finalization path and an independent
   recovery instruction in case the controller itself is interrupted.
6. Destroy Interpreter before delegate, release tensors/references, stop/reap all
   QA children, verify no owned process remains and sysfs ownership returns to 0.
   Restore any separately authorised temporary permission state before handback.
7. Start **the same previously running container ID**, preserving image, mounts,
   configuration and restart policy; leave previously stopped versions stopped.
   This restores operational state, not the old PID/start timestamp. If QA failed,
   restoration still takes priority after confirmed release.
8. Confirm health, expected Frigate version/image and a new live Coral detector;
   check startup logs for TPU initialization, owned sysfs state, matching detector
   descriptors, API detector status and new kernel errors since the saved cursor.
   To certify actual detection recovery, observe a known normally enabled camera's
   advancing detection activity/event or use an explicitly approved image test;
   a static 10.0 statistic or health flag alone is insufficient. Do not start the
   stopped MediaMTX test feeds for restoration checks.

Indicative future lifecycle commands are `docker stop --timeout 30 <captured-ID>`
and `docker start <same-captured-ID>`; **neither was executed**. Do not restore
both Frigate versions. No new restart policy or automatic ownership framework is
needed for the first experiment.

## H. Proposed S3D.2b.2 static-image harness — not implemented

A single small CLI in inference-lab should use the existing Interpreter interface:

1. Verify interpreter/package inventory, explicit native-library path/hash,
   paired model/label hashes, selected device and frozen image hashes. Record the
   distinction between the CPU and Edge-TPU-compiled graphs.
2. In a bounded subprocess, load the delegate with an explicit PCIe device option,
   construct Interpreter with `experimental_delegates`, allocate, and record all
   tensor details. Map the requested device to the inventoried physical endpoint;
   do not assume index ordering without checking the single-device mapping.
3. Establish real TPU execution using combined evidence: the compiled custom op,
   successful invoke, QA's own device descriptors/sysfs ownership and expected
   delegation/partition diagnostics. A no-delegate attempt on the compiled graph
   should fail on the TPU custom op, rather than silently substitute the CPU model.
   Normal CPU Detection_PostProcess is allowed and separately identified.
4. Reuse existing local bird full-frame/crop images plus backgrounds. Use documented
   RGB uint8 320×320 input construction, preserve the resize mapping, and avoid
   applying the species classifier's confidence arithmetic or labels. Begin with
   one fixed direct-resize policy; any later letterboxing is a separate variable.
5. Resolve outputs by metadata/name, not fixed tensor positions. Validate count,
   float32 finite scores/classes/boxes, integer class IDs and output bounds. Preserve
   complete raw tensors; map label 15 to bird. Interpret ymin/xmin/ymax/xmax,
   transform coordinates back to original dimensions and retain unclipped raw
   boxes alongside any clipped drawing coordinates. Verify representative boxes
   visually without claiming a labelled accuracy benchmark.
6. Record all detections and a declared detector threshold (for example 0.5),
   independent of Kingfisher's species threshold. A missing detection on a tiny
   full-frame bird is not automatically a native runtime failure. No confidence
   rounding should obscure comparisons.
7. Repeat the same images/invocations in independent workers under 2.4.1 and
   diagnostic 2.3.0. Require/quantify determinism, raw deltas, class/score/box and
   threshold changes rather than silently adding numerical tolerances.
8. Compare the equivalent **uncompiled CPU model** with the same preprocessing and
   labels, first under the same modern runtime. Record allocation-established CPU
   output shapes. Match detections by class/geometry and report score/IoU/acceptance
   differences and unmatched boxes; do not require cross-hardware exact equality
   or use species-classifier confidence vectors as the CPU baseline.
9. Measure initialization/allocation, warm-up, median/P95 invoke and end-to-end
   latency, preprocessing/postprocessing, CPU time/utilization, RSS, load and
   repeated teardown. Keep execution counts/time bounded and record child status.
10. Exercise missing delegate, invalid device selection, compiled model without
    delegate and an unavailable/permission-denied accelerator in controlled
    conditions. Report distinct causes; fail closed without automatic CPU-model
    substitution. Never compete with running Frigate merely to manufacture failure.

No RTSP loop, tracking, Raven backend framework, model conversion or Kingfisher
implementation is needed to answer feasibility. Longer endurance/accuracy work
follows only after native compatibility and ownership restoration succeed.

## I. Security, provenance and licensing considerations

The installed Google packages and archived repositories are legacy maintenance
risks; the community publisher offers a practical binary candidate without a
vendor support commitment. Release SHA-256 values authenticate against publisher
metadata, not independent reproducible-build verification. Preserve source/tag,
asset digest, package control and native file hashes. Unpack into QA and execute
no system package scripts for the proposed initial comparison.

Native ELF ABI requirements are not pip dependency metadata, and pip-audit's
previous CPU result does not audit libedgetpu, kernel drivers, bundled TensorFlow
code or model parsers. No full native vulnerability audit or absence-of-advisories
claim is made. Bounded isolated native execution, core-dump control and faithful
failure evidence belong in implementation, not changes to production policy.

Runtime licences: original/community libedgetpu Apache-2.0; gasket GPL-2 family;
PyCoral Apache-2.0. Retain relevant licence/attribution files. The selected models'
repository-level licence evidence and historical-tag limitation are in section E.
Existing QA media remains private. No live camera URLs, credentials or full Frigate
configuration were copied into reviewable results; only selected detector fields
were retained. Raw local observations stay ignored.

## J. Blockers, uncertainties and alternatives

- **Untested delegate ABI:** no exact publisher-supported success matrix for
  2.3.0/2.4.1 on this PCIe hardware. The modern route is a test candidate, not a
  supported deployment conclusion.
- **Access:** root-owned mode 0660 prevents ordinary host QA access; temporary
  stop authorisation alone does not resolve it. No permission changes occurred.
- **Ownership:** Frigate holds the device. Its temporary stop/restoration is needed
  for real QA hardware use; preserve the mutual-exclusion rule.
- **Maintenance:** Google runtime/driver/model repositories are archived, and the
  latest community runtime release is from September 2025. No long-term SLA or
  future kernel compatibility is established.
- **Provenance:** host package origin is corroborated by metadata/history, not a
  recovered publisher-signed original archive. Keep the operating drivers intact.
- **Model contracts:** CPU MobileDet output shapes need allocation-time inspection;
  alternative model binaries were not downloaded/parsed. Model-specific licensing
  evidence at the old tag is less explicit than current repository licensing.
- **Recovery verification:** current healthy/owned Frigate observations do not
  certify future inference recovery; plan an observable post-handover check.

If the preferred binary fails, first use the same binary with the 2.3.0 diagnostic
control, then an explicit native-library diagnostic only if useful. Earlier modern
Python/publisher-documented combinations need a concrete question and separate
matrix approval. If no proportionate maintained pair succeeds, defer this hardware
route and retain the accepted CPU research environment; do not force obsolete
Python, PyCoral, custom source builds or a detector framework into Kingfisher.
OpenVINO remains a separately deferred QA/Raven research option, not installed or
integrated here. New Coral NPU is not a replacement driver for the original TPU.

## K. Files and protected-state verification

Created reviewable files only:

- `inference-lab/reports/S3D.2b.1.md` — this report.
- `inference-lab/reports/s3d2b1-findings.json` — sanitized observations/identities.

Created ignored private evidence under `.runtime-lab/evidence/s3d2b1/`: integrity
snapshots, selected Docker/service/API observations, native/package/driver metadata,
static local model contracts and publisher text/JSON. No scripts, harnesses,
venvs, interpreters, packages or model binaries were created/downloaded. The initial
container inspection found no readelf tool; a read-only struct parser completed
ELF inspection in place, without installing binutils or extracting libraries.

Before/after hashes match: **299 DEV tracked files**, **5629 DEV environment files**,
**20 MediaMTX component files**, **38,627 earlier local files/symlinks**, **111 prior
reviewable evidence/manifests**, and all **five source videos**. File membership
also matches baseline/A/B/B1/C/D and both provisioned interpreter trees. Existing
bundled/AIY model hashes remain unchanged. DEV HEAD/status, including pre-existing
AGENTS.md changes, are preserved. No prior lab source or documentation was edited.

All **11 existing container IDs, running state, init PID/start time, image,
restart counts/policies and device mappings** match initial observations. WAMF
remains active PID 878 with original start time; MediaMTX systemd unit remains
inactive and both test-feed API states remain stopped. Frigate 0.18 remains
running/healthy, detector PID 721 unchanged; 0.17 remains stopped. Runtime data,
health timings and temperature may naturally advance; no runtime data freeze is
claimed. No restart, permission/driver change, inference, commit or push occurred.

Representative read-only reproduction checks (host access may require leaving the
sandbox; commands neither open the accelerator for inference nor control services):

```sh
lspci -s 03:00.0 -nnk
uname -r
modinfo apex
modinfo gasket
dkms status
stat -c '%n %a %U:%G %t:%T' /dev/apex_0
getfacl -p /dev/apex_0
cat /sys/class/apex/apex_0/is_device_owned
cat /sys/class/apex/apex_0/status
apt-cache policy gasket-dkms libedgetpu1-std
readelf -d /usr/lib/x86_64-linux-gnu/libedgetpu.so.1.0
readelf --version-info /usr/lib/x86_64-linux-gnu/libedgetpu.so.1.0
docker ps -a --format '{{.ID}} {{.Names}} {{.Image}} {{.Status}}'
docker top frigate-018 -eo pid,ppid,comm
```

Use filtered Docker inspection; do not dump environment variables or live config
into public evidence. In-container metadata reads used bytecode-disabled Python
and did not import Frigate's application or initialize an inference runtime.

## L. Recommended S3D.2b.2 sequence

1. Review/approve the native candidate, access mechanism and the documented
   hardware handover/restoration plan. The temporary Frigate stop itself already
   has user authorisation; no repeat confirmation is needed solely for that action.
2. Prepare the tiny static-image harness and independent modern QA environments
   before any outage; verify/hash the published Ubuntu 24.04 native package and
   local immutable model pair. Keep C/D and production artifacts unchanged.
3. Perform CPU contract/output-shape checks first. Then release Frigate ownership,
   verify access and test bounded native delegate creation/allocation/inference.
4. Compare the two LiteRT versions, exact repeated behaviour and paired CPU model,
   collect performance/failure evidence, and restore only the original owner.
5. Deliver measured feasibility, remaining maintenance limitations and verified
   restoration before considering any RTSP/Raven implementation.

**Stop here and await approval. No S3D.2b.2 harness or environment was implemented.**
