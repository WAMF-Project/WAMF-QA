# S3D.2b.4 — Python 3.14 CUDA bird-detection proof of concept

Implemented and hardware validated on Bird-Lab, 13 December 2026. Ready for a
short manual inspection. No manual 600-second run was started.

## Compatibility and provenance

The separate `.runtime-lab/venvs/cuda-py314` uses **Python 3.14.11, standard GIL**
(`Py_GIL_DISABLED=0`), with official mutually compatible wheels:

| Component | Verified installed version |
|---|---|
| PyTorch | `2.10.0+cu126` |
| torchvision | `0.25.0+cu126` |
| NVIDIA CUDA runtime wheel | `12.6.77` (PyTorch reports CUDA `12.6`) |
| cuDNN wheel | `9.10.2.21` (runtime reports `91002`) |
| cuda-bindings | `12.9.4`; a binding package version, not a different installed toolkit |
| GPU / driver | Quadro P2000, 5120 MiB, capability 6.1 / `580.196.07` |

The official CPython `cp314-cp314` Linux AMD64 torch and torchvision wheels were
downloaded using explicit URLs and published SHA-256 fragments. Full resolved
versions and wheel hashes are preserved in `cuda-requirements.txt` and the setup
`install-report.json`; `pip check` passed. Package installation was confined to
the new QA environment. No NVIDIA driver or system-wide CUDA toolkit was changed.
[Official PyTorch version pairings](https://pytorch.org/get-started/previous-versions/).

The model is **SSDLite320 MobileNetV3 Large, COCO_V1**, from
[the official model artifact](https://download.pytorch.org/models/ssdlite320_mobilenet_v3_large_coco-a79551df.pth).
Its SHA-256 is
`a79551df90c79834bcd3bb3845ef9d966b5449a3a9b2833ae8404778ca5d65d2`.
The initial download checked the upstream filename hash prefix, then recorded
the complete digest; each worker startup verifies that full digest. Runtime
startup does not download models or change packages.

Before integration, the bounded compatibility probe established:

- Compiled architectures `sm_50`, **`sm_60`**, `sm_70`, `sm_75`, `sm_80`, `sm_86`,
  `sm_90`; capability 6.1 was queried on the actual P2000.
- Successful CUDA tensor operations and convolution; profiling recorded
  **`aten::cudnn_convolution`**, with CUDA input/output tensors.
- Successful torchvision NMS on CUDA tensors, returning the expected CUDA result.
- Full SSDLite forward passes with every parameter on CUDA, backbone inputs on
  `cuda:0`, and boxes/scores/labels returned on CUDA. No CPU inference fallback.
- Model forward times: first pass **210.0 ms**, then **43.1 and 42.8 ms**.
  That probe sampled 17% GPU utilisation and 160 MiB for its GPU process.

The earlier Python 3.12 setup was completed before the Python constraint changed;
the subsequent Python 3.13 download was explicitly interrupted. Both task-created
environments were removed, retaining their logs and inventories. Neither ran
hardware inference. No changes were made to the Coral environment or Kingfisher.
Python 3.14 is the implemented and validated CUDA path.

## Implementation and files

```text
existing simulated camera rtsp://bird-lab:8555/birdtest
  -> pinned go2rtc v1.10.0, one preloaded upstream video connection
      -> loopback RTSP :18554/qa_preview
          -> existing FFmpeg RGB decoder / latest-frame scheduling
              -> owned Python 3.14 CUDA SSDLite worker, target 5 FPS
                  -> existing bounded bird-only snapshot cards
      -> optional unchanged upstream native MSE live view
```

Added:

- `inference-lab/raven-cuda.sh`, `raven_cuda.py`: simple foreground launcher.
- `inference-lab/lab/cuda.py`: owned-worker adapter, pinned model/runtime guards,
  CUDA inference and native-coordinate result formatting.
- `inference-lab/cuda_worker.py`: existing bounded worker protocol/parent-death
  ownership, separate process so exit releases the CUDA context.
- `inference-lab/go2rtc_eval/cuda_poc.py`: reuse the Coral experiment supervisor,
  decoder, bird-card page, resource supervision and cleanup; sample NVIDIA GPU
  utilisation, VRAM and compute-process PID alongside existing server samples.
- `inference-lab/cuda-requirements.txt`, `tests/test_cuda_poc.py`, this report.

Modified:

- `lab/live.py`: optional settings/preparation functions; defaults retain the
  existing Coral/CPU validation and preprocessing. CUDA transfers the complete
  original RGB frame rather than a MobileDet-specific tensor.
- `go2rtc_eval/coral_poc.py`: reuse the same lifecycle/status/card logic through
  backend attributes and small hooks. Coral remains the default. The backend
  placeholder is neutral until the actual status arrives.
- `tests/raven_coral_smoke.cjs`: the same explicitly opted-in functional browser
  smoke can exercise Coral or CUDA, preserving exact snapshot evidence.

SSDLite receives native-resolution RGB converted on CUDA to float `[0,1]`. Its
own transform normalises/resizes to 320×320 and maps predictions back to native
image dimensions. There is no additional box scaling. COCO `bird` is index 16 in
torchvision's category list; Coral's different category numbering is preserved.
The feed filters by the actual `bird` label. Threshold remains **0.5**.

The optional live video has no synchronised overlays. Bird boxes are drawn on
the exact inference snapshots, with the existing completion timestamps, one-card
per-second sampling, 12-card/8-MiB limits and cumulative positive-result count.
Detection starts automatically and never depends on a browser or live-view lease.

## Integrated validation

Successful smoke evidence: `.runtime-lab/go2rtc-v1.10.0-ambrh1tq/`.
Setup, compatibility probe, dependency manifests, regression logs and independent
cleanup: `.runtime-lab/raven-cuda-python314-_gmfs3l3/`.

| Observation | Result |
|---|---|
| Before browser | 8 frames processed; 5 bird-positive results |
| With optional live video | 25 frames processed; 11 bird-positive results |
| After closing video and leaving its page | 35 frames processed; 11 bird-positive results; same worker/decoder |
| Recent inference FPS | 5.08 during viewing; 5.10 after closure, using the existing rolling diagnostic |
| Sampled model invocation latency | 44.6 ms before browser, 95.4 ms during, 34.7 ms after; wall time with CUDA synchronisation |
| Sampled active GPU utilisation | 9% in the active five-second resource sample |
| Sampled active GPU memory | 126 MiB owned by the CUDA worker; 131 MiB GPU-wide |
| Camera sharing | One upstream connection in active samples; no go2rtc encoder subprocess |
| Connection continuity | One decoder connection attempt/generation; unchanged worker and decoder PIDs |
| Optional MSE | Native video played; 63 presentation callbacks observed |

These are short functional observations and sparse samples, not a peak-resource
benchmark or stability claim. Non-hardware regressions overlapped part of the
smoke; no other hardware inference was started.

The browser showed **backend `cuda`** and decoded real bird cards. Saved frame
**66**, invocation **7**, contains a bird result with confidence **0.96264** and
native box `(x=369.16, y=47.89, width=203.12, height=155.16)` at 1280×720.
The card's frame header and JPEG hash matched its result metadata. Visual
inspection of `visual-page.png` confirmed boxes around the pictured birds.
Coordinate tests additionally verify native pixel and normalised output mapping.

The first short integrated attempt produced bench detections but no bird-positive
results within its test window. Its assertion failure and clean shutdown are
preserved at `.runtime-lab/go2rtc-v1.10.0-x5mtaiuq/`. A diagnostic camera image
captured afterwards showed an empty feeder; this does not establish every frame
of that earlier window. The retest allowed a bounded wait for source birds and
passed without changing the publisher, model or threshold. Its maximum lifetime
was 120 seconds, and it stopped early after the assertions passed.

Regression results: **132 Python tests run, 123 passed, nine opt-in hardware/RTSP
tests skipped**; all **four JavaScript test files passed**. The focused CUDA
tests cover backend/default preservation, full-RGB transport, coordinate mapping,
Python 3.14 worker ownership and GPU sampler accounting. Shell/JavaScript syntax
checks and installed dependency consistency passed.

Cleanup passed inside the supervisor and independently on the host: go2rtc PID
1841832, CUDA worker 1841844 and decoder 1841917 absent; temporary ports closed;
no GPU compute processes; VRAM returned to **3 MiB**, utilisation 0%. Coral device
ownership stayed zero. Existing publisher PID 1812934 remained running.

## Manual startup and limitations

On Bird-Lab, with the Coral experiment stopped and temporary ports free:

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/raven-cuda.sh
```

Open **http://192.168.1.98:11985/** on the authorised Windows laptop. The page
identifies `cuda`; bird cards appear when the unchanged source/model produces
bird-positive results. Detection already runs before opening the page. The
optional live-video link remains available. No login, SSH tunnel or manual
detection Start is required. Use foreground **Ctrl+C**, or the default finite
600-second deadline; wait for cleanup verified. A new evidence directory is
printed for every run. `--allowed-client WINDOWS_IPV4` remains available if the
laptop's LAN address changes.

The Coral launcher remains `sh ~/WAMF-QA/WAMF-QA/inference-lab/raven-coral.sh`.
Run one experiment at a time: the same temporary ports are deliberately reused,
and CUDA startup refuses an already occupied GPU. P2000-specific guards are
intentional for this POC. The go2rtc 512-MiB/128-task containment still applies
to go2rtc; the inference worker uses its existing bounded frame transport and
owned shutdown, with measured GPU consumption rather than a separate GPU-memory
quota. Trusted-LAN-only unauthenticated access and previously documented go2rtc
production security concerns remain unchanged.

No accuracy equivalence to Coral, species classification, tracking, CUDA video
decode, production architecture selection, long-term memory stability or endurance
claim is made. No further streaming optimisation, production/Kingfisher changes,
driver changes, commits or pushes occurred. All validation-owned processes are
stopped; the manual CUDA demonstration has not been started.
