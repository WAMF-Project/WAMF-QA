# S3D.2b.4 — Contained go2rtc harness and instrument validation

13 December 2026. The approved isolated harness is implemented. Short local
instrument validation and relevant regressions were run; the full 600-second
Windows/Wi-Fi comparison has **not** been started. No final Raven architecture or
bundling choice follows from this work. Historical evidence/reports are unchanged.

## Operator procedure, after approval to begin the manual comparison

Leave the existing publisher serving `birds-720p30-gop30-20min.mp4`, unchanged, and
keep inference stopped. Use the same Windows Chrome/Wi-Fi laptop and one visible
tab. No packet capture or deliberate network interruptions are part of this run.

**Bird-Lab: one foreground startup command from any directory:**

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/go2rtc-preview.sh
```

The command validates prerequisites/source publisher/ports, verifies or downloads
the pinned archive, generates private configuration, starts and verifies the
contained process, then prints the private evidence path, login password and SSH
command. Keep the terminal visible. Do not run it with sudo. A failed prerequisite
stops the run rather than changing configuration or installing dependencies.

**Windows PowerShell: one foreground SSH command:**

```powershell
ssh -N -o ExitOnForwardFailure=yes -o ControlMaster=no -o ControlPath=none -o ServerAliveInterval=15 -o ServerAliveCountMax=2 -L 127.0.0.1:11984:127.0.0.1:11984 -L 127.0.0.1:11985:127.0.0.1:11985 ian@bird-lab
```

**Browser URL:** `http://127.0.0.1:11984/`

Authenticate as `qa` using the fresh password printed in the Bird-Lab terminal,
then press **Start** once. No DevTools, environment-variable transfer or resource
monitoring terminal is needed. Port 11985 is control/telemetry only; open the page
on 11984, not 11985, and use `127.0.0.1` rather than a different browser hostname.
If either Windows forwarded port is already occupied, stop and resolve that
conflict; do not expose the API on another LAN interface to work around it.

Setup is bounded to **300 seconds after readiness**. The browser's **600-second
measurement starts after Start acknowledgement**, including native video startup
delay as in the previous MSE experiment. Time spent logging in does not consume
the measurement. If setup expires, the harness stops; launch a fresh run rather
than extending a stale process. The Start owner cannot be replaced by refreshing
the page or opening another preview.

Observe bird motion as before. The page displays connection/codec, actual avcC
codec, dimensions, elapsed time, media bytes/rate, callback FPS, presented/dropped
frames, startup, callback gaps, native waiting, reconnect events, buffered duration,
received-edge distance and playback rate. Normal upstream catch-up may use 1.1×.
Do not treat that as a higher source FPS.

At the deadline, the page stops its player, automatically downloads a JSON result
and posts the same structured evidence to Bird-Lab. The **Download evidence again**
link permits a manual retry if Chrome blocks automatic downloads. The server copy
is independent of the browser download policy. Save the result, then close the
tab/navigate to `about:blank`, and press Ctrl+C in the Windows SSH terminal.
The Bird-Lab foreground command stops/reaps its owned unit and prints cleanup
verification. Its private run directory contains `browser-final.json`, resource
samples, containment, identity, cleanup and result records. A missing final record
is a failed/incomplete experiment; retain `browser-latest.json` and failure records.

**Early Stop:** press **Stop and export**. The page disconnects, exports and awaits
a bounded server acknowledgement. Ctrl+C in Bird-Lab also stops owned work;
page-close is best effort, backed by the server heartbeat/deadline. Do not use
`killall ffmpeg`, stop the publisher or kill unrelated processes.

## Files created

- `inference-lab/go2rtc-preview.sh` and `go2rtc_preview.py`: QA-environment entry.
- `inference-lab/go2rtc_eval/{__init__.py,harness.py}`: supervisor/control sampler.
- `inference-lab/go2rtc_eval/{index.html,observer.js,metrics.mjs}`: passive observer.
- `inference-lab/go2rtc_eval/upstream/{video-rtc.js,LICENSE,README.md}`: unmodified
  pinned player and licence/provenance, not an upstream fork.
- `inference-lab/tests/test_go2rtc_eval.py`, `test_go2rtc_metrics.mjs` and
  `go2rtc_browser_smoke.cjs`: bounded fixtures and real short smoke.
- This new report; new private QA cache, run directories and validation evidence.

No existing custom MSE, JPEG, inference, publisher, production WAMF, Kingfisher or
historical report implementation was edited. Nothing was committed or pushed.

## Binary and player identity

Native release **v1.10.0**, commit `e220416fd477324be6d4e85491b1b2903a8bf4ee`.
Actual bounded `--version` output: `go2rtc version 1.10.0 (e220416) linux/amd64`.

| Artifact | Verified SHA-256 |
|---|---|
| Downloaded `go2rtc_linux_amd64.tar.gz` | `345d02a82ccd36028d98ef821cdc50cedabe919710c0d7506a86ed0e397d179b` |
| Extracted native ELF | `8f62906778a00f4ea99d596f840f214ff413a8d7533d570ee978499e09fc0f5a` |
| Unmodified `video-rtc.js` | `3fc4141c0a1540f02b13c9d3a23619ca3886a6d3f021ac8d7454f118796e88fa` |

The archive matched the digest recorded in the reviewed investigation. Every run
rehashes the archive and player, extracts only the single regular expected archive
member, checks AMD64 ELF identity, checks version/commit and records binary identity.
The extracted ELF is not the separately published UPX raw-binary asset: their
digests should not be assumed identical. Native binaries exist only in private QA
directories. GitHub's digest is not a detached signature/reproducible-build proof.
[Pinned release](https://github.com/AlexxIT/go2rtc/releases/tag/v1.10.0).

## Architecture and effective containment

```text
Unchanged trusted MediaMTX simulated RTSP camera
  -> go2rtc native RTSP/TCP -> native MP4 mux -> authenticated loopback WS :11984
  -> SSH forward -> pinned VideoRTC MSE -> native HTML video

Python supervisor -> finite user-systemd unit + /proc/cgroup/socket sampling
Browser -> loopback-only control :11985 (Start, heartbeat, final evidence)
```

go2rtc serves the observer's public files as well as media; the Python control
server accepts bounded JSON and does not relay media or implement a reverse proxy.
The upstream source `rtsp://bird-lab:8555/birdtest#media=video#backchannel=0` is fixed;
no source/publisher settings are changed. The only enabled optional modules are
`api`, `ws`, `rtsp`, `mp4`; mandatory app/streams initialization remains upstream.
Local RTSP output and WebRTC are disabled. No FFmpeg/executable-source module or
transcoding is used. Only root static files and `/api/ws` are registered.

Actual readiness checks verify:

- Only `127.0.0.1:11984` belongs to the go2rtc listener; no owned UDP listeners.
- Anonymous static and WebSocket requests, and an incorrect password, return 401.
- Config/restart/exit/streams/WebRTC/JPEG routes return 404.
- Served player bytes match the pinned digest.
- Actual cgroup `memory.max=536870912`, `pids.max=128`, and `NoNewPrivileges=yes`.
- Actual process UID remains the unprivileged operator; `/proc` NoNewPrivs is 1.
- No unexpected process in the go2rtc cgroup, and at most one camera connection.

The control listener is `127.0.0.1:11985`, with exact-Origin checks and a random
per-run capability served only by the authenticated page. It permits four active
handler connections, a queue of four, three-second socket deadlines, a 1 MiB
request/stored-evidence bound and 180 authenticated session requests. Malformed,
partial, conflicting and excessive requests are rejected. Handler threads are
joined during shutdown, allowing completed responses to finish. Tokens/passwords
are not written into browser diagnostics or shared manifests.

`allow_paths` remains a route filter, **not** an RTSP source authorization boundary.
A trusted operator with the API password could bypass the Start UI and address
raw RTSP sources or open extra WebSockets. The single-viewer restriction is enforced
by the QA Start controller, not a new upstream admission system. Keep both listeners
loopback-only and the tunnel/password private. This is not production WAMF auth.
NoNewPrivileges and cgroups do not remove the operator account's existing filesystem
or network permissions. The identified unsafe upstream RTSP allocation remains a
production-adoption blocker; this run uses the trusted simulated camera only.

## Deadlines, storage and recovery observations

Default process RuntimeMaxSec is **960 seconds**: 300 setup + 600 measurement +
60 readiness/cleanup margin. It is a ceiling, not a shortened browser timer.
Server measurement acknowledgement grace is 15 seconds. Loss of control heartbeats
for 30 seconds ends an incomplete run explicitly. Unit stop is bounded to five
seconds; launcher waits/kills are bounded and target only the generated owned unit.

Resource samples run every five seconds (two in explicit 5–30 second smoke mode),
at most 220 rows. Each includes cumulative CPU seconds and interval CPU percentage
on a one-core basis, RSS, readable PSS/USS, threads/tasks, cgroup process count and
owned TCP/UDP sockets/camera connections. Unreadable PSS/USS are null, not zero.
No packet capture is performed. SSH/Chrome/whole-host CPU is not folded into the
go2rtc process CPU result. The Python control supervisor's own CPU/memory overhead
is not included in that component measurement. Windows browser OS CPU/RSS/USS are
not accessible from this page and are not claimed as automatic measurements;
optional Chrome/Windows Task Manager observations must be labelled separately.
Sustained memory stability requires the manual run.

Logs are capped at 2 MiB while excess output is drained. The browser retains at
most 610 one-second rows and 24 recent events/outcomes. Server latest heartbeat
replaces one bounded current file; final evidence is one bounded session file.
Each new run gets a fresh private directory. Existing evidence is never rotated
away. Binary download is bounded in size/time; archive member size is capped at
32 MiB. Per-run source snapshots and hashes identify the actual harness/player.
Historical directories deliberately accumulate across explicitly initiated runs;
these limits are per run, not a global evidence-retention policy.

Upstream MSE buffering, 8 MiB pending policy, history trimming, 1.1× catch-up and
WebSocket reconnection scheduling remain untouched. The observer does not prescribe
a seek, flush or append policy. Private pending queue bytes/hardware decoder status/
total network bandwidth are unavailable (null), not measured zeros.

Counter collection uses cumulative differences, detects observed native-counter
decreases, and observes native loadstart. rVFC metadata presented-frame totals are
distinct from callback counts and native dropped/total-video counters. Startup is
separate from post-presentation native waiting. Across reconnects, playable old
buffer is not labelled blackout: close-to-next-presentation, media-replacement
blackout and actual callback gaps are recorded separately. Recent event lists are
bounded; cumulative session counts are retained. End-to-end/source-to-screen timing
and physical display timing are not established by any of these measurements.

## Instrument validation and codec finding

The live smoke uses existing local headless Chromium/Node CDP without added packages.
Its `--no-sandbox --disable-gpu` settings are explicit local validation limitations;
they are not instructions for Windows Chrome. A smoke is not Wi-Fi, hardware-decoder,
visual-motion or long-duration evidence.

Actual playback established that go2rtc advertises MIME
`video/mp4; codecs="avc1.42001F"` while the received initialization avcC contains
**`avc1.42C01F`**. A small passive init-box diagnostic records both independently.
The upstream MIME helper sanitizes capability flags, whereas initialization uses
the received SPS. This does not show video transcoding or a changed publisher.
[MIME helper](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/h264/h264.go),
[mux initialization](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/mp4/muxer.go).

The smoke verifies ftyp initialization, moof media, blob-backed native MSE with no
WebRTC track, 1280×720, substantial rVFC presentation, and exact agreement between
the observer's native dropped/total counters and Chrome's final native values.
Presented-frame accumulation matches the last callback metadata independently of
callback count. Automatic download and server export are both checked. A replicated
610-row payload-size check verifies the observed schema fits the server body bound.
Counter reset/recovery/blackout and unavailable-metric edge cases have deterministic
JS fixtures; actual network-loss recovery has not been exercised in this initial run.

Failed runs are retained: the first smoke did not reach Start/result collection;
its runner injected an Authorization header into cross-origin control requests,
incompatible with the intended CORS headers. Normal Chrome auth-challenge handling
replaced that runner mechanism. Its missing raw network trace is not fabricated.
The second smoke completed actual playback but failed an overly strict expected
MIME assertion; this prompted the verified MIME/avcC distinction above. These are
harness-validation failures, not established go2rtc Wi-Fi failures.

## Automated regression results and retained evidence

| Check | Result |
|---|---|
| Focused Python | 16 passed |
| Focused JavaScript metrics | 7 passed |
| Complete ordinary inference-lab discovery | 113: 104 passed, nine expected skips |
| Controller | 2 passed |
| Existing feed fixtures, existing local image | 53 passed |
| Existing MSE append/session/player JS | 7 / 8 / 6 passed |
| Existing feed upload JS | 14 passed |

Hardware/live-RTSP inference opt-ins were disabled. No Coral or CUDA inference ran.
The feed suite's publisher/FFmpeg calls are mocks, not changes to the live publisher.
Its existing image `86a33071984f` ran without network/devices/capabilities, with a
read-only source mount and finite deadline, then explicit removal verification.
No image pull or package installation occurred.

Initial broad regression failures are preserved: resolving the venv interpreter's
symlink selected base Python and lost installed packages; the rerun used the intact
QA venv path. The feed suite then exposed missing Waitress in that environment and
was rerun successfully in its existing image. No tests were modified to conceal
those environment failures. No existing MSE file/B-frame coverage was removed.

Evidence locations:

- `.runtime-lab/go2rtc-harness-regression-5c3j6xkz/`: failed base-interpreter invocation.
- `.runtime-lab/go2rtc-harness-regression-g6lqo089/`: passing inference/controller/JS,
  plus retained missing-Waitress feed attempt.
- `.runtime-lab/go2rtc-feed-regression-dqoap5y8/`: passing 53-test image run and cleanup.
- `.runtime-lab/go2rtc-v1.10.0-r0j4o8wg/`: retained first browser-runner failure.
- `.runtime-lab/go2rtc-v1.10.0-peibevri/`: retained successful playback/MIME assertion failure.
- `.runtime-lab/go2rtc-v1.10.0-43o7lhgw/` and `go2rtc-v1.10.0-1avtclsr/`: passing
  intermediate instrument runs; final validation is recorded separately below.

## Final smoke and independent cleanup

Final completed-harness run: **`.runtime-lab/go2rtc-v1.10.0-v2e66ufa/`**.
Its `instrument-validation.json`, `browser-final.json`, browser download,
`resource-samples.jsonl`, `containment.json`, `cleanup.json`, source snapshot and
manifest are retained. The supervisor manifest describes files present when it
exited; smoke-driver summaries and final regression logs were added afterward.

| Final local instrument smoke metric | Measured |
|---|---:|
| Browser measurement elapsed | 18009 ms |
| Startup | 336.3 ms |
| Callback / presented / native total frames | 529 / 530 / 533 |
| Native dropped frames | 2; cause not established |
| Received media / initialization | 4524888 / 678 bytes |
| Maximum callback presentation interruption | 66.664 ms |
| Native waiting | One, 34.9 ms |
| Recovery attempts / media errors / runtime JS exceptions | 0 / 0 / 0 |
| Buffered history duration / received-edge distance at end | 17.733 s / 90.497 ms |
| Playback rate at end | 1.0 |
| Resource samples | 10 |
| RSS | 16624–24356 KiB |
| PSS / USS | 16620–24352 KiB, each |
| Interval CPU, one-core basis | 1.979–2.476% |
| Threads / processes | 8–12 / one |
| Maximum upstream RTSP connections | One |

These short samples include setup and do not establish a stable memory plateau.
History duration includes media behind playback; it is not the amount queued ahead
and is not source latency. The observed upstream history policy was not altered.
No conclusion about visible bird motion or domestic Wi-Fi follows from headless
local playback.

The final automatic cleanup verified the recorded process identity absent, its
cgroup absent/empty, unit inactive, both ports refusing connections, no related
listeners and no remaining established media/control/camera connections from the
recorded endpoints. An independent host inspection after the smoke also found no
owned process, active QA unit, camera connection or 11984/11985 listener. Browser
process-group/profile cleanup is checked independently by the smoke driver. The
existing simulated camera/publisher remains running and was not managed by cleanup.

The final 113-test ordinary discovery was repeated after the cleanup refinement;
its log is `go2rtc-v1.10.0-v2e66ufa/final-regression.log`. Retained evidence and source
identity are additionally indexed by the validation record created alongside this
report under `.runtime-lab/evidence/go2rtc-harness-validation-20261213-*/`.

## Remaining limits and approval boundary

The manual 600-second Wi-Fi result is still pending. Actual loss/recovery, long
memory stability, original 60 FPS/B-frame compatibility, multiple viewers,
concurrent Coral/CUDA, dual-stream synchronization, snapshots, recordings and
overlays remain later separately approved evaluations. No privileged packet capture
or total-wire-bandwidth measurement was performed. SSH transport and encryption
costs preclude a directly matched comparison against the earlier direct-HTTP
baseline; that baseline lacks CPU/memory/wire telemetry in any event.

The approval amendments are implemented with one small additional forwarded
loopback control port, and a Basic-auth login using the startup password. No media
proxy, upstream patch/fork, persistent service or production dependency was added.
The instrument preflight used several short bounded attempts and retained failures;
none was the 600-second manual evaluation. No other scope deviation is intended.

Stop here with owned processes cleaned up. Await operator approval before starting
the full Windows/Wi-Fi comparison using the commands above.
