# S3D.2b.4 — CUDA proof-of-concept preflight

13 December 2026. **Stopped before implementation: a new isolated GPU dependency
stack is required.** This follows the user's explicit condition: “If a significant
runtime compatibility problem requires a new dependency stack, driver change or
substantial architectural change, stop and report the findings before proceeding.”

This finding does not mean the P2000 cannot perform inference. It means there is
no existing CUDA inference implementation/environment here to switch on safely.
No dependency installation, driver change, container start or CUDA inference was
performed. The manually accepted Coral implementation remains unchanged.

## Verified local findings

Evidence: `.runtime-lab/raven-cuda-preflight-2apr1g1o/` (`inventory.json`,
`nvidia-smi.csv`, `driver-api.json`).

| Item | Observed |
|---|---|
| GPU | NVIDIA Quadro P2000, 5120 MiB, compute capability **6.1** |
| Driver | **580.196.07**, driver API version **13000** |
| Availability | `nvidia-smi` works; CUDA driver `cuInit`, device enumeration and compute-capability queries all returned success |
| Idle snapshot | 3 MiB GPU memory, 0% GPU utilisation; these are **not inference measurements** |
| QA environments | Seven existing environments; LiteRT 2.3.0 or 2.4.1; no installed PyTorch, torchvision, ONNX Runtime, TensorRT or NVIDIA CUDA wheel stack found in their package metadata |
| Native toolkit/libraries | No `nvcc` found on PATH; linker inventory contains NVIDIA driver libraries, but no cuDNN, TensorRT or CUDA runtime library entries |
| Available verified detectors | `cpu_model.tflite`, `edgetpu_model.tflite`, label map; no ONNX/TensorRT/PyTorch detector artifact found in the searched QA model locations |
| Cleanup state | Coral device ownership zero; temporary 11984/11985/18554 listeners absent at inspection |

The system Python also has no torch, torchvision, onnxruntime, tensorrt or cv2
module. No matching GPU wheels were found in the searched QA wheel/download
caches. This is an inventory of the stated QA/system locations, not a claim that
no GPU-related software exists anywhere on disk or inside any container image.

There is **no CUDA backend in the existing inference-lab implementation**:

- `worker.py:15` permits only `cpu` and `coral`.
- `lab/controller.py:32` rejects other worker backends.
- `lab/engine.py:167` rejects other detector backends.
- `lab/live.py:58` validates CPU/Coral and the existing MobileDet model.
- `lab/config.py` identifies the verified CPU/Edge TPU models and LiteRT/Coral
  environments. The live path's tensor preparation is specific to that model.

Earlier [S3D.2b.3, section P](S3D.2b.3.md) explicitly states that no CUDA stack
was installed, and [S3D.2b.4, section O](S3D.2b.4.md) defers CUDA research. Their
recommendations do not establish an implemented CUDA detector.

The archived Frigate TensorRT adapter under
`.runtime-lab/evidence/s3d2b4/frigate-reference/` imports Frigate detector APIs,
TensorRT and cuda-python and attempts to load a YOLO plugin. It is historical
reference material, not the active native QA implementation. Cached Frigate
0.17.2/0.18.3/0.18.4 TensorRT images exist, but were not started or altered; their
CUDA runtime/model suitability was not established. They do not justify claiming
that the current Raven POC already has a compatible Frigate-independent backend.

## Compatibility findings

The `CUDA Version: 13.0` banner in `nvidia-smi` describes driver capability; it
does not establish an installed CUDA 13 toolkit or suitable Pascal inference
libraries. NVIDIA states that CUDA 13 removed offline compilation support below
compute capability 7.5, and that applications targeting those older GPUs need
CUDA 12.9 or earlier and the R580 driver branch. The installed R580 driver is
therefore not, by itself, a reason to change drivers.
[NVIDIA CUDA 13 architecture guidance](https://developer.nvidia.com/blog/whats-new-and-important-in-cuda-toolkit-13-0/).

TensorRT also needs an explicit legacy-version choice: NVIDIA documents Pascal
deprecation in TensorRT 8.6, while current TensorRT requires newer hardware.
Installing the latest TensorRT is not a valid Pascal compatibility plan.
[NVIDIA TensorRT hardware support policy](https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/support-policies.html).

PyTorch compatibility depends on the **specific wheel and CUDA library build**,
not just the package name or driver banner. No PyTorch binary has been loaded or
tested on this machine during this investigation; no model GPU execution has
been demonstrated. The compiled Edge TPU model cannot simply be selected as a
CUDA model; a compatible artifact and preprocessing/postprocessing are needed.

## Proposed smallest next step, requiring approval

Create one new QA-only Python 3.12 environment, leaving all seven existing
environments untouched. A concrete candidate is **PyTorch 2.7.1 + torchvision
0.22.1 from the CUDA 11.8 wheel channel**, with its pinned runtime dependencies.
That combination is published upstream, including Python 3.12 Linux wheels.
[Official version pairing](https://pytorch.org/get-started/previous-versions/),
[official wheel index](https://download.pytorch.org/whl/torch/).

Use torchvision's **SSDLite320 MobileNetV3 Large COCO_V1** weights as a small
bird-capable candidate, avoiding an exporter, Ultralytics dependency or separate
model conversion stack. Its documented input size is 320×320 and it provides
COCO pretrained weights.
[Torchvision model documentation](https://docs.pytorch.org/vision/0.22/models/generated/torchvision.models.detection.ssdlite320_mobilenet_v3_large.html).

This is a **proposed candidate, not hardware-verified compatibility or accuracy**.
First check the installed wheel's GPU architecture coverage and run CUDA tensor,
convolution and detection/NMS checks on the P2000. Abort on unsupported kernels;
do not permit CPU inference fallback. Record artifact hashes, actual CUDA/cuDNN
versions and GPU tensor/model device placement. No system CUDA toolkit or driver
change is proposed. Package/download size and inherited security maintenance of
an older pinned stack are tradeoffs to review before installation.

If those small checks pass, add a CUDA worker/launcher using the existing
go2rtc/RTSP decoder, latest-frame scheduling and bird-card result format. Use
the new model's own RGB float preprocessing, map its boxes back to the original
snapshot dimensions, and retain the initial 5 FPS target. Do not feed the
MobileDet quantised tensor to the new detector. Preserve the Coral path and all
existing model/threshold settings; identify the actual CUDA backend in the page.

A subsequent short smoke would establish P2000 process ownership, sampled GPU
utilisation/VRAM, synchronised inference timings and actual FPS; produce genuine
bird cards; validate box mapping and progress with no browser; and verify worker,
CUDA context, go2rtc, decoder and listener cleanup. None of those inference
measurements is available yet. A successful CUDA startup command/browser test
cannot honestly be supplied before this implementation and validation.

## Result and preserved state

Only this new report and the new private inventory evidence directory were
created. No inference/streaming implementation, model, publisher, existing
environment, driver, production repository or historical evidence was changed.
No hardware smoke or regression suite was run because no implementation change
was made. Driver discovery created no context or inference allocation; its
inspection process exited. There are no test-owned services to leave running.

The working Coral launcher and URL remain unchanged:

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/raven-coral.sh
```

`http://192.168.1.98:11985/` remains the **Coral** page when that launcher is run;
it is not a completed CUDA demonstration. The user's manual Coral pass is accepted,
and Coral was not restarted here. No commits or pushes were made.
