# S3D.2b.4 — Inference laboratory stabilisation and performance

12 December 2026. Experimental Raven work in WAMF-QA. Implementation and short validation complete. The user revised the endurance
protocol to an independent one-hour run with one sample per minute; its results
will be analysed in a subsequent session. No completed hour is claimed here.
No source is committed or pushed.

## A. Baseline investigation

Reviewed the accepted S3D.2b.2/S3D.2b.3 reports, LABORATORY.md, uncommitted source,
worker protocol, engine, decoder, browser renderer and tests. Preserved the accepted
source in ignored `s3d2b4/accepted-source.tar` before editing. The existing
`.gitignore`, `runtime-lab/` and `inference-lab/` untracked work was retained.

Original pipeline: native 720p RGB at source rate → one replaceable inference slot
→ 5 Hz sampling → 2,764,800-byte RGB file → worker image reconstruction, EXIF copy,
RGB conversion, crop, BICUBIC resize, NumPy preparation → persistent LiteRT model
→ JPEG per completed inference → status JSON + ID-addressed JPEG polling.
There was no JPEG encode/decode before inference. The redundant operations were
full-frame byte transfer and image copies, rather than an encoded-image round trip.

One publisher was active for all new single-stream measurements. The test harness
explicitly stops the unused feed through its existing API; the inference
application contains no publisher management. Both source presets and manual
RTSP addresses remain supported. Neither feed application's source nor original
media was changed.

A fresh two-minute full-frame Coral baseline used the original implementation,
5 detection FPS, threshold 0.5 and all classes, with a real local Chromium client.
Source was the same 1280×720/declared-60-FPS familiar clip. The observed local
browser rate was higher than the user's LAN reference, but remained constrained
to inference frames. Tables below use this measured baseline, not substituted
reference numbers. The host was not frequency controlled or exclusively reserved.

## B. Preview bottlenecks and technical references

The old browser awaited a large status/result response, then a JPEG and browser
decode, and then slept another 150 ms. It also fetched only completed inference
frames. Even perfect transport therefore could not show movements between 5 Hz
detections. Native 60 FPS decoding did not improve that presentation limit.

### Frigate reference

Read source from the stopped installed Frigate 0.18 container and the tagged
[v0.18.4 sources](https://github.com/blakeblackshear/frigate/tree/v0.18.4). Relevant
paths are `video/ffmpeg.py`, `util/image.py`, `video/detect.py`,
`camera/state.py`, `api/media.py`, `track/norfair_tracker.py`, and
`track/object_processing.py`.

Frigate's capture loop writes a finite shared-memory frame pool and passes names
and times through a nonblocking bounded queue, skipping on full. Its debug JPEG
endpoint takes a current frame/metadata snapshot under a lock, converts YUV,
draws tracked objects, resizes and encodes JPEG quality 70, and yields multipart
MJPEG at the requested FPS. Requested output FPS alone does not prove fresh
source frames at that rate. Debug drawing distinguishes current-frame and older
object state. Norfair supplies identity, temporal state and estimates; the inspected
renderer uses object boxes, so this inspection does not establish per-display-frame
interpolation in that debug path. Tracking continuity cannot be recreated merely
by increasing preview FPS. Frigate was not started for a new benchmark.

Applied techniques: one frame source, bounded latest-frame sharing, independent
presentation scheduling, explicit timestamps, and cached encoding shared across
clients. The existing lightweight JPEG endpoint was retained and improved,
rather than importing Frigate/OpenCV/tracking or a streaming framework.
Frigate's [MIT licence](https://github.com/blakeblackshear/frigate/blob/v0.18.4/LICENSE)
was checked and retained with the ignored reference copy. No Frigate code was
copied into the laboratory implementation.

### WatchMyBirds and MediaMTX WebRTC decision

Reviewed [WatchMyBirds streaming documentation](https://github.com/arminfabritzek/WatchMyBirds/blob/main/docs/streaming.md)
and pinned code at commit `5a8a224ae0789a6219c21c884fcd55e229a80201`, particularly
`templates/stream.html`, `assets/js/tracking_overlay.js`, and
`web/blueprints/live_stream.py`. The project uses go2rtc WebRTC in an iframe with
an MJPEG fallback and reachability checks. Its current public template explicitly
disables the detection overlay. A separate PTZ tracking overlay polls status every
200 ms and tweens boxes over 200 ms in requestAnimationFrame; invalid/disabled
state and fetch errors clear it. It has no frame-ID association to WebRTC video
and no independent browser age-based expiry in that module. The SSE detection
endpoint feeds UI events/ticker, not proof of exact box/video synchronisation.
The current code therefore does not establish the requested exact detection
synchronisation or a universal stale-detection guarantee. Its
[Apache-2.0 licence](https://github.com/arminfabritzek/WatchMyBirds/blob/main/LICENSE)
was checked. No WatchMyBirds code or go2rtc service was introduced.

Existing MediaMTX already enables WHEP on container port 8889 and ICE UDP 8189,
but those ports are not published to the LAN. A local Chromium probe read the
existing container directly, without changing configuration or starting another
publisher. **ICE succeeded, then MediaMTX closed the session with:**
`WebRTC doesn't support H264 streams with B-frames`. The original first and second
clips both report `has_b_frames=1`. Chromium displayed zero video dimensions.
This isolates a real codec failure from mere port/NAT failure. Logs/screenshots
are preserved. [MediaMTX's codec documentation](https://mediamtx.org/docs/features/webrtc-specific-features)
describes that compatibility limitation and the separate WHEP/ICE networking
requirements.

Decision: retain shared-decoder JPEG presentation for this stage. Direct WebRTC
would require compatible footage or re-encoding, additional published ports/ICE
configuration, and a strategy for independently timed overlay metadata. A relay
alone would not provide selectable 5/10/15/25 FPS from a 60 FPS source. No
transcoder, replacement MediaMTX container, host port change or second streaming
server was introduced. For compatible no-B-frame sources, reusing MediaMTX WebRTC
remains preferable to adding go2rtc and should be evaluated separately. No WebRTC
latency/resource success is claimed from the failed original-footage probe.

## C. Independent live preview implementation

One RTSP decoder now serves two latest-frame consumers: inference and a separate
JPEG encoder thread. Live encoding targets 5, 10, 15 (default) or 25 FPS regardless
of detection rate, class selection or whether a model result contains objects.
Only one decoder connection/process is needed. Each consumer has one replaceable
RGB slot; each mode retains two JPEGs. Encoding is performed once per preview
frame and shared by clients, not repeated for each viewer.

The browser requests one newest JPEG at a time from `/api/live/preview` and reads
compact metadata from `X-Lab-Frame`. Target-period scheduling subtracts fetch and
decode time, replacing the former unconditional post-processing sleep. It skips
unchanged IDs (204), aborts slow requests, and discards
responses from old sessions/modes. There is no per-client frame queue, extra RTSP
connection or encoder. The final browser paints into one reusable canvas, closes every decoded
ImageBitmap in a finally block, and does not create per-frame DOM images/blob
URLs. A provisional DOM-image path grew to about 0.9–1.0 GiB aggregate browser PSS
and plateaued during a five-minute probe. The first canvas probe failed because
the running Flask server had cached older HTML; that invalid probe is retained
and excluded. Compatible canvas initialization was added, and a repeated valid
probe rendered about 14.8 FPS without exceptions, with sampled browser PSS around
0.29–0.39 GiB after startup. Long-run findings below remain separate from that
short observation.

Full diagnostics update separately at 1 Hz; rolling
statistics are cached for one second instead of repeatedly sorting per video
request. The existing exact frame endpoint remains available.

A normal image/frame-pull mechanism was preferred over a new multipart parser:
measured rates reached the requested targets closely, while each response can
carry observable frame/session/age metadata using ordinary browser APIs. Slow
clients skip ahead and cannot block inference. This trades more HTTP requests and
JPEG bandwidth for simple bounded behaviour and precise debugging metadata.

## D. Overlay synchronisation and expiry

**Live video:** select the newest completed result whose frame ID/time is no later
than the displayed preview, from the same session UUID and connection generation.
Boxes are explicitly labelled earlier detections, not exact detections of the
video frame. No box interpolation or object tracking is performed. Age is elapsed
from the inference frame's decoded arrival. A result older than 600 ms draws no
boxes. A newer applicable empty result clears them immediately. The browser also
expires overlays when no fresh JPEG arrives. Regions remain visible separately.

**Inference frames:** image and detections come from the same completed inference
record and share the exact frame ID. Zero overlay offset means exact association;
it does not mean the source frame is current. Preview frame age is separate.

Source/session/reconnection boundaries clear frame/result caches. In-flight
responses are invalidated on session/mode changes. Model boxes remain normalized
crop-relative ymin/xmin/ymax/xmax in raw results; rendered boxes remain original
full-frame x/y/width/height pixels. Region coordinates, rounding and minimum sizes
are unchanged. Browser resize does not alter source coordinates.

Reported ages start at decoded arrival, not original camera capture or original
media PTS. Browser preview age adds request/decode elapsed time conservatively to
server arrival age, rather than assuming browser and server monotonic clocks
share an epoch. Absolute camera-to-screen latency is unmeasured.

## E. Duplicate bounding-box cause and optional suppression

Captured the familiar 240-second Blue Tit cropped input and its raw Coral result.
At confidence 0.5, two bird boxes remain: scores 0.76953125 and 0.609375,
with IoU approximately 0.515. They are already present in raw model output, before
coordinate translation or browser drawing. The renderer replaces SVG children
and draws one rectangle per retained result, so this example is not accumulating
stale SVGs. Paired source-pixel overlays were retained before/after suppression.

Read both model FlatBuffer custom options using existing tooling in the preserved
candidate-A environment, without installing/upgrading anything. Both contain
`TFLite_Detection_PostProcess`, `use_regular_nms=false`,
`nms_iou_threshold=0.6000000238418579`, `max_detections=10`, and one class per
detection. The observed pair is below that built-in IoU threshold and therefore
is not evidence that the model forgot suppression.

An optional experimental greedy class-aware NMS stage is now configurable,
**off by default**, with initial IoU 0.5. It suppresses only same-class boxes with
IoU strictly greater than the threshold, ordered by descending confidence and
original index. In this example it removes the lower-score box. Raw outputs,
threshold-accepted detections, target detections and each suppression decision
remain available. Confidence scores and model files are unchanged.

Tests retain moderate-overlap separate-animal boxes and different-class overlaps.
A high-overlap separate-animal example deliberately demonstrates that suppression
can remove a valid animal; proximity/overlap alone cannot prove identity. The
familiar two-magpie sequence is included in observations, but the model sometimes
labels one animal dog. Neither that scene nor synthetic box tests establish
accuracy of suppression for all close birds. Leave NMS off when investigating
raw model behaviour or overlapping animals.

## F. Preprocessing investigation and improvements

Instrumented read/image construction, EXIF copy, RGB conversion, crop, resize,
array preparation and tensor transfer. Isolated warm 720p profiles showed legacy
full-frame preparation around 10 ms, dominated by BICUBIC resize (~7.6 ms), rather
than an image-codec round trip. Region preparation was around 5.5–5.9 ms.
Concurrent live measurements were slower; isolated microbenchmarks are not
substituted for loaded pipeline timings.

Video now skips EXIF handling, redundant RGB conversion and full-frame crop
copies. The parent prepares identical RGB BICUBIC-resized tensor bytes and writes
only 307,200 bytes, nine times less transfer data than a 720p RGB frame. The worker
loads a uint8 view shaped `[1,320,320,3]` and retains the same quantisation/tensor
assignment/model invocation/postprocessing. Static-image decode/orientation
continues through its original branch. There is no JPEG/PNG in inference.

A provisional version used NumPy in the parent. Process samples exposed five
idle numerical-library threads and added parent memory despite no need for array
math. The final version uses Pillow RGB bytes directly; NumPy remains in workers.
Both byte and array paths match the legacy tensors exactly. A preliminary CPU
run was preserved and stopped before being presented as final endurance evidence.

Regression checks cover random RGB resolutions/crops plus real Blue Tit, Great
Tit and Robin inputs, both backends and full/region modes: tensor SHA-256, output
SHA-256 and detection boxes/scores matched before/after for each backend. No
resampling approximation, colour/quantisation change or unexplained detector
change was accepted. Full-frame resize remains material overhead; shared memory
or a faster equivalent implementation requires its own measured validation.

`preprocessing_ms` and `total_ms` include parent image preparation plus worker
prepared-tensor handling/model processing. Tensor-write time, per-stage image
operations and worker tensor-read/assignment are separate. The compatibility
`worker_roundtrip_ms` field measures parent preparation through worker reply,
including transfer, scheduling, diagnostics and serialization; it is not pure IPC.
JPEG encoding and acquisition-to-result remain distinct.

## G. Decoder efficiency

Added an FFmpeg FPS filter before RGB conversion/emission, targeting 30 FPS to
cover the supported maximum detection rate (30) and preview rate (25). Native
source resolution is retained for crop/box accuracy. The compressed source still
contains approximately 60 frames per source second. Reducing RGB emission does
not imply avoiding dependent H.264 picture decoding.

UI/JSON now distinguish declared source FPS, emitted RGB FPS, selected/completed
detection FPS, encoded preview FPS and browser installed-image FPS. The legacy
`decoded_fps`/`decoded_frames` fields remain compatibility aliases for RGB output;
`actual_decoded_fps` is explicitly unknown, not silently inferred from output.
An isolated decoder-emission experiment is provided but was not executed under
the revised usage budget; no isolated decoder CPU saving is claimed. The short
whole-pipeline cost table below records the CPU usage actually measured.
No GPU decoding/CUDA requirement was introduced. A later hardware decode or
compatible no-B-frame WebRTC/transcode experiment must measure actual host and
browser cost rather than assuming output-rate savings equal decode savings.

## H. Fast-moving wildlife observations

Decoded matching RGB samples at nominal 10 Hz from familiar source windows:
`birdtest` 97–105 s, 237–243 s, 297–303 s and `birdtest4` 1138–1142 s. Total:
240 source samples, two detection modes and both backends; 480 CPU/Coral tensor
pairs matched. A nested even-index subset supplies equivalent 5 Hz sampling.
These are nominal accurate-seek/FPS-filter sample times; original encoded PTS was
not logged. Contact sheets and raw outputs are retained. These familiar clips
are not an unseen or expert-labelled accuracy dataset.

The first window shows arrival, a brief feeder visit and departure around
99–102 seconds. Longer familiar Blue Tit/Great Tit windows and the two-magpie
scene cover stationary/multiple-animal behaviour. Examples on Coral:

- At nominal 99.0 s, the full-frame bird score is 0.21875: threshold rejection,
  not simply a browser miss. At 99.1 s the crop has bird 0.4140625, between the
  chosen 5 Hz samples; 10 Hz observes it, but 0.5 still rejects it.
- At 99.2 s full frame has 0.31640625 while the fixed region has 0.62890625.
  At 99.3 s full-frame raw output has no bird class while the region has 0.546875.
  Sampling, threshold and crop context contribute separately.
- At 101.0 s the full-frame output has no bird class, while the fixed region has
  0.7265625. At 101.5 s full frame has 0.359375; a higher preview rate cannot make
  a 0.5 model acceptance appear.

At threshold 0.5, the eight-second visit window has 9/80 positive full-frame
samples on each backend at 10 Hz, versus 4/40 in the nested 5 Hz subset. Region
counts are CPU 21/80 versus 11/40 and Coral 20/80 versus 10/40. These are sampled
output occurrences, not precision/recall; doubling sample count is not doubling
accuracy. More frequent sampling observes additional intermediate positive frames
but cannot repair low-confidence/misclassified/missed animals. A full preview
also shows arrivals outside the selected rectangle. The multiple-magpie scene
retains the earlier dog/bird class confusion; optional NMS does not fix it.

The old UI could not show any movements between inference frames by construction.
Independent preview now displays those movements even with an empty result.
Some extremely short events may still fall between 15 Hz presentation frames;
sampling phase, codec decode and model limitations remain separate questions.

## I. Endurance methodology and results

The user revised the endurance requirement to conserve session usage: do not wait
for or actively monitor the hour-long test. The earlier ten-second sampler and
queued post-endurance actions were cancelled. Their partial evidence was retained.
No automatic model releases, benchmark reruns or cleanup cycles remain scheduled.

Completed shorter CPU operation: **615.02 seconds**, **3056 detections**,
5 FPS inference / 15 FPS encoding / threshold 0.5 / bird-only / fixed region.
The first five browser minutes used the provisional DOM-image renderer; a further
short canvas probe ran near the end. Consequently its aggregate browser figures
must not be represented as a clean final-canvas CPU/browser endurance comparison.
The backend and tensor path remained unchanged throughout that run.

The cancelled Coral sampler's last complete sample was **590.01 seconds**,
with **2913 processed detections**. This is a short observation, **not an hour-long
endurance result**. Its raw samples remain under `coral-endurance-final/` for
separate analysis. No worker was periodically restarted to conceal growth.

New standalone [monitor_endurance.py](../monitor_endurance.py) is read-only with
respect to the lab, workers and publishers. Defaults: 3600-second duration,
60-second cadence. It records RSS/HWM/PSS/USS, CPU seconds, threads/descriptors/
children, server thread CPU, bounded buffers, host resources, stream/inference
state, errors and actual apex temperature/ownership. It optionally owns a finite
browser probe, cleans that child up, and terminates on its monotonic deadline.
Errors are timestamped JSONL records; status updates are atomic. Existing files
are never overwritten. A three-second/one-second-cadence validation produced
three real samples, zero errors, an end record and automatic termination.

The detached one-hour monitor is running independently, PID **1278069**, at
**60-second cadence**. A real canvas browser is scheduled for the first 1800 seconds.
Its completion does not stop inference or the selected publisher. Initial launch
was verified with one valid sample and zero errors; no ongoing hour monitoring or
analysis was performed after that launch.

- Evidence: `.runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.jsonl`
- Status: `.runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.status.json`
- Log: `.runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.log`
- Launch details: `.runtime-lab/evidence/s3d2b4/current-monitor.json`

Check progress without entering another test session:

```sh
cat .runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.status.json
tail -f .runtime-lab/evidence/s3d2b4/endurance-20261212T173820Z.log
```

`done: true` in status and a JSONL `end` record mark termination. The status includes
expected end UTC, sample/error counts and elapsed time. A signal stop is recorded
separately. Follow-up analysis should verify the end record and actual workload,
worker identity, connection history and resource trends before making endurance
claims. The scheduled end is approximately **18:38 UTC on 12 December 2026**.

## J. Memory retention findings

Acquisition and both JPEG encoders share the web process, so independently
measured RSS/PSS for each thread is unavailable. Their CPU time and explicitly
bounded buffer sizes are available. Worker, decoder and browser process memory
are measured separately. New live/worker byte paths avoid image-copy and parent
NumPy costs, but allocator retention versus progressive growth is assessed from
the timed curves, not assumed from implementation.

The short CPU worker's memory and descriptors were stable in its samples, while
web memory rose modestly as bounded histories filled. The short Coral observation
retained one worker PID and bounded caches. These observations do not establish
an hour-long plateau. Final plateau/growth findings are explicitly deferred to
the independently collected evidence and a later session.

Two avoidable costs were addressed: parent NumPy/idle threads were removed, and
per-frame DOM images/blob URLs were replaced with a canvas and closed bitmaps.
The valid short canvas probe reduced aggregate browser PSS substantially from
the earlier approximately 0.9–1.0 GiB observation, without claiming leak freedom.
Underlying Python/native allocator retention has not been exhaustively attributed
with a heap profiler. Acquisition and encoder RSS cannot be separated from their
shared web process; their thread CPU and buffer sizes are measured instead.

## K. Before/after performance and preview-rate cost

Sanitized completed measurements are in
[s3d2b4-measurements.json](s3d2b4-measurements.json). Preliminary and final runs are
identified by run name. Comparisons use the same source, dimensions, model pair,
threshold and rate; fixed-region cost runs additionally share region/classes.
Continuous source sections differ; these are equivalent workloads rather than
exact PTS-locked performance experiments. Frozen tensor tests cover numerical
identity separately. Local browser timing is not presented as measured LAN
throughput or camera-to-screen latency.

Final-canvas short control/resource windows were approximately 7.1 seconds each,
with 5 FPS Coral detection and full-frame input. CPU is process CPU-time delta,
one core = 100%; browser numbers sum Chromium processes. PSS and ages are end
samples, not long-run averages or P95. These short windows establish costs and
operation, not a sustained maximum-rate benchmark:

| Preview target | Actual browser FPS | Web CPU % | Worker CPU % | Decoder CPU % | Browser CPU % | Browser PSS MiB | Preview / overlay age ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5 | 5.01 | 29.8 | 2.3 | 45.3 | 33.3 | 273.8 | 301 / 376 |
| 10 | 10.02 | 39.5 | 2.4 | 41.9 | 47.5 | 297.3 | 103 / 305 |
| 15 | 14.00 | 43.2 | 2.4 | 36.9 | 56.3 | 333.5 | 142 / 213 |
| 25 | 24.53 | 47.0 | 2.5 | 29.7 | 72.3 | 301.1 | 48 / 251 |

The original 120-second full-frame baseline measured median preprocessing
25.96 ms (P95 43.87), invoke 6.45 ms (6.76), worker total 32.49 ms (50.59), and
arrival-to-result 57.80 ms (81.07). Local browser median was about 4.51 FPS; the
user's LAN reference was lower. The intermediate independent-preview prototype
measured 14.77 browser FPS at target 15 with equivalent full-frame settings,
preprocessing 18.68 ms (27.58), invocation 6.73 ms (7.31), and total 25.75 ms
(34.77). That prototype still had parent NumPy/DOM-image costs and is labelled
intermediate, rather than presented as the final memory implementation.

The final short CPU/Coral observations use the same fixed region/5 FPS/bird-filter
settings, with different continuous source sections. Median / P95 milliseconds:

| Stage | CPU, completed shorter run | Coral, cancelled short observation |
|---|---:|---:|
| Preprocessing | 13.77 / 19.00 | 15.37 / 27.28 |
| Invocation | 26.62 / 35.86 | 7.04 / 8.03 |
| Processing total | 40.23 / 54.00 | 22.73 / 34.39 |
| Arrival to result | 74.54 / 106.05 | 58.17 / 87.60 |

Crop differences must not be credited to optimisation in comparisons against the
full-frame baseline. Frozen tensor/output checks isolate numerical equivalence.
Long-run host CPU, memory, frame-age/overlay-age percentiles and thermal/resource
trends remain pending the independent evidence. Decoder emission was reduced to
30 RGB outputs/s, but a separate completed isolated 5/15/30/60 decode CPU matrix
was not run under the revised usage budget; no proportional H.264 decode saving
is claimed. The existing CPU/process samples remain reviewable in the JSON files.

15 FPS remains the default: visibly more continuous video than inference-only
presentation, with lower measured client/encoding cost than 25 FPS. The latter
is optional, not a recommendation to increase inference rate.

## L. Automated, hardware and browser validation

The full final suite includes 35 ordinary tests and eight explicit hardware tests.
Focused cases cover independent preview/inference schedulers, no-detection video,
empty clearing, expiry, source/session/generation isolation, exact frame pairing,
bounded caches, class-aware/disabled suppression, close-animal overlap risk,
preprocessing equivalence and cleanup. Existing static/protocol/hardware/RTSP
coverage is preserved; test-only source switching now explicitly runs one publisher.

The original exact-preview browser workflow selects Inference frames and passed
CPU/Coral, threshold/classes, real drag/reset/resize, feed interruption/recovery,
release and static comparison. The new workflow checks 5/10/15/25 preview FPS,
independence from 5/10 detection FPS, continuing video with no retained classes,
box clearing, exact mode and a throttled client. Slow-client inference continued
while the browser could not download each JPEG in time. Final canvas exact/independent browser workflows and the original static browser
workflow passed after the renderer change. They included actual CPU and Coral,
class filters, drag/reset/resizing, 5/10 detection FPS, 5/10/15/25 preview FPS,
slow-client inference independence, stream interruption/recovery, device release
and return to static comparison. Short release validation observed apex ownership
0 and no remaining decoder/worker child processes. The review session was then
restored to Coral. The former queued post-hour checks were cancelled under the
revised instruction; no claim is made that those longer cycles ran.

## M. Files created or modified

All application/test/report changes are within `inference-lab/`. Modified:
`lab/live.py`, `lab/engine.py`, `lab/web.py`, `worker.py`, `lab/geometry.py`,
`static/live.js`, `static/lab.css`, `templates/index.html`,
`tests/browser_live.mjs`, `tests/integration_live.py`, and `LABORATORY.md`.
Created: `lab/preprocess.py`, `lab/presentation.py`, `measure_pipeline.py`,
`profile_preprocessing.py`, `observe_wildlife.py`, `summarize_stability.py`,
`tests/test_stabilisation.py`, `tests/test_prepared_hardware.py`,
`tests/browser_stabilisation.mjs`, `tests/preview_probe.mjs`,
`tests/webrtc_reference_probe.mjs`, `monitor_endurance.py`, `measure_decoder.py`
(the isolated decoder experiment is provided but was not run), this report and
`s3d2b4-{measurements,validation}.json`.

Private raw results, reference source/licences, screenshots/contact sheets,
profiles, model-option inspection, process samples and runner logs are ignored
under `.runtime-lab/evidence/s3d2b4/`. No dependencies were installed, environments
upgraded, original media overwritten or feed application code changed. MediaMTX
configuration/ports/container identity were retained. Frigate remains stopped.

## N. Remaining limitations

No tracking, CUDA, species classification, multi-stream inference, automatic
regions or production detector abstraction. Live boxes can lag a moving animal;
their age is visible and bounded, not interpolated into a claimed detection.
JPEG bandwidth is higher than compressed WebRTC, and absolute capture timestamps
are not available. WebRTC failed on the original B-frame footage; compatible
sources need separate exposure/security/clock/codec validation. Suppression can
remove close animals and is off by default. Familiar sparse observations are not
an accuracy benchmark. Longer/varied endurance is needed beyond the measured run.

## O. Recommendations for S3D.2c CUDA research

Retain this CPU/Coral tensor/output reference and independent preview measurements.
Inventory the P2000's actual decode/encode and inference support separately.
Measure hardware decoding without assuming it changes WebRTC B-frame compatibility.
A no-B-frame encode or compatible camera could unlock MediaMTX's compressed browser
path without go2rtc; include browser decode and overlay clock alignment in that
comparison. For inference, validate any model conversion against frozen tensors,
boxes/classes/scores and labelled wildlife cases. Keep data transport, detection
accuracy and GPU execution measurements separate.

## P. Current service and hardware state

Exact laboratory startup command, after stopping any existing listener:

```sh
cd /home/ian/WAMF-QA/WAMF-QA
./inference-lab/run.sh --host 0.0.0.0 --port 8090
```

Browser: **http://bird-lab:8090**. PID: `.runtime-lab/inference-lab/server.pid`;
log: `.runtime-lab/inference-lab/server-s3d2b4.log`. Only `birdtest` is publishing `birdtest.mp4` in stream-copy loop mode;
`birdtest2` is stopped. Coral is active with 5 detection FPS, 15 FPS Live video,
confidence 0.5, bird-only filtering, fixed normalized region
`[0.25,0.2,0.75,0.85]`, and optional NMS off. The CPU worker is stopped and the
Coral worker owns `/dev/apex_0`. Both Frigate versions remain stopped. WAMF is
active and was not changed/restarted by this stage. The temporary Coral ACL remains.

The detached monitor and its finite browser probe are the only new scheduled
measurement activity. It does not stop the laboratory when it ends. No queued
post-endurance actions remain. The user can manually review the lab now; hour-long
findings will be analysed in a subsequent session.

Preservation checks matched 299 DEV source files, 5629 DEV environment files,
20 MediaMTX source files, five original videos, 111 previous reviewable evidence
files and 37,195 earlier runtime/artifact entries. All 3109 checked E1 installed
file RECORD hashes matched. Previous evidence and accepted source were preserved;
changes are restricted to laboratory files listed above. No commit, staging or push.

## Subsequent QA review: browser-probe invocation and accounting

The original `endurance-20261212T173820Z` evidence completed its one-hour monitoring
window with 60 samples and one browser failure. Its final resource samples support
resource stability subject to wider review, but Chromium never launched: uppercase
UTC `T`/`Z` characters violated the browser run-ID contract. The original JSONL,
status, logs and error count remain unchanged.

The focused [browser-probe correction report](S3D.2b.4-browser-probe-correction.md)
records the lowercase browser-ID fix, explicit one-time terminal accounting,
bounded cleanup, automated regressions and a successful 180-second monitor / 120-second
real-browser validation. It also documents a related, unmodified caller-validation
gap in `measure_pipeline.py`. The outstanding 1,800-second browser workload has
**not** been run. Neither S3D.2b.4 nor Coral validation is marked complete; the
proposed next workload requires explicit approval.
