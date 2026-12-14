# S3D.2b.4 — Manual go2rtc Wi-Fi comparison review

13 December 2026. Investigation only. No streaming implementation, publisher,
configuration or historical evidence was modified; no service was started/restarted,
no inference ran, and nothing was committed or pushed.

## Finding

**The browser reached its 600-second timer, but video did not play continuously
for 600 seconds.** The matching run is `go2rtc-v1.10.0-ju9pymdl`, not the supplied
`go2rtc-v1.10.0-4o51nk26`. The latter expired during setup without an accepted Start.

The frame shortfall is principally explained by presentation stopping around
409–411 seconds after the operator switched tabs. The unmodified upstream player
then intentionally disconnected its invisible viewer. The observer failed to
represent that lifecycle accurately. This is **not evidence of a sustained 20 FPS
go2rtc stream**, and the 20 native drops do not represent all frames absent during
an intentionally stopped/paused interval.

The operator's smooth-motion observations remain useful positive evidence for the
viewed portion. This run is an interrupted comparison, not an equivalent successful
600-second continuous baseline. The agreed immediate next stage is a fresh,
unchanged-harness foreground run with the video tab kept selected and visible.

## Evidence identity and provenance

| Record | Established outcome |
|---|---|
| `go2rtc-v1.10.0-4o51nk26/result.json` | `setup_deadline`; no session-start or browser-final record |
| `go2rtc-v1.10.0-ju9pymdl/session-start.json` | Accepted Start, Bird-Lab UTC 14:56:54.297147, configured duration 600 s |
| Matching run `result.json` | `browser_heartbeat_expired`; cleanup verified; no server-side browser-final.json |
| Imported Windows browser export | runID exactly `go2rtc-v1.10.0-ju9pymdl`; `completed_deadline`, elapsed 600592.9 ms; 471 samples |

The original Windows export was copied by the operator from
`C:/Users/ianco/Downloads/go2rtc-go2rtc-v1.10.0-ju9pymdl.json` into the new review
directory as `browser-export.json`. It is automatic browser telemetry imported
manually, not a reconstruction. Its counters match the last server heartbeat record.
The custom MSE comparison uses the preserved **manually supplied diagnostic
transcriptions**, not an equivalent raw browser trace. Neither record proves
physical screen presentation or source-to-screen latency.

New evidence/analysis: **`.runtime-lab/evidence/go2rtc-manual-review-20261213-4pyczyn9/`**.
It contains the unchanged imported export, original-run preservation hashes,
operator observations, source analysis, read-only historical log extracts,
independent host checks, isolated fixture results and `analysis-summary.json`.
The existing run manifests were verified before analysis. Final preservation checks
are recorded separately in this directory. No existing failure was overwritten.

Manual observations: playback appeared equally smooth to custom MSE; birds arrived
and departed naturally; rapid blackbird feeding movements appeared smooth; no
noticeable stutter was reported. The operator subsequently confirmed switching to
another tab without realizing the visibility requirement. No exact visibility-event
timestamps were captured, so inferred event times below are labelled accordingly.

## Timeline: browser time and independent camera evidence

Browser elapsed time starts after Start acknowledgement. Server intervals start
at accepted Start; these are separate monotonic clocks with an unmeasured small
request/ack offset. Absolute Windows/Bird-Lab clock equality is not assumed.

| Approximate elapsed time | Evidence |
|---|---|
| 0–1.237 s, browser | One WS attempt/open; initial native presentation after 1237 ms |
| 2.004–314.004 s | Presented frames 25→9373; approximately **29.962 FPS** over 312.000 s |
| 315.599 s | Video paused, dimensions still 1280×720; camera remains connected |
| 316.005 s | Video resumed; sampled media time jumps 313.4259→314.705 s in 0.406 s; max callback gap reaches 900.2 ms |
| 316.005–409.005 s | Approximately **29.914 presented FPS** over 93.000 s |
| 409.005–410.589 s | Last three presented frames; counter reaches 12193 and never advances again |
| 410.589–414.590 s | Paused video, media time fixed at 407.5394 s; encoded bytes still arrive |
| 414.65 s, server | MediaMTX records clean RTSP reader teardown; actual camera TCP connection duration **414.48 s** |
| 415.601 s, browser | Dimensions become 0×0, readyState 0, empty buffer and media time 0; native quality counters reset |
| 465.589 s | Last successfully saved heartbeat; frames/bytes already flat |
| 474.602→534.601→594.596 s | Browser sampling intervals become approximately **60 seconds**, not one second |
| 496.20 s, server | Heartbeat expiry causes supervisor cleanup; streaming and control listeners stop |
| 534.601 s, browser | Next scheduled heartbeat after 465.589 s; target server has already stopped |
| 594.596 s | First sampled controlFailures=1; frames still 12193 |
| 600.593 s | Browser timer exports JSON and labels completed_deadline; server is already absent |

The last callback lies between the 409.005 and 410.589-second sample boundaries.
Therefore the final interval without further presentation is **at least 190.004 s**.
The camera remained connected for several seconds after presentation paused; those
received-but-unpresented frames are also not necessarily native dropped frames.

## Why the counters are not directly comparable as 600-second results

Both implementations derive presented-frame counts from
`requestVideoFrameCallback` metadata, accumulating differences. Callback counts are
distinct: custom MSE 17970 callbacks/17971 presented; go2rtc 12186/12193. The small
callback/presentation differences are not the approximately 5800-frame discrepancy.

Within this run, the go2rtc presented counter exactly equals its last callback's
`presentedFrames` value, 12193. The cumulative native-quality total is 12211, with
20 dropped frames. These are different browser observations/stages and should not
be forced into an exact presented+dropped identity. They broadly corroborate about
12200 observed frames, rather than an unexplained observer loss of 6000 callbacks.

The periods differ: custom MSE was reported visible for the 600-second session;
go2rtc accumulated normal approximately 30 FPS foreground presentation and then
about 190 seconds with none. Dividing 12193 by 600.593 produces about 20.3 FPS,
but is an invalid estimate of the playing stream's frame cadence.

The remaining small active-period deviations include recorded startup, native
waiting, drops and a pause/resume. No packet/frame identity trace establishes that
every encoded source frame was delivered. Nevertheless, the dominant shortfall is
the observed inactive tail, not sustained low delivery FPS or a counter arithmetic
error. Counter resets do not erase the cumulative totals: the raw native counters
become zero after source removal while the cumulative totals remain intact.

| Metric | Custom MSE preserved baseline | go2rtc export and interpretation |
|---|---:|---|
| Browser elapsed | 600038.2 ms | 600592.9 ms; includes inactive tail |
| Presented / callbacks | 17971 / 17970 | 12193 / 12186; flat after ~410 s |
| Native drops | 472, cause unknown | 20, cause unknown; not a tally of stopped playback |
| Media errors / recoveries | 0 / 0 | 0 / 0; intentional disconnect bypasses observer |
| Startup | 924.1 ms | 1237.0 ms |
| Native waiting | One, zero recorded duration | 18, cumulative 666.3 ms; pauses excluded |
| Maximum presentation interruption | 84.5 ms reported | 900.2 ms between callbacks; omits terminal ~190 s gap |
| Media bytes | 153464679 | 106797823, unchanged after ~414.6 s |
| Average over browser elapsed | 2.046 Mbps | 1.423 Mbps; misleading as active-delivery rate |
| Received-edge distance | 918 ms at checkpoints | Median ~361 ms in pre-final-pause samples; not source latency |
| Buffered history | 1.6–2.6 s checkpoints | Median ~16.9 s pre-final-pause; largely behind playback |

Neither the lower native drop count nor received-edge distance establishes a
technology advantage under these unmatched observation periods. Do not attribute
either run's drops to scene complexity. There is no custom-MSE CPU/memory trace
with which to rank resource usage.

## Confirmed observer and control-path limitations

All references here use **the preserved matching-run source**, not an assumed
historical implementation. Paths below are relative to that run directory.

1. **Visibility suspension is not reported.** `public/video-rtc.js:286` calls
   `disconnectedCallback()` on hidden pages. Lines 225–238 schedule disconnect after
   5000 ms; lines 334–351 close/null the socket and remove the video source.
   The harness sets `background=false` in `public/observer.js:106` and does not
   instrument visibility or `ondisconnect()`. This path matches the confirmed tab
   switch, paused/cleared video and clean camera teardown. Its precise event time
   was not recorded. Scrolling alone does not trigger the default player here:
   `visibilityThreshold=0` disables its IntersectionObserver.
2. **Connection/recovery diagnostics remain stale.** Upstream's WS close listener
   calls `onclose()` only if the socket still equals `this.ws` (`video-rtc.js:327`).
   Intentional disconnect already set `this.ws=null`. Consequently the observer's
   `onclose()` (`observer.js:49`) does not update “receiving” or increment recovery.
   Zero recovery/media-error counts do not establish uninterrupted playback.
3. **Terminal interruptions are omitted.** `metrics.mjs:18` updates maxGap only
   when another frame arrives; its snapshot at line 36 does not extend the current
   gap. With no next frame, the final 190-second absence is invisible to this metric.
   The reported 900.2 ms is real between-callback history, not a maximum over every
   period without video. `nativeMSE=true` is only a blob-source heuristic and also
   remains true with readyState 0; it is not proof of current playback.
4. **Two nativeCounterResets are not two reconnections.** The field sums resets of
   native total and native drop counters (`metrics.mjs:35`). Both decrease once to
   zero after source removal; connection attempts and opens remain one.
5. **Heartbeats depend on sample callbacks.** `observer.js:77` sends one every five
   sample callbacks, not every five seconds of elapsed time. Only 471 samples exist
   in 600.593 seconds. The final relevant scheduled attempts are at 465.589 and
   534.601 s, a 69-second gap. The server's 30-second heartbeat expiry
   (`harness-source/harness.py:287`) consequently shuts down around 496 s.
   The exact Chrome throttling/suspension mechanism/version was not recorded;
   the approximately minute-long callback gaps themselves are measured.
6. **Completed deadline is not an end-to-end success result.** `observer.js:81`
   labels and exports completion before attempting final server upload at line 96.
   The server was already stopped, so no browser-final.json was written there.
   The Windows download survives this failure, which is why importing it mattered.

The reported **one control failure** is a failed heartbeat attempt, recorded after
the server had expired. Its raw error class/HTTP status is not stored, so a precise
TCP/browser error string cannot be recovered. A failed final evidence upload is
not added to controlFailures; its catch only updates the UI. Thus one is not a
complete count of failed control operations. Successful Start and earlier heartbeats
show that the corrected port/CORS mapping worked; this is not the earlier CORS bug.
No corresponding media failure is implied.

Three isolated fixtures executed the unmodified preserved JS with fake media/socket
objects: intentional disconnect bypassed the onclose observer; a terminal no-frame
interval was omitted from maxGap; and two raw native counter decreases preserved
totals without any reconnection. Results: `isolated-observer-fixtures.json`. No
browser/service/camera session or implementation modification was used for these.

## Source, publisher, timestamps and media volume

Offline FFprobe inspection of the unchanged source established 1200.000 s,
36000 H.264 Constrained Baseline frames at 1280×720/30 FPS, zero B-frames, matching
PTS/DTS, regular 0.033333/0.033334-second steps and exactly 1200 one-second-spaced
keyframes. Source hash and packet statistics are in `offline-source-analysis.json`.
This is file analysis, not captured live RTP/MP4 timing.

The same publisher PID 1679055 has run since 10:51:24 using `-re -stream_loop -1`
and `-c:v copy`. There were no publisher log messages in the reviewed interval.
Given that process start and 20-minute source length, normal real-time looping
would put this run roughly at source 330–745 seconds, away from a loop boundary.
This is a pacing estimate, not a recovered live source timestamp. No evidence points
to looping, a publisher restart or a major timestamp discontinuity as the cause.

Sampled playbackRate is always 1.0. Active media time advances close to wall time;
there is no evidence of persistent slow playback or a 30→20 FPS timeline conversion.
The 315–316-second media-time advance exceeds elapsed time and is consistent with
a seek/catch-up on resume; upstream `connectedCallback()` can seek to buffered end.
Its exact trigger is unrecorded, so a brief prior tab change or native-control action
cannot be established uniquely. Brief unsampled rate changes cannot be excluded.

**Lower total media volume mainly reflects the shorter receive period.** Normalizing
106797823 bytes over the independently logged 414.48-second camera connection gives
approximately **2.061 Mbps**, close to custom MSE's 2.046 Mbps over 600 seconds.
Two long active browser intervals independently measure 2.057 and 2.084 Mbps.
This is not evidence of a one-third bitrate saving.

Ordinary source variation and mux overhead explain why these rates need not be
identical. Offline one-second elementary video rates range 1.714–3.272 Mbps;
414-second windows range 2.014–2.047 Mbps. go2rtc muxes access units into per-sample
MP4 fragments, whereas the custom FFmpeg command requests 200 ms fragments plus
keyframe fragmentation. Both counters include their own media-container bytes and
exclude transport overhead; their byte streams are not identical. No missing live
packet sequence has been reconstructed. Some data continued arriving after the
video paused, then delivery stopped altogether when the viewer disconnected.

## CPU, memory, threads and connection stability

There are 105 approximately five-second process observations, including pre-Start
setup and idle time after camera disconnection. Of these, 83 show the camera connected.

| Metric | Camera-connected samples | All sampled process lifetime |
|---|---:|---:|
| RSS, KiB | 19056–24844; median 23016 | 16480–24992; final 21952 |
| PSS, KiB | 19052–24840; median 23012 | 16476–24988; final 21948 |
| USS, KiB | Same range/median as PSS | Same range/final as PSS |
| Threads | 11–12 | 8–12 |
| Process count | One, no unexpected subprocesses | One |
| CPU | ~1.577% of one core between connected endpoint samples | Peak sampled interval ~1.994%; near zero after disconnect |
| Camera TCP connections | Exactly one | Zero before Start and after disconnect |

The service reports 6.578 CPU seconds over 526.035 seconds of total runtime.
Its cgroup memory peak is separately reported as 11.6M; cgroup charging and process
RSS have different accounting and must not be equated. Configured limits remained
512 MiB/128 tasks, with no evidence of limit termination.

RSS shows a bounded-looking sawtooth over this short record, not strict monotonic
growth. The first active minute averages 22488 KiB and the final active minute
23564 KiB; later idle RSS falls from 24992 to 21952 KiB. This does not establish a
leak, a long-term plateau or a leak-free 600-second active session. Windows Chrome,
GPU and SSH process memory/CPU were not measured. The earlier Chromium native-memory
question remains unresolved.

All 83 connected samples use the same camera socket inode. MediaMTX independently
records exactly one H.264 RTSP/TCP reader, opened 14:56:54.471895 UTC and cleanly
closed 15:03:48.951141 UTC. No reader reconnect/publisher restart appears in the
interval. Multiple ordinary HTTP sockets in early samples are not multiple viewers.
RTP sequence loss, SSRC changes and exact source timing were not captured, so this
does not prove perfect packet-level continuity.

## Cleanup and comparison limits

Both old setup-only and matching playback directories report successful cleanup:
owned process identity absent, cgroup absent/empty, unit inactive, media/control
ports refusing connections, and no remaining owned established connections. Current
read-only host checks independently confirm inactive recorded units, no go2rtc/harness
process, no 11984/11985 or test-forward listener, and no established camera reader
connection. MediaMTX and its publisher were deliberately left running.

The Windows SSH client may retain its local forwards until the operator stops it;
its process/listener and Windows browser cleanup cannot be independently verified
from Bird-Lab. The preserved cleanup proof covers the Bird-Lab-owned experiment.

The SSH tunnel differs from the custom direct-HTTP baseline. Payload counters omit
SSH/WebSocket/HTTP/TCP/IP overhead, retransmissions and control/static traffic. go2rtc
process CPU excludes Python supervision, SSH encryption and browser CPU. No packet
capture, shared clock, true source-to-screen reference or matched resource baseline
exists. Scene phase and browser version/power policy were not matched or recorded.
No quantitative transport/resource superiority claim is justified.

## Next stage: the agreed foreground rerun

Repeat the same no-transcode 600-second test with the **unchanged harness**, same
camera-like source, one viewer, inference stopped and the video tab continuously
selected/visible. Keep the window unminimised and avoid switching tabs, locking the
screen or sleeping until completion. This is an immediate protocol correction,
not a request to silently change upstream background/buffering/recovery policies.

Start a fresh run on Bird-Lab:

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/go2rtc-preview.sh --client-api-port 21984 --client-control-port 11985
```

Reuse the existing healthy matching SSH forward, or establish it from Windows:

```powershell
ssh -N -o ExitOnForwardFailure=yes -o ControlMaster=no -o ControlPath=none -o ServerAliveInterval=15 -o ServerAliveCountMax=2 -L 127.0.0.1:21984:127.0.0.1:11984 -L 127.0.0.1:11985:127.0.0.1:11985 ian@bird-lab
```

Open `http://127.0.0.1:21984/`, use `qa` and the new startup password, then Start.
Record the **fresh printed evidence directory**; do not reuse an expired setup run.
The browser should stay visible for the entire post-Start measurement. At completion
save its download and verify a matching server browser-final.json, completed-deadline
server result, rising frame/media counters through the end, full connection timeline
and cleanup. Close the tab/SSH forward afterward. Assess any drops/stalls from the
new evidence rather than inventing acceptance tolerances here. This report did not
start that rerun or any service.

Separately, before expanding testing, propose bounded QA-observer corrections for
review: record visibility/pause/seek/disconnect transitions and last-media/frame age;
include ongoing/terminal gaps; separate timer completion, foreground completeness
and server-export acknowledgement; log structured control errors without secrets;
and give heartbeat scheduling/expiry an explicit policy for throttled/hidden pages.
Do not just raise timeouts or set background playback to conceal the interruption.

Once a valid foreground baseline is reviewed, the next compatibility probe should
be the original 60 FPS/B-frame source, followed by bounded interruption/recovery,
multiple viewers and separately approved concurrent Coral/CUDA/dual-stream tests.
No such later stage was executed. No final Raven streaming choice is made.
