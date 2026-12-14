# S3D.2b.4 MSE Phase 1 — HTTP 409 reliability corrections

13 December 2026. Isolated WAMF-QA experiment. Implementation and automated
regression checks complete; **600-second domestic Wi-Fi retest not started**.
MSE remains an experimental candidate, not Raven's final preview technology.
Previous reports and evidence remain historical and were not overwritten.

## Root causes addressed

The investigation reproduced four problems in the prior experiment:

1. Every IDR discarded the previous GOP, even when resource ceilings had ample
   capacity. A sequential viewer missing just the last fragment could receive 409.
2. A handler-lifetime `busy` flag could reject the next request after the preceding
   response had reached the client but before its handler finalized.
3. Recovery discarded its lease and attempted a new claim before asynchronous
   close acknowledgment. Recovery could generate its own viewer conflicts.
4. Browser diagnostics collapsed all conflicts to `HTTP 409` and excluded deliberate
   recovery interruption from presentation-gap/stall interpretation.

These mechanisms are corrected. The original manual run's exact sequence remains
unproven because its diagnostic information could not distinguish those paths.

## Files changed

Modified only experimental implementation and tests:

- `inference-lab/mse_poc/server.py`: rolling retention, response ownership,
  generation-aware API, structured errors; preserve explicit unsupported-GOP errors.
- `inference-lab/mse_poc/player.js`: same-lease recovery, bounded acknowledged Stop,
  error-specific handling and cumulative session diagnostics.
- `inference-lab/mse_poc/index.html`: load the session helper.
- `inference-lab/tests/test_mse_poc.py`: updated expectations and deterministic
  retention, HTTP race, ownership, generation and connection-bound tests.
- `inference-lab/tests/mse_browser_fixture.py`: optional test-only injected expired
  cursor for a finite real-browser recovery check.
- `inference-lab/tests/mse_browser_smoke.cjs`: verify optional recovery and print
  interruption measurements.

Added:

- `inference-lab/mse_poc/session.js`: constant-space timing/counter helper and
  bounded close acknowledgment, also exercised directly in Node.
- `inference-lab/tests/test_mse_session.cjs`: measurement and close regressions.
- `inference-lab/tests/test_mse_player.cjs`: actual browser scripts exercised in a
  deterministic DOM/network/clock fixture, without substituting recovery logic.
- This report.

No inference/JPEG preview, MP4 parser, FFmpeg command, publisher settings,
WAMF-DEV or Kingfisher source was changed. No dependencies were installed.

## Revised retention and playback position

The shared immutable fragment store retains multiple complete GOPs plus the
current developing GOP. It evicts the oldest complete GOP prefix when any of the
existing ceilings would otherwise be exceeded:

- 12 seconds of retained decode timeline.
- 8 MiB retained fragment payload.
- 120 retained fragments.

The retained beginning remains a verified random-access fragment. A single GOP
that cannot fit fails explicitly, clears the retained store and stops ingestion
through the existing remux failure path. The specific GOP-limit reason survives
remux cleanup. No viewer can pin retained history or block the reader on a socket.

Existing viewers continue with the next sequence anywhere within retained history.
Open and resync select a recent suitable IDR, preferring one with at least 350 ms
pre-roll when available. They do not select the oldest retained GOP merely because
that history is now available. Browser catch-up, native timestamped playback,
keyframe-safe history trimming and near-edge seeking remain separate policies.

The application continues to use one independent RTSP/TCP FFmpeg subprocess,
H.264 stream copy, fMP4 stdout, one ingestion reader and finite laboratory HTTP
responses. No MediaMTX browser delivery, transcoding or inference ingestion sharing
was introduced. B-frame composition timestamps remain untouched by this change.

## Response ownership and hard bounds

The global `busy` flag is removed. Each response reservation has a unique identity,
private lease owner, recovery generation, request cursor and immutable payload.
An already written response's finalization can overlap the next sequential pull.
Finalization removes only its own reservation and never changes lease ownership
or the current generation. Transport write failure also finishes only that
reservation; it no longer surrenders the viewer's lease.

| Resource | Enforced experimental bound |
|---|---|
| Retention | Unchanged: 12 seconds, 8 MiB, 120 fragments; whole-GOP eviction. |
| Outstanding response payloads | At most **two reservations globally**, including finishing responses and old generations. No response queue. |
| In-flight payload references | At most **4 MiB aggregate**, including initialization and fragments evicted from retention. |
| Duplicate pending request | Same lease/generation/kind/cursor is rejected with `request_in_progress`. |
| Connections | Existing eight handlers/backlog eight; 3-second inactivity timeout, 5-second absolute socket lifetime. |
| Media/init payload | Existing 4 MiB fragment limit, 1 MiB initialization limit. |
| Browser pending append | One fetched/awaited fragment, at most 4 MiB; serialized append/remove. |
| Browser history | Existing 8-second limit and random-access-aware eviction. |
| Browser operation | Existing 5-second fetch/read/append/open/play deadlines. |
| Request pressure | Retry the same operation for at most its 5-second request budget, without MSE reset or a new recovery attempt. |
| Recovery | Existing maximum **two** MediaSource recovery attempts per Start. |
| Actual Stop | Close acknowledgment within 2 seconds; if an initial claim is pending, first wait for its independently bounded 5-second operation. |
| Lease | Existing single viewer, 15-second idle expiry and 600-second absolute lifetime. Resync does not extend absolute lifetime. |
| Diagnostics | Constant counters and at most 12 entries in each error, request-event, recovery-action and recovery-outcome list. |
| Subprocess | Existing startup 20 seconds, post-start fragment watchdog 8 seconds, TERM wait 2 seconds, KILL wait 1 second, reader join 4 seconds. |

Two bounded response slots accommodate a finishing handler and its successor;
they are not unbounded buffering or a deeper viewer queue. If the shared byte or
slot budget is genuinely occupied, the client retries the same cursor under a
bounded deadline. Old-generation reservations continue consuming the global budget
until their own handlers finish; resync cannot reset accounting and bypass limits.

Retention plus in-flight payloads can reference at most 12 MiB of payload, before
initialization, parser allocations/copies, sockets and browser decoder surfaces.
This is not a claim of a 12 MiB whole-process memory budget. Python scheduling can
outlive a closed socket briefly; its reservations remain accounted until cleanup.

## API and recovery transitions

Media and close requests now include `X-MSE-Generation`. Lease tokens remain only
in the handshake/private request ownership, never in diagnostics or logs.

- `POST /api/open`: one viewer, initial generation zero, recent IDR cursor.
- `GET /api/init` and `/api/fragment?after=N`: authenticate lease and generation;
  return the generation on successful media responses, including 204.
- **`POST /api/resync`**: under the existing lease and one store lock, choose a new
  anchor and increment recovery generation. Retrying the immediately preceding
  resync generation returns the same result without incrementing again.
- `POST /api/close`: only the matching lease and generation can release ownership.
  An old close cannot release a newer generation or different viewer.

Normal transition:

```text
opening -> receiving/catching up -> playing
```

Recoverable expired cursor, network error, request timeout or excessive download
lag:

```text
playing -> recovering -> dispose old media objects
        -> atomic same-lease resync -> receive from recent IDR
        -> first presentation -> recovery success -> playing
```

A failed attempt can use the remaining recovery budget. There is no close/open
lease exchange during this transition. Stale response headers, aborted contexts
and stale callbacks cannot update the new media context. The maximum remains two
recovery attempts, not two per generation.

Structured errors include `viewer_in_use`, `request_in_progress`, `cursor_expired`,
`cursor_ahead`, `media_unavailable`, `stale_generation` and `lease_expired`, plus
request validation codes. Context includes endpoint, requested cursor, retained
first/last sequence, server recovery generation and server elapsed milliseconds.
Browser records add its own elapsed time and expected generation; native decode
failures retain the native error number. Arbitrary error text and credentials are
not copied into browser diagnostics.

`request_in_progress` causes a bounded same-request retry, not resynchronization.
`cursor_expired` causes same-lease resync. A second viewer, cursor ahead, invalid
request, unavailable media, stale-generation protocol failure or invalid lease is
explicit failure, not an indiscriminate 409 recovery loop. Native media/append
failures are also explicit. An expired absolute session is not silently renewed.

Actual Stop waits for close acknowledgment. If close races an already accepted
resync, Stop reconciles that same lease's generation once under the same total
2-second close deadline. On failure, ownership is retained locally and Start stays
blocked until an explicit Stop retry succeeds. Page-close cleanup remains best
effort, with lease expiry as its fallback.

An initial claim is allowed to resolve before Stop closes it, avoiding a leaked
lease from aborting a successful but not yet received claim. If the claim's network
outcome is unknowable and no token was received, the UI reports that uncertainty
and prevents immediate re-claim while the existing idle-expiry interval remains.
This does not establish successful cleanup of an unknown lease; an explicit Stop
retry after idle expiry is required. No other viewer's lease is stolen.

## Interruption measurements

Counters persist across MediaSource generations and reset only on a new explicit
Start. Presented/dropped counts are accumulated across native counter resets.

- **Startup delay:** explicit Start to first presentation callback; startup waiting
  is shown separately if no first callback has occurred.
- **Native stalls:** waiting-to-playing intervals during active playback. Deliberate
  rebuilding is counted as recovery, not a native stall.
- **Recovery attempts/outcomes/duration:** attempt start through first post-recovery
  presentation, failed attempt or cancellation. Outcome history is bounded.
- **Recovery blackout:** recovery start through resumed presentation, across failed
  attempts without double counting. Current and cumulative values are shown.
- **Maximum presentation interruption:** longest callback-to-callback interval,
  including across recovery generations; pending recovery also exposes its growing
  interruption. This includes the ordinary frame interval before recovery begins.
- **Final failure:** a separate duration. Recovery blackout stops accumulating when
  final failure is declared; final failure is not relabelled as recovery time.

Callback observations remain compositor-submission observations, not proof of
physical screen output. Without requestVideoFrameCallback, playing events provide
an explicitly weaker recovery timing proxy. Received media bitrate excludes HTTP
and network overhead. Live-edge distances remain media-timeline distances, not
camera/source-to-screen latency.

## Regression verification

Focused checks completed before complete ordinary QA discovery:

- **38 Python MSE tests passed**, including opt-in original-file in-memory remux.
- **21 JavaScript MSE tests passed**: seven append/history tests, eight session/close
  tests, six full player-script tests using deterministic fixtures.
- One-second GOP lag tests run through hundreds of IDRs; a deliberately slow cursor
  survives or expires according to rolling bounds rather than each IDR. A 2,000-
  fragment fixture verifies bounded storage and retained in-flight references.
- Tests cover open-to-first-fetch rollover, valid boundary crossing, truly expired
  and ahead cursors, actual HTTP handler finalization overlap, same-lease resync,
  idempotent lost-response retry, stale close/cleanup/callbacks, two-response/byte
  limits, delayed/failed close, Stop during claim, second-viewer rejection,
  connection admission/deadlines and subprocess TERM/KILL/reaping.
- The old immediate-IDR-eviction expectation was replaced because it encoded the
  defect. The new tests require modest lag to remain valid and old cursors to
  expire only after actual bounded-window eviction.
- Existing six-second GOP/B-frame MP4 and original-file coverage remains in place.

Complete ordinary QA regression results:

| Suite | Result |
|---|---|
| Inference-lab complete Python discovery | **97 tests: 88 passed, nine skipped**, zero failures. Eight hardware opt-ins and one original-file opt-in skipped. |
| Feed application complete Python suite | **53 passed**, zero failures in its existing installed image. |
| Feed application JavaScript | **14 passed**. |
| MSE JavaScript | **21 passed**. |

The first feed-suite attempt in the QA venv had 52 passing tests and one import
error because `waitress` is not installed there. Nothing was installed to hide it.
The entire feed suite then passed in its already-installed image, in a disposable
network-disabled, read-only container without device access or live-media mounts.
Publisher processes in those tests are mocks; no actual publisher or transcoder
was started. The container was removed automatically.

Real installed Chromium, finite original-file tests (no publisher, RTSP or Wi-Fi):

- Normal playback: 388 callbacks, two dropped frames, one native stall, no media
  errors, viewer released, fixture/browser cleanup completed.
- One injected `cursor_expired` in the test-only fixture: same-lease recovery
  succeeded once; 337 cumulative callbacks, five dropped frames, two native stalls,
  approximately **608.3 ms recovery blackout** and **616.4 ms maximum presentation
  interruption**. The structured error retained endpoint/cursor/range/generation.
  Viewer released and fixture/browser process groups/profile were cleaned up.

These short software-decoded headless observations validate functional paths, not
LAN smoothness, hardware decoding, memory stability or production readiness.
No live/manual Wi-Fi session or endurance test was started.

Fresh test logs, final source SHA-256 manifest and final structured browser result:
`.runtime-lab/evidence/mse-reliability-20261213T112249007819Z/`.
The directory was created exclusively; no prior evidence was overwritten.
`verification-final.json` records the final source hashes; the earlier manifest
is retained, along with the added cancellation-measurement regression log.

Commands used (repository root):

```sh
PYTHONPATH=inference-lab MSE_FILE_SMOKE=1 \
  .runtime-lab/venvs/coral-e1-py314/bin/python -B -m unittest discover \
  -s inference-lab/tests -p test_mse_poc.py
node inference-lab/tests/test_mse_append.cjs
node inference-lab/tests/test_mse_session.cjs
node inference-lab/tests/test_mse_player.cjs
PYTHONPATH=inference-lab INFERENCE_LAB_HARDWARE_TESTS=0 INFERENCE_LAB_RTSP_TESTS=0 \
  .runtime-lab/venvs/coral-e1-py314/bin/python -B -m unittest discover \
  -s inference-lab/tests -p 'test_*.py'
node mediamtx-test-feed/tests/test_upload_progress.js
node inference-lab/tests/mse_browser_smoke.cjs
MSE_SMOKE_RESYNC=1 node inference-lab/tests/mse_browser_smoke.cjs
```

Feed Python suite uses the existing image as documented in the feed README,
with `--pull=never --network none --read-only --cap-drop ALL`, a read-only checkout
and private `/tmp` tmpfs. No new dependencies or container images were fetched.

## Manual 600-second Wi-Fi retest — not executed

1. Preserve the first failure diagnostics. Use the existing simulated RTSP source
   already configured for `birds-720p30-gop30-20min.mp4`, Constrained Baseline,
   720p30/no B-frames/one-second GOP, publisher stream copy. Do not change publisher
   settings as part of this correction. If that source is unavailable, stop and
   arrange it separately; do not silently substitute/transcode footage.
2. Keep Bird-Lab on Ethernet, Windows laptop on domestic Wi-Fi, inference stopped,
   one visible browser tab and one viewer. Close the previous experiment first.
3. Run the isolated server in the foreground, replacing `BIRD_LAB_ETHERNET_IP` with
   the trusted LAN interface address:

   ```sh
   cd ~/WAMF-QA/WAMF-QA
   .runtime-lab/venvs/coral-e1-py314/bin/python -B \
     inference-lab/mse_preview.py --host BIRD_LAB_ETHERNET_IP --seconds 660
   ```

   This uses the existing default `rtsp://bird-lab:8555/birdtest`. For an already
   authorized different RTSP address, set `MSE_RTSP_SOURCE` server-side without
   placing credentials in URLs, screenshots, reports or shared shell history.
   The **660-second server deadline** provides setup/close margin for one
   **600-second browser Start**, within the existing 900-second CLI maximum. It
   does not increase retention, request or recovery limits. Browser and lease
   maximums remain 600 seconds; setup consumes part of the presentation interval.
4. Open `http://bird-lab:8091/` (or the Ethernet IP), reload to obtain the revised
   scripts, then press Start once. Expect `avc1.42C01F`, 1280×720 for this source;
   record the actual values. Leave the tab visible. Observe a moving-bird segment
   if available; static scenery cannot establish motion continuity.
5. Record snapshots around 30, 120, 300 and 570 seconds, plus any interruption:
   callback FPS/count, cumulative presented/dropped counts, media bytes/bitrate,
   native stalls/duration, buffer/edge distance, generation, recovery attempts and
   outcomes, recovery duration/blackout, maximum interruption, structured errors
   and request-pressure events. Preserve final diagnostics in a new evidence
   location; do not overwrite the original failure.
6. Read `/api/status` to record retained first/last sequence, fragment count,
   media bytes, eviction count, outstanding response count/in-flight bytes and
   owned remux PID. History should roll while remaining within all three ceilings.
   An IDR alone should not produce cursor expiry for a modestly delayed viewer.
7. Sample the preview Python and owned FFmpeg CPU/RSS using existing tools:

   ```sh
   ps -p PYTHON_PID,FFMPEG_PID -o pid,ppid,comm,pcpu,rss,nlwp
   ```

   Record normal Windows browser CPU/memory/GPU observations and browser version.
   Avoid full process arguments, which can reveal camera credentials. No new
   resource monitor or inference workload is required.
8. For the first retest, keep connectivity unchanged so the comparison is clear.
   If separately choosing a short interruption test, label its time/duration and
   keep it within the same finite session; a disruption exceeding retained history
   should produce explained recovery, not silent missing sequences. Do not expect
   playback below sustainable stream bandwidth or beyond the fixed recovery budget.
9. At the 600-second browser deadline expect acknowledged Stop/completion. If
   closing fails, preserve the error and press Stop to retry; do not open another
   viewer. The foreground server stops by its 660-second deadline, or Ctrl+C.
   Verify recorded Python/FFmpeg PIDs are absent and port 8091 no longer serves.
   Do not kill unrelated FFmpeg processes or change the publisher to clean up this
   preview. No experimental service is left running by this implementation task.

## Remaining limitations and scope

- Real domestic Wi-Fi behaviour and 600-second resource stability remain untested.
- Long-GOP startup still depends on fetching a decodable prefix. A fixed-rate
  source cannot support indefinitely insufficient viewer bandwidth without an
  approved source rendition/transcoding policy; neither is introduced here.
- Source loss, unsupported layouts, codec changes and oversized individual GOPs
  fail explicitly. No automatic FFmpeg restart, bitrate adaptation or hardware
  decoder requirement is added.
- Initial lease-claim response loss can leave ownership uncertain until idle
  expiry. It is explicit and does not trigger blind repeated claims.
- Browser native memory growth from earlier JPEG evidence is not resolved or
  disproved by these short MSE checks.
- Single trusted-LAN viewer only; no production authentication, remote access,
  overlays, shared inference ingestion or WebRTC.
- Hardware suites were deliberately not run. Coral evidence is preserved and no
  new inference-performance conclusion is claimed.

No deviations from the approved isolated correction scope. No production changes,
new media, live publisher changes, commits or pushes. No manual experiment was
started automatically.
