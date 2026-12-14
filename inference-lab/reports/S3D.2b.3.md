# S3D.2b.3 — Continuous RTSP detection and live preview

12 December 2026. Experimental Raven research in WAMF-QA. No commits or pushes.

## A. Existing implementation review and architecture

Reviewed S3D.2b.2, LABORATORY.md, engine, controller, worker protocol, runtime
configuration, static UI, tests and feed documentation before editing. All three
pre-existing untracked paths (`.gitignore`, `inference-lab/`, `runtime-lab/`) were
retained. A tar snapshot of accepted source is private evidence under
`.runtime-lab/evidence/s3d2b3/accepted-source.tar`.

Flask remains the independent UI; persistent E1 subprocesses own CPU/Coral models.
New `lab/live.py` owns one stream: FFprobe metadata → FFmpeg native RGB → one
replaceable frame slot → sampled persistent worker → matched JPEG/result pair.
`lab/geometry.py` supplies explicit region/filter/mapping functions. No detector
was added to WAMF, WAMF-DEV, Kingfisher or the MediaMTX feed application.

## B. Video decoding and dependency changes

Uses existing host FFmpeg/FFprobe **6.1.1-3ubuntu5**. No Python packages, venvs,
CUDA libraries, OpenCV, frontend framework or services were installed. E1 remains
Python 3.14.11 / NumPy 2.5.5 / LiteRT 2.4.1 with the isolated community delegate.
FFmpeg provides mature RTSP/TCP decoding without a new Python wheel/ABI question.

Initial live acquisition failed because this FFmpeg RTSP demuxer rejected
`-rw_timeout`. Its error was retained; switching to RTSP's `-timeout` resolved it.
Probe has an outer 7-second process deadline, sockets a 4-second timeout, and
frame acquisition a 6-second complete-frame watchdog. Decoder/colour conversion
use two threads each. GPU decode/inference was not enabled.

## C. RTSP connection and frame acquisition

Verified the existing feed API on 8080, MediaMTX on host **8555** (container 8554),
and both explicit paths. Started the existing `birdtest.mp4` and `birdtest2.mp4`
loops through the feed API; both selected stream copy. Inputs report H.264,
1280×720 and declared 60/1 FPS. Presets are `rtsp://bird-lab:8555/birdtest` and
`rtsp://bird-lab:8555/birdtest2`; manual RTSP URLs are validated separately.

FFmpeg continuously emits native RGB24. One slot replaces unconsumed frames;
there is no unbounded application queue. Each completed RGB frame gets an
increasing ID and monotonic arrival timestamp. Replaced frames represent
intentional sampling/backpressure, not packet loss. Native decoded FPS is
measured; source FPS is declared metadata. Source PTS/camera capture timestamps
are not exposed, so absolute source-to-browser delay is unmeasured.

## D. Continuous CPU and Coral inference

Models/delegate are initialized once per session and reused. A unique reusable
private RGB file passes each selected frame to the existing worker, avoiding
JPEG/PNG encode/decode before inference. It still copies frame bytes and uses
filesystem I/O. Worker `raw_size` selects RGB input; static image paths retain
their existing decode and EXIF handling. Model identity/hash/input checks remain.

One active stream, default 5 FPS. Sampling waits interruptibly and takes the
latest available frame. A worker exit or inference/delegate failure ends the
session with an explicit error and releases resources; there is no Coral-to-CPU
fallback. Static inference/comparison/model load returns HTTP 409 during live
operation. Stop releases workers; static testing is then available again.

## E. Target class filtering

The multi-select uses the verified model's actual indexed label map, including
its duplicate/unusual historical entries. No bird-only check remains in engine
initialization. Default is all labels. Clear retains none; individual/multiple
selection and reset to all are supported. Threshold acceptance is inclusive.
`raw_outputs` retains model boxes/classes/scores/count; `threshold_detections`
retains confidence-accepted results; `detections` contains retained target classes.
Filtering changes which results are shown, not the model's accuracy.

## F. Fixed region and coordinate mapping

One drag rectangle, stored as normalized source **x0,y0,x1,y1**, independent of
browser size. Left/top floor and right/bottom ceil to source pixel edges;
minimum crop size is 8×8 pixels. Crop original RGB before direct resize to
320×320. Reset returns to full-frame detection. Region changes apply to subsequent
frames, and each result records its settings and actual crop.

Raw SSD `box_yxyx` remains normalized **ymin,xmin,ymax,xmax relative to the crop**.
`box_pixels` is **x,y,width,height in the original full frame**, clipped to the
crop and translated by its source offset. `region_pixels` is half-open
left,top,right,bottom; `region_dimensions` gives width/height. Full-frame mode
uses an identity-offset crop. The preview always shows the full frame. An
additional detector-input preview was deferred; exact crop/input dimensions are
available in diagnostics.

## G. Static bounding-box table investigation

Confirmed a **UI field-order bug**, not a model/geometry bug. Flask sorts JSON
object keys, yielding `height,width,x,y`; the table used `Object.values` but
labelled the values `x,y,w,h`. SVG correctly read each named field. The table now
explicitly reads `x,y,width,height`. Raw SSD ordering, clipping, pixel conversion
and static overlay coordinates were correct and were preserved. Browser regression
checks compare rendered table values to named fields after real inference.

## H. Live UI

Static and Live RTSP tabs retain all original image/upload/comparison controls.
Live controls cover presets/manual URL, CPU/Coral, verified model, FPS, threshold,
class multi-select, full-frame/region, Start/Stop, Apply settings and Reset region.
Source/backend/model require restart; other settings apply to subsequent frames.

Lightweight HTTP polling plus ID-addressed JPEGs uses the existing Flask server.
The browser loads a JPEG and installs it with its exact SVG result together.
Only two completed previews are retained; expired frames return 410. Preview
runs at up to detection FPS, rather than placing stale boxes on unrelated video.
Frame age is visible; interruption/Stop clears preview. Diagnostics distinguish
source metadata, decoded/detection/browser FPS, preprocessing/invocation/
postprocessing/total, worker round-trip, acquisition delays, JPEG cost, rolling
median/P95, replacements, connections, worker identity and actual Coral ownership.

## I. CPU versus Coral measurements

Warm timings in milliseconds, median / P95; 600 sampled unique completed frames
per run (first invocations excluded). Each session completed 602 detections over
about 126.65 seconds including startup; the measured steady window was 120.05–120.07
seconds. Across all four runs: 480.25 measured seconds and 2408 completed detections.

| Mode/backend | Invoke | Preprocess | Postprocess | Worker total | Sustained FPS |
|---|---:|---:|---:|---:|---:|
| Full CPU | 18.47 / 20.32 | 33.21 / 36.89 | 0.10 / 0.13 | 51.77 / 56.62 | 4.993 |
| Full Coral | 6.49 / 6.81 | 40.37 / 44.87 | 0.11 / 0.16 | 47.07 / 51.70 | 4.992 |
| Region CPU | 25.75 / 31.21 | 20.70 / 22.82 | 0.11 / 0.14 | 47.16 / 52.84 | 4.992 |
| Region Coral | 7.73 / 8.77 | 20.47 / 22.79 | 0.22 / 0.31 | 29.00 / 31.52 | 4.993 |

Steady completion FPS uses sampled completion timestamps; UI recent rates were
4.988–4.996. Startup-inclusive detection FPS was ~4.753 and decoded FPS ~57.09;
within the measured windows decoded RGB arrival rate was **59.99–60.00 FPS**.
This distinction prevents presenting the declared 60 FPS as a measured startup
average. Each run replaced 6627–6628 frames while processing current frames.
Connection-to-first-RGB was 6.140–6.166 seconds; first completed result was
6.260–6.279 seconds. FFprobe/decoder startup dominates this delay.

| Mode/backend | Arrival → processing median/P95 ms | Arrival → result median/P95 ms | RGB write + worker round-trip median/P95 ms | JPEG median/P95 ms |
|---|---:|---:|---:|---:|
| Full CPU | 8.85 / 19.66 | 74.85 / 87.78 | 62.59 / 68.21 | 4.09 / 4.73 |
| Full Coral | 8.55 / 20.05 | 72.33 / 85.61 | 59.36 / 64.80 | 4.50 / 6.06 |
| Region CPU | 8.69 / 19.82 | 71.49 / 85.92 | 58.49 / 64.79 | 4.57 / 5.23 |
| Region Coral | 9.18 / 20.28 | 63.75 / 78.95 | 42.91 / 48.43 | 11.26 / 17.25 |

JPEG cost varied substantially; it is not part of invocation time. Preprocessing,
RGB transfer/worker diagnostics, decoding and preview are material overheads.
The faster Coral invocation does not translate into the same factor of total
pipeline improvement. CPU region invocation was slower than CPU full-frame in
this workload; no single cause was established. Input/content and host scheduling
were not controlled enough to attribute it to the crop operation itself.

Raw sanitized metrics and resource ranges: [s3d2b3-performance.json](s3d2b3-performance.json).
Separate short cold-start samples on the second stream measured CPU/Coral worker
handshakes at 347.72/348.87 ms and model loading at 19.59/24.07 ms. Coral delegate
initialization was 7.02 ms (included in loading). First invocation was 13.80 ms
CPU and 19.12 ms Coral; first worker totals were 48.30/49.35 ms. These are individual
cold observations on a different source segment, not paired warm speed ratios.

Live browser transport sampled 41 JPEG requests: median ~250,300 response bytes
and 4.21 ms request-to-loading-finished over local Chromium HTTP. At 5 FPS that
payload is roughly 1.25 MB/s, an arithmetic estimate rather than measured LAN
throughput. Browser display FPS depends on polling/rendering and is shown
separately; these transport timings exclude screen presentation. A live 10 FPS
control check completed 25 additional detections in 2.502 seconds, not a sustained
10 FPS benchmark.

## J. Full frame versus fixed region

The benchmark uses a fixed normalized `[0.25,0.2,0.75,0.85]` region: 640×468 source
pixels versus 1280×720 full frame. This rectangle is a reproducible research
setting, not a motion region or a claim that it is optimal for the clips.

In 600 retained result samples per run, full-frame CPU/Coral had bird labels in
4/5 frames; region CPU/Coral in 11/10 frames. Bench appeared in 600/600 full-frame
samples and 595/596 region samples. These are output occurrence counts, not recall
or precision; samples are not exact PTS pairs. Raw below-threshold bird candidates
occurred repeatedly (22/27 full-frame CPU/Coral candidates; 204/214 region
candidates). This illustrates threshold instability, without proving that every
candidate corresponds to a visible bird.

The frozen RGB comparison initially uses requested source times 10, 30 and 60
seconds from both clips, with full frame and the same fixed rectangle. CPU and
Coral input tensor SHA-256 matched in all 12 pairs. At threshold 0.3, region inputs
frequently produced person false positives over the empty feeder scene; full
inputs produced intermittent skateboard labels. At `birdtest` 30 seconds, CPU
accepted skateboard at 0.3046875 while Coral did not; at `birdtest2` 30 seconds,
Coral accepted skateboard at 0.3046875 while CPU did not. These are retained
backend threshold differences. They are not species classifications or successful
wildlife detections.

A further **eight matching RGB pairs** use the already validated 240/300-second
Blue Tit/Great Tit source times, from both clips, with the same preselected
rectangle. All input tensor hashes matched. On `birdtest`, the highest bird
scores were:

| Familiar source time | Full CPU / Coral | Fixed region CPU / Coral |
|---|---:|---:|
| 240 seconds (Blue Tit frame) | 0.31640625 / 0.31640625 | 0.76953125 / 0.76953125 |
| 300 seconds (Great Tit frame) | 0.4765625 / 0.48828125 | 0.51171875 / 0.5 |

Thus both full-frame examples miss bird at threshold 0.5, while the same fixed
region retains a bird at that threshold. Coral's exact 0.5 is accepted inclusively.
The region also produces additional bird/other-class candidates; detection counts
must not be read as counts of distinct animals. These familiar selected frames
are diagnostic examples, not accuracy evaluation or model tuning. No region or
threshold was tuned to these frames. The previously established Robin crop benefit remains a
useful observation, not proof of general region accuracy improvement.

## K. Sustained operation and resources

Four independent 120-second measured windows, alternating CPU/Coral within each
mode, at 5 FPS / threshold 0.5 / all classes. The same first clip is restarted
from its beginning before each run. Probe/join timing differs, so these sustained
runs are comparable workloads, not exact same-PTS detections. A separate frozen
RGB comparison uses matching requested source times from both familiar clips.

The sampler polls every 120 ms, deduplicates frame IDs, records raw results and
samples server/worker/decoder `/proc` CPU time, RSS, descriptors and threads plus
host load/memory and apex temperature. Process CPU uses one core = 100%.
Preview JPEG encoding is always included; browser/network/display overhead is
separately limited by the polling/HTTP transport. The host was not exclusive or
frequency-controlled. These short runs cannot establish long-duration leak or
thermal stability. No TPU utilization estimate is presented.

| Run | Worker CPU % | Decoder CPU % | UI CPU % | Worker RSS range KiB | Decoder RSS range KiB | UI RSS range KiB |
|---|---:|---:|---:|---:|---:|---:|
| Full CPU | 51.3 | 53.5 | 27.6 | 87,668 | 83,124–92,552 | 71,232–75,104 |
| Full Coral | 21.1 | 57.1 | 29.8 | 71,652–82,324 | 78,316–90,764 | 87,172–89,588 |
| Region CPU | 58.9 | 52.8 | 27.5 | 84,832 | 83,836–88,156 | 100,192–100,252 |
| Region Coral | 13.2 | 66.1 | 35.7 | 80,876 | 83,796–90,672 | 111,584–111,612 |

The UI includes acquisition, JPEG encoding, HTTP handling and benchmark polling.
These numbers are average process CPU seconds per wall second, not TPU use or
instantaneous percentages. Worker RSS was flat within most runs; decoder RSS
varied. UI RSS stepped upward across sequential workload changes, even though it
was mostly flat within each run. This remains an allocator/high-water retention
concern to monitor, rather than evidence proving no memory leak. Host load series
ranged 0.14–2.77; MemAvailable ranged 13,032,684–13,284,020 KiB. Coral temperature
was 32.8→35.8°C in full-frame and 33.55→36.55°C in region operation.


## L. Stream interruption and recovery

Each failed attempt is time-bounded; retries use interruptible 1–5 second delays.
Twenty consecutive failed connections end the session explicitly; successful
complete frames reset the count. Source interruption clears buffered/previews
and reconnects. Stop kills/reaps probe or decoder and joins acquisition/inference;
shutdown closes workers and delegates. A hung native worker request remains
bounded by the existing configured worker timeout.

## M. Test results

**Passed:** 27 ordinary tests (16 original static/protocol tests plus 11 live
cases); seven original opt-in hardware tests; six host RTSP integration tests.
Ordinary discovery reports 34 tests, with seven hardware tests skipped unless
opted in. Tests include validation, single-slot replacement, sampling, frame
expiry, filtering, crop pixels/remapping, even-sample rolling timing, lifecycle,
worker cleanup, mode exclusion, real Coral ownership and failure paths.

RTSP integration passed: invalid URL HTTP 400; unavailable source and stopping
while reconnecting; source switching including the second feed; repeated
CPU/Coral cycles and descriptor checks; missing Coral delegate with no CPU
fallback; SIGKILL of active inference worker; isolated server SIGTERM during
active Coral detection with worker/decoder reaped and device released.

Real Chromium workflow passed CPU start/overlays, threshold 0.3, bird-only then
bird/cat/dog filters, reset to all, 10 FPS control, real pointer-drag region,
640×468 source crop, resized image/SVG alignment, region reset, CPU Stop, Coral
start with actual device descriptors, publisher stop/visible reconnect/blank
preview, publisher restart/recovery, Stop/device release, and return to static
CPU/Coral comparison. Rendered static table values matched explicit x/y/w/h.
No JavaScript exception occurred. Screenshots and complete results remain private.

Initial browser run failed because the test clicked a still-disabled Start button
before the status poll re-enabled it following Stop. Corrected the test to wait
for the enabled control; the complete second run passed. The initial decoder
option failure and failed browser run are retained. A test-only unclosed HTTPError
warning was corrected; final integration tests are clean. No runtime/delegate
compatibility fallback was needed.

Eight additional alternating start/stop cycles left device ownership 0, no decoder
PID, four server descriptors and two server threads after every stop. Server RSS
was 70,756→87,320 KiB, with most growth at the first backend switch and smaller
later increases. There was no accumulating worker/decoder/descriptor count;
memory retention still needs a longer investigation. The original static browser
workflow additionally passed uploads, invalid upload handling, static overlays,
CPU/Coral comparison and release after the live changes. A fresh browser attached
to the active final Coral session and verified controls reflected its actual
backend/source. Review screenshots were visually inspected.

Sanitized cold/resource/test and familiar-frame observations:
[s3d2b3-validation.json](s3d2b3-validation.json).

## N. Files created or modified

Modified: `lab/engine.py`, `lab/controller.py`, `lab/web.py`, `worker.py`,
`templates/index.html`, `static/lab.js`, `static/lab.css`, `LABORATORY.md`.
Created: `lab/live.py`, `lab/geometry.py`, `static/live.js`, `tests/test_live.py`,
`tests/integration_live.py`, `tests/browser_live.mjs`, `benchmark_live.py`,
`compare_live_frames.py`, this report, `s3d2b3-performance.json` and `s3d2b3-validation.json`.
All paths above are within `inference-lab/`. No runtime provisioning change was
needed. Downloaded/model/native/media artifacts and previous evidence remain
intact. New raw evidence, RGB extracts and browser profiles stay in ignored
`.runtime-lab/`. No change to MediaMTX source, original media, Kingfisher or DEV.

## O. Limitations and concerns

One stream/model/rectangular region only; no tracking, motion, masks, CUDA or
species classification. Fixed research crop may exclude wildlife elsewhere.
Model scores are not accuracy measures; clip familiarity and sparse observations
preclude accuracy claims. Backend score/box differences remain. RGB byte transfer,
full-rate software decoding, Pillow resizing and JPEG output remain measured
optimization opportunities. Browser preview has no audio or smooth 60 FPS video.
The unauthenticated server and manual RTSP network access are for a trusted LAN.
Temporary Coral ACL and isolated native delegate limitations from S3D.2b.2 remain.

## P. CUDA research next steps

Inventory the P2000's actual driver and compatible runtime/model paths in a new
isolated experiment. Choose a supported inference model/runtime, document any
conversion, and compare matching decoded RGB tensors/frames and labelled cases
against this CPU/Coral reference. Measure decode, transfer, preprocessing,
invocation and preview separately. Do not assume the compiled Edge TPU model can
run on CUDA. Keep model changes and accuracy evaluation separate from transport.
No CUDA stack was installed here.

## Q. Review access and final state

Exact LAN startup command:

```sh
cd /home/ian/WAMF-QA/WAMF-QA
./inference-lab/run.sh --host 0.0.0.0 --port 8090
```

Browser: **http://bird-lab:8090**. PID: `.runtime-lab/inference-lab/server.pid`;
current log: `.runtime-lab/inference-lab/server-s3d2b3.log`.
**Final verified state:** laboratory listening on `0.0.0.0:8090`, server PID
1168627, normal development user. Coral detection is **active** on
`rtsp://bird-lab:8555/birdtest2`, full frame, 5 FPS, threshold 0.5, all classes.
The compiled worker holds `/dev/apex_0`; the CPU worker is stopped. Both original
MediaMTX loops are publishing in stream-copy mode. Both Frigate versions remain
stopped. WAMF remains active (observed PID 1014551); it was not reconfigured or
restarted by this stage. The temporary Coral ACL remains as in S3D.2b.2. Stop
live detection to release the decoder/model/device or return to static testing.

Hash verification matched 299 DEV source files, 5629 DEV `.venv312` files, all 20
MediaMTX component files, all five original videos, 111 earlier reviewable evidence
files, and 37,195 earlier runtime/artifact entries. The accepted source snapshot
shows only the eight existing laboratory files listed in N changed; new files
are additional. The initial preservation helper used an incorrect DEV root;
`preservation-corrected.json` is the authoritative successful check, including
symlink identities. No DEV/environment/media/source change was made to resolve
that checking error.

The continuous laboratory is operational and left available for manual review.
No changes are committed, staged or pushed.
