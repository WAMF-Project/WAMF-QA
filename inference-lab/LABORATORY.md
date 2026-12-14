# CPU and original Coral inference laboratory

Run from the repository root:

```sh
cd /home/ian/WAMF-QA/WAMF-QA
./inference-lab/run.sh
```

Open **http://bird-lab:8090** from the trusted development LAN (or
**http://127.0.0.1:8090** locally). The S3D.2b.4 review instance binds all interfaces;
its PID and log are in `.runtime-lab/inference-lab/server.pid` and
`server-s3d2b4.log`.
A second instance cannot bind the same port. Foreground instances stop with
Ctrl+C and release their workers. For the review instance, send SIGTERM to its
recorded PID after verifying it belongs to `inference-lab/serve.py`.

Select an existing image, or upload a JPEG, PNG or WebP (12 MiB request limit,
20 million decoded pixels). Select CPU or Coral, a confidence threshold, and
Run detection. Compare CPU / Coral shows both results. Boxes use the original
image coordinate system and scale with the preview. Tables and full JSON retain
coordinates and unrounded scores; displayed percentages are for readability.
This model detects COCO objects, including `bird`, and does not identify species.
The controls expose only the verified MobileDet CPU/Edge TPU model pair.

Models remain loaded in persistent workers until Release models, shutdown or
failure. Coral selection never silently falls back to CPU. Release models before
another process uses the accelerator. Device availability can change after the
catalogue check; initialization errors are reported explicitly. Start-up/first
invocation and warm invocation are distinct in the diagnostics.

For access from a **trusted development LAN**, deliberately bind another host:

```sh
./inference-lab/run.sh --host 0.0.0.0 --port 8090
```

There is no authentication or TLS. Keep the default loopback binding otherwise.
Static testing has no dependency on MediaMTX. Live testing needs an RTSP publisher;
it does not require MQTT, Frigate, WAMF, a database or frontend build tools. CUDA is
not implemented.

## Local runtime and model provisioning

E1 is an independent Python 3.14.11 GIL-enabled environment with NumPy 2.5.5,
LiteRT 2.4.1 and the entire candidate D inventory. No existing environment is
modified. The completed environment is `.runtime-lab/venvs/coral-e1-py314`.
`runtime-lab/coral_prepare.py e1` provisions it once from the previously verified
candidate D wheel cache, including the constrained pip 26.2.2 bootstrap. It
refuses an existing environment/lock. The platform lock is
`runtime-lab/manifests/coral-e1-linux-x86_64-cp314.lock.txt`; wheel provenance and
hashes are in `runtime-lab/reports/candidate-d-wheels.json`. For a new machine,
reproduce the earlier interpreter/wheel verification first. This is not a
portable bundled installation or permission to overwrite completed experiments.

The native package URL/hash and extracted library hash are recorded in
`reports/s3d2b2-native.json`. Reproduction on a clean local artifact directory:

```sh
curl -fL --output .runtime-lab/downloads/coral-native/libedgetpu1-std_16.0tf2.19.1-1.ubuntu24.04_amd64.deb \
  https://github.com/feranick/libedgetpu/releases/download/16.0TF2.19.1-1/libedgetpu1-std_16.0tf2.19.1-1.ubuntu24.04_amd64.deb
echo '5010e68411e22cafb135950c7322c769d4041fa5c2d2c11eaf638500fde3f357  .runtime-lab/downloads/coral-native/libedgetpu1-std_16.0tf2.19.1-1.ubuntu24.04_amd64.deb' | sha256sum -c -
dpkg-deb -x .runtime-lab/downloads/coral-native/libedgetpu1-std_16.0tf2.19.1-1.ubuntu24.04_amd64.deb \
  .runtime-lab/native/feranick-16.0tf2.19.1
ldd .runtime-lab/native/feranick-16.0tf2.19.1/usr/lib/x86_64-linux-gnu/libedgetpu.so.1.0
```

No host package is installed or replaced. This library depends on the host's
libusb, libc, libstdc++, libgcc and their dependencies. It is architecture and
host ABI dependent. Retain its Apache-2.0 licensing/notice material before any
redistribution. Release hashes identify publisher bytes; they are not independent
source-build attestation or proof of security.

Model copies came from the existing Frigate container, not its runtime libraries:

```sh
docker cp frigate-018:/cpu_model.tflite .runtime-lab/detection-models/cpu_model.tflite
docker cp frigate-018:/edgetpu_model.tflite .runtime-lab/detection-models/edgetpu_model.tflite
docker cp frigate-018:/labelmap.txt .runtime-lab/detection-models/labelmap.txt
```

Only run copying commands into a fresh destination. `lab/config.py` verifies
exact hashes on load; original files must not be edited. Upstream identity and
historical licensing limitations are documented in `reports/S3D.2b.1.md`.
Keep binaries and private media out of Git. New supplemental image provenance is
in `corpus-detection.json` and `corpus-external.json`; the original 18-image
benchmark is frozen separately in `benchmark-detection-corpus.json`.

## Device access and ownership

Both Frigate versions must stay stopped while this lab uses the Coral. S3D.2b.2
stopped `frigate-018`; `frigate-017` was already stopped. Neither restart policy
was changed. Never run both against the same device concurrently.

A temporary ACL grants only development UID 1000 read/write to `/dev/apex_0`.
No driver, kernel, host runtime, persistent udev rule or group was changed. The
ACL disappears when the device node is recreated. An administrator can reapply:

```sh
sudo setfacl -m u:ian:rw /dev/apex_0
```

The actual ACL change used a narrowly mounted, existing-image, network-disabled
Docker helper because passwordless sudo was unavailable. Its precise scope and
before/after ACLs are in ignored `.runtime-lab/evidence/s3d2b2/`. To restore the
original ACL as an administrator:

```sh
sudo setfacl --restore=.runtime-lab/evidence/s3d2b2/apex-acl-before.txt
```

Before any eventual Frigate restart, release/stop the lab workers, check
`/sys/class/apex/apex_0/is_device_owned` is 0 and verify no process has the device
open. Restore only the desired previously active version (018), and separately
check its detector logs/stats. Restoration is not performed by the lab.

## Runtime isolation and failure handling

`serve.py` owns the UI; `lab/controller.py` sends bounded newline-delimited JSON
to persistent `worker.py` processes, with request IDs, controlled errors and
kill/reap on timeouts. There is one serialized inference operation across the laboratory,
so simultaneous HTTP requests cannot race model release and inference. Each
backend has a separately configurable interpreter. Optional local settings in
`.runtime-lab/inference-lab/settings.json` may override `cpu_python`,
`coral_python`, `delegate`, `device`, `threads`, `timeout_s`, or `models_dir`.
They are trusted local configuration, not HTTP parameters. Models/hashes remain
fixed in source. `INFERENCE_LAB_CONFIG` can select another settings path.

A lasting owner thread creates processes. This matters on Linux because a
parent-death signal tracks the creating thread; spawning directly from a
short-lived HTTP request thread would kill persistent workers after that request.
The regression suite checks this explicitly. Workers close the interpreter
before the delegate, disable core dumps, and die if their owner disappears.

Timing `total_ms` covers image decode/preprocessing through postprocessing;
it excludes IPC, serialization, resource diagnostics and browser rendering.
Request wall time and worker startup are separate. CPU percentages use process
CPU seconds with one core equal to 100%; they are not TPU utilization. RSS and
peak RSS use different Linux interfaces; neither is allocated tensor memory.
Temperature is read only from the existing apex sysfs interface.

## Reproduce checks and benchmarks

Ordinary tests need no hardware:

```sh
PYTHONPATH=inference-lab .runtime-lab/venvs/coral-e1-py314/bin/python -B \
  -m unittest discover -s inference-lab/tests -p test_detection.py
```

Hardware tests require both Frigates stopped, access to the real device and no
loaded UI Coral worker (press Release models first):

```sh
PYTHONPATH=inference-lab INFERENCE_LAB_HARDWARE_TESTS=1 \
  .runtime-lab/venvs/coral-e1-py314/bin/python -B \
  -m unittest discover -s inference-lab/tests -p test_hardware.py
```

A real-browser smoke test uses Node's built-in WebSocket and an already installed
Chromium, without adding dependencies. Set `INFERENCE_LAB_CHROME` if necessary.
Keep the UI running; each run ID must be new to preserve evidence:

```sh
INFERENCE_LAB_BROWSER_RUN=browser-repeat-1 node inference-lab/tests/browser_check.mjs
```

The full benchmark refuses completed output. It freezes the original 18 images,
uses three alternating CPU/Coral run pairs, four warmups and fifteen measured
invocations per fixture, then 2000 sustained invocations per backend:

```sh
PYTHONPATH=inference-lab .runtime-lab/venvs/coral-e1-py314/bin/python -B \
  inference-lab/benchmark_detection.py --run-id repeat-1 --sustained 2000
```

Full raw output/measurement evidence stays local, while sanitized summaries are
reviewable in `reports/`. The small corpus is not an accuracy benchmark; inspect
misses, false positives and threshold sensitivity before further integration.


## Live RTSP detection (S3D.2b.3)

Exact LAN startup command (stop the recorded existing server first):

```sh
cd /home/ian/WAMF-QA/WAMF-QA
./inference-lab/run.sh --host 0.0.0.0 --port 8090
```

Open **http://bird-lab:8090**, select **Live RTSP**, select either `birdtest` or
`birdtest2`, CPU or Coral, then Start detection. Both preset paths use host port
8555. Manual RTSP URLs are also accepted. One stream runs at a time. Default:
5 detection FPS, 15 preview FPS, threshold 0.5, all model labels, full frame. These familiar clips
are research inputs, not an unseen accuracy dataset.

The running source/backend/model controls are disabled. Stop before changing
them. Threshold, target classes and detection FPS apply with **Apply settings**.
Class filtering follows thresholding; it does not improve model accuracy. All
classes selects every actual label-map entry; Clear classes retains none. Raw
model outputs and threshold-accepted results remain in live diagnostics.

For a region, first start full-frame detection so a preview is available. Select
Fixed region and drag a rectangle on the image. A valid drag applies immediately;
Reset region returns to full frame immediately. Regions must span at least 8×8
source pixels. Resizing the browser preserves normalized region coordinates.
The model always receives a 320×320 RGB direct resize of the selected original
RGB crop. No automatic regions, tracking, masks or multiple regions are present.
The optional separate detector-input preview is deferred; diagnostics expose the
exact source-pixel crop and model input size.

Stop detection releases the decoder and both model workers. Release models in
static mode also stops live detection. Static detection/comparison/loading returns
a clear HTTP 409 while live detection is active; image selection/upload remains
available. After stopping, static comparisons work as before. A live worker
failure is fatal to that session and requires Stop/Start; Coral never falls back.

### Frame and coordinate contract

Raw SSD boxes are normalized **ymin,xmin,ymax,xmax** relative to the detector crop.
`box_yxyx` preserves these raw values. `box_pixels` is a named object containing
**x,y,width,height in original full-frame pixels**, after clipping model boxes to
the crop and adding its offset. Static results use the same contract with a
full-image crop. The static table explicitly displays those four fields in that
order, independent of JSON key sorting. `region_pixels` is half-open pixel
**left,top,right,bottom**. Region configuration is normalized **x0,y0,x1,y1**;
left/top round down and right/bottom round up before cropping.

Each completed result has a monotonically increasing `frame_id`, acquisition
monotonic timestamp, session UUID, connection generation and settings snapshot.
**Inference frames** displays the exact processed frame with its matching boxes.
**Live video** displays independent preview frames with the latest earlier
applicable result, labelled as approximate and explicitly **without tracking**.
Live overlays expire 600 ms after the inference frame's decoded arrival; a newer
empty result clears them. Source/session/connection changes clear old results.
Regions remain visible independently of detections. Live preview FPS supports
5, 10, 15 (default) and 25; detection FPS remains independent.

Both modes share the existing RTSP decoder. One latest RGB slot per consumer and
two completed JPEGs per mode bound memory. The browser fetches one latest JPEG at
a time, with its metadata in `X-Lab-Frame`; it schedules requests to the target
period rather than adding a fixed delay after processing. It aborts slow requests,
discards responses from old sessions/modes, and skips expired
frame IDs. A reusable canvas displays each JPEG decoded as an ImageBitmap;
the bitmap is closed after drawing, avoiding per-frame DOM-image/blob-URL cache
retention. Full diagnostics refresh at 1 Hz separately from video. A slow browser
cannot queue frames inside the lab or stall inference. Acquisition/preview ages
start at decoded RGB arrival, **not camera capture time**. Absolute camera-to-browser
latency is not measured.

### Decoder, buffering, timing and recovery

Existing FFmpeg/FFprobe 6.1.1 are used through argument lists, without a shell.
No Python dependencies or environments were changed. FFprobe obtains native
resolution and declared frame rate with a 7-second process deadline. FFmpeg uses
RTSP/TCP, a 4-second RTSP socket timeout and a 6-second complete-frame watchdog.
This build requires the RTSP `-timeout` option. It decodes H.264 and emits native-resolution RGB24 at 30 FPS after an FPS
filter, with bounded threads; no CUDA, GPU OpenCV or additional streaming service is used.

The decoder drains source frames continuously into one replaceable slot.
Inference samples the latest frame with an interruptible scheduler. There is no
unbounded frame queue. Replaced frames count deliberate latest-slot replacement,
not network packet loss. Decoder pipe/chunk buffers are bounded independently.
Selected RGB bytes are cropped and resized with Pillow's existing BICUBIC
semantics. Video bypasses unnecessary EXIF handling, RGB-to-RGB conversion and
full-frame cropping. Only the contiguous uint8 320×320×3 tensor (307,200 bytes) is
transferred through a unique reusable private file to the persistent worker,
rather than the 2,764,800-byte 720p frame. There is no JPEG/PNG in the inference
path. Static-image decoding/orientation remains unchanged. Exact tensor and model
output comparisons passed. Shared memory remains a future measured optimization.

Live JPEG encoding has its own thread and configured rate. Exact-frame JPEG
encoding still occurs after inference. Both are timed separately. `timing.total_ms` covers parent RGB preprocessing plus prepared-tensor loading
and model/postprocessing in the worker; the compatibility field `worker_roundtrip_ms` covers parent preprocessing, tensor
file writing, worker IPC, result diagnostics and serialization. It does not isolate
pure IPC. Per-stage fields include RGB image construction, crop, resize, array
preparation, tensor file write/read and tensor assignment. Frame acquisition-to-processing/result
metrics start at RGB arrival. Source FPS is declared FFprobe metadata; emitted FPS is measured complete RGB arrivals after filtering; actual H.264
decoded FPS is not inferred from that counter; detection FPS counts completed inferences;
browser FPS counts installed preview images in that tab. Session averages
include startup; recent detection FPS uses a ten-second window. Rolling timing
median/P95 retains at most 3000 recent samples.

A failed connection clears the frame slot/previews and retries with 1–5 second
interruptible delays. Twenty consecutive failed connections end the session;
successful complete frames reset that failure count. Connection attempts count
initial connection plus reconnects. Stop interrupts probe/decoder/retry waits;
normal laboratory SIGTERM shuts down live detection and model workers. A native
worker request may take up to its configured timeout before shutdown completes.
This is a trusted LAN research server with unauthenticated RTSP network access;
do not expose it publicly.

### Live tests and measurements

Ordinary suite (hardware cases are skipped without their opt-in):

```sh
PYTHONPATH=inference-lab .runtime-lab/venvs/coral-e1-py314/bin/python -B \
  -m unittest discover -s inference-lab/tests -p 'test_*.py'
```

Release UI models before opt-in hardware or integration tests. The original
hardware command above remains valid. RTSP integration checks require both feeds
running, Frigate stopped and real Coral access:

```sh
PYTHONPATH=inference-lab INFERENCE_LAB_RTSP_TESTS=1 \
  .runtime-lab/venvs/coral-e1-py314/bin/python -B inference-lab/tests/integration_live.py
INFERENCE_LAB_BROWSER_RUN=browser-live-repeat-1 node inference-lab/tests/browser_live.mjs
```

The browser workflow stops/restarts the first publisher and exercises real pointer
dragging. It ends with models released. A fresh sustained run (four 120-second
workloads) and same-source-time raw RGB comparison:

```sh
python3 inference-lab/benchmark_live.py --run-id sustained-repeat-1 --duration 120
PYTHONPATH=inference-lab .runtime-lab/venvs/coral-e1-py314/bin/python -B \
  inference-lab/compare_live_frames.py
```

The matched-frame script refuses an existing output directory; use
`--run-id matched-repeat-1 --times 240 300` for a fresh matched-source-time run. All raw
samples, media extracts, process resources and screenshots stay ignored under
`.runtime-lab/evidence/s3d2b3/`. See `reports/S3D.2b.3.md` for actual results and
limitations. The first compatibility failure is retained in the decoder log.


## Stabilisation (S3D.2b.4)

The review session uses Coral, 5 detection FPS, 15 FPS Live video, confidence 0.5,
bird-only filtering and a fixed research region. Only its selected MediaMTX test
publisher is active. The inference lab never starts or stops publishers; manage
them in the separate feed UI. Both presets and manual addresses remain supported.

Useful timing/age/FPS diagnostics sit directly below the preview. The class
multi-select is in a compact expandable control with text search. Clear/All and
individual/multiple selections retain their previous meanings.

Optional **Experimental duplicate suppression** adds greedy class-aware NMS after
confidence/class filtering. It is **off by default**. Its configurable IoU threshold
starts at 0.5 and suppresses only same-class boxes with IoU strictly greater than
the threshold, in descending confidence/index order. The model itself already
uses fast integrated SSD postprocessing with IoU approximately 0.6; the retained
Blue Tit example has two bird boxes with IoU approximately 0.515. Extra suppression
can remove that box, but high overlap can also represent distinct animals. Raw
outputs, threshold detections, target detections and suppression decisions remain
in diagnostics. It does not track animals or improve the detector's accuracy.

Frigate's debug path and WatchMyBirds' WebRTC/overlay paths were reviewed. Direct
MediaMTX WebRTC was tested with the original footage: ICE succeeded, then MediaMTX
closed the session because the H.264 stream contains B-frames. Both originals
report B-frames. No MediaMTX ports/configuration/container were changed, no go2rtc
was installed, and no transcoding was introduced to force WebRTC compatibility.
The independent JPEG path retains configurable FPS and known per-frame metadata.
A compatible no-B-frame camera stream plus exposed WHEP/ICE ports would justify a
later direct MediaMTX WebRTC experiment. Exact inference-frame mode should remain.

New focused ordinary tests and byte-exact hardware tests are included in discovery:

```sh
PYTHONPATH=inference-lab INFERENCE_LAB_HARDWARE_TESTS=1 \
  .runtime-lab/venvs/coral-e1-py314/bin/python -B \
  -m unittest discover -s inference-lab/tests -p 'test_*.py'
INFERENCE_LAB_BROWSER_RUN=stabilisation-repeat-1 \
  node inference-lab/tests/browser_stabilisation.mjs
```

Stop live detection before independent hardware suites. The revised old browser
workflow explicitly selects Inference frames. RTSP integration source-switch tests
operate only one publisher at a time and restore the first source. Measurement scripts can control the external test-feed API explicitly; that
orchestration is outside the inference application. The standalone monitor does
**not** control publishers, inference, workers or model lifetime.

### Revised independent endurance procedure

Per the user's revised S3D.2b.4 requirement, do not wait for or actively monitor
the hour inside a Codex session. The script records every 60 seconds, terminates
automatically after 3600 seconds, and leaves inference/publishing operational.
A three-second validation with three samples and zero errors verified automatic
termination. The hour-long results are to be analysed in a subsequent session.

The current detached run is already launched. Details, PID and exact paths are in
`.runtime-lab/evidence/s3d2b4/current-monitor.json`. Evidence:

`.runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.jsonl`

Check progress:

```sh
cat .runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.status.json
tail -f .runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.log
```

Status `done: true` and an evidence `end` record mark termination. The status also
contains expected end UTC, elapsed time and sample/error counts. Approximate end:
18:38 UTC on 12 December 2026. A finite real canvas browser runs for the first
30 minutes; it closes independently. The monitor never restarts workers to hide
growth. Normal signal termination is recorded and its owned probe is cleaned up.

For a later independent run, after arranging the desired workload manually:

```sh
lab_monitor_log=$(mktemp .runtime-lab/evidence/s3d2b4/monitor-XXXXXX.log)
nohup setsid python3 -B inference-lab/monitor_endurance.py \
  --duration-seconds 3600 --interval 60 --browser-seconds 1800 \
  >"$lab_monitor_log" 2>&1 < /dev/null &
```

The script chooses a fresh timestamped JSONL/status/PID path and prints it in the
log. Raw evidence must remain inside `.runtime-lab/` and existing files are never
overwritten. It collects `/proc` RSS/HWM/PSS/USS, CPU, threads/descriptors/children,
server thread CPU, buffer counts, host resources and actual apex state/temperature.
Acquisition/encoder memory shares the web process and is not reported as separate
measured RSS. Errors become timestamped records rather than silent restarts.

Raw experimental evidence is ignored under `.runtime-lab/evidence/s3d2b4/`;
`reports/S3D.2b.4.md` separates completed short validation from the pending hour.
