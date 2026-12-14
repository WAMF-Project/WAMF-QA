# Raven species classification — ready for manual testing

Implemented and validated on Bird-Lab on 13 December 2026. All changes are in
WAMF-QA. WAMF-DEV was inspected read-only; Kingfisher was untouched. No packages,
drivers, detector environments, publisher settings, commits or pushes changed.

Both launchers now share an asynchronous species event path. The exact completed
inference RGB frame and highest-confidence bird box are handed to a bounded
background queue. Native fractional boxes are enclosed with floor/ceil, clipped
to the frame and rejected if empty. Cropping, preprocessing, classifier IPC and
snapshot JPEG encoding run outside the detection callback. One event is in flight
at a time; a busy classifier cannot build an unbounded frame queue.

Each camera gets a configurable **30-second cooldown**, measured with the monotonic
clock from event admission, independent of species acceptance. Reconnects do not
reset it. Detection retains its **5 FPS target** throughout. This deliberately
simple policy can miss additional arrivals during cooldown. One representative
bird is classified per event, even if the frame contains multiple birds. There
is no tracking, temporal consensus or recording. Cooldown/history reset on restart.

The existing page retains 12 recent event snapshots within its 8-MiB image limit,
including after empty/nonbird results. Each card has the exact inference-frame
bounding box, species label, separate detection/species confidence, inference
completion timestamp and backend. Low-confidence/background outcomes remain
visible as **Unconfirmed**, with the candidate and rejection reason. They do not
become accepted species identifications. Optional go2rtc video remains available.
No browser or video lease is needed for detection or classification.

## Python 3.14 and model compatibility

| Component | Actual version / identity |
|---|---|
| Both detector interpreters and shared classifier | CPython **3.14.11**, standard GIL |
| Shared classifier LiteRT | **ai-edge-litert 2.4.1**, CPU/XNNPACK, four threads |
| Classifier NumPy / Pillow | **2.5.5 / 13.0.0** |
| CUDA detector | **torch 2.10.0+cu126 / torchvision 0.25.0+cu126** |
| CUDA runtime / cuDNN | **12.6 / 91002** |
| Coral native library | Existing isolated **16.0tf2.19.1** library; unchanged |
| Species model SHA-256 | `95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093` |

WAMF-DEV pins LiteRT 2.3.0. This experiment reuses the already validated QA LiteRT
2.4.1 environment; no runtime substitution or Python downgrade was needed.
[PyPI publishes a native CPython 3.14 Linux x86-64 wheel for 2.4.1](https://pypi.org/project/ai-edge-litert/2.4.1/#files).
Both environments pass `pip check`. Full installed dependency inventories are
in `.runtime-lab/evidence/raven-classifier/`.

The existing `.runtime-lab/models/bundled-1.tflite` is byte-identical to
`/home/ian/WAMF-DEV/model.tflite`; startup checks its hash. It supplies both embedded
965-entry label lists, including background index 964. The displayed species
name follows WAMF's embedded display label (for example `Columba palumbus`).

The inspected contracts are WAMF-DEV `app/classifier_model.py`,
`speciesid.py` (`_snapshot_array`, `_classify_locked`), and
`app/terminal_classification.py`. Raven preserves RGB, direct Pillow default
BICUBIC 224×224 resize, contiguous raw uint8 input, batch shape `(1,224,224,3)`,
input quantization `(0.0078125,128)`, output quantization `(0.00390625,0)`, stable
score ordering and up to five results scoring at least 0.05. Acceptance requires
a non-background winner with score **strictly above 0.7** by default. No new model
was trained or introduced. No compatibility blocker was found for this path;
this does not establish whole-application Kingfisher compatibility.

The classifier is an owned persistent subprocess using the existing Coral Python
3.14 environment for **both** detectors. CUDA does not need LiteRT installed in its
environment. Worker deadlines, parent-death ownership and shutdown reuse the
existing bounded worker protocol. Initialization errors stop startup; runtime
classification errors are reported and terminate the finite experiment without
switching runtimes. Crop/tensor hashes accompany each event to verify transport.

## Validation evidence

Preflight ran the actual bundled model **19 times** under Python 3.14.11, with
15 measured invocations after warmup: median **3.55 ms**. A further parity check
executed the actual WAMF-DEV preprocessing/classification functions selected
read-only through AST, avoiding WAMF startup side effects. **All six fixtures**
matched the new input bytes and actual ranked LiteRT results exactly.

Short hardware/browser runs used the unchanged real RTSP test feed and default
30-second cooldown:

| Observation | Coral | CUDA |
|---|---:|---:|
| Frames before browser / after unattended second event | 8 / 151 | 8 / 152 |
| Completed classified events | 2 | 2 |
| Suppressed bird-positive results | 149 | 126 |
| Interval between accepted events | 30.023 s | 30.100 s |
| Recent detection FPS after cooldown | 4.995 | 4.996 |
| First detection confidence | 72.66% | 92.75% |
| First species confidence (`Columba palumbus`) | 96.09% | 82.42% |
| Second species confidence (`Columba palumbus`) | 96.48% | 95.70% |
| Observed classifier execution | 4.34–7.51 ms | 4.21–8.49 ms |
| Failed classification events | 0 | 0 |

Both runs classified a bird before opening the browser, displayed cards
automatically, played optional MSE video, and classified another event after
leaving the page. JPEG hashes/frame headers and transferred crop tensor hashes
matched. Saved browser DOM evidence contains species, both confidence fields,
timestamps and backend; screenshots show boxes on the pictured birds. One camera
connection and stable detector/decoder PIDs were maintained. These are short
functional smoke tests, not accuracy or endurance measurements.

Private raw evidence (ignored, local only):

- Coral: `.runtime-lab/go2rtc-v1.10.0-kxm9gngy/`
- CUDA: `.runtime-lab/go2rtc-v1.10.0-u74r4fiq/`
- Compatibility, WAMF parity, dependencies, regression logs and independent cleanup:
  `.runtime-lab/evidence/raven-classifier/`

Regressions: **136 Python tests run: 127 passed, nine explicit hardware/RTSP
opt-ins skipped**. All **four JavaScript test files passed**. Focused crop,
confidence, asynchronous queue/cooldown, per-camera isolation, retention and
shutdown checks passed, including reruns after the final cleanup refinements.
The initial sandbox-only suite encountered socket permission errors; the full
host-permitted rerun passed. Shell/JavaScript syntax checks passed.

Both smoke supervisors verified clean shutdown. Independent host checks confirmed
all six detector/decoder/classifier PIDs absent, ports 11984/11985/18554 closed,
Coral ownership zero, no GPU compute processes and GPU memory back to 3 MiB.
No manual session is running.

## Manual startup

Run **one backend at a time** from WAMF-QA, with the existing test feed available
and hardware free:

```sh
sh inference-lab/raven-coral.sh --event-cooldown 30
```

```sh
sh inference-lab/raven-cuda.sh --event-cooldown 30
```

Open **http://192.168.1.98:11985/**. Birds trigger cards automatically; follow the
optional live-video link if desired. Use foreground **Ctrl+C** and wait for
`cleanup verified`, or let the default 600-second deadline stop it. Existing
`--seconds` (20–900) and `--allowed-client` options remain available.
`--species-threshold` defaults to 0.7. This remains the existing unauthenticated,
temporary trusted-LAN experiment. Video clip recording is deferred.
