# S3D.2b.4 — Phase 1 minimal MSE proof of concept

13 December 2026. Isolated WAMF-QA experiment, ready for a short manual RTSP/Wi-Fi
test. MSE remains an experimental candidate, not Raven's selected production
technology. Existing JPEG preview and inference implementation are unchanged.

## 1. Outcome and evidence boundaries

Implemented laboratory-owned HTTP delivery of H.264 fragmented MP4 to a native
HTML video element through MediaSource/SourceBuffer. The executable entry point
uses RTSP/TCP and FFmpeg stream copy; there is no transcoder or MediaMTX browser
delivery path.

Verified with the original file, remuxed only into memory:

- Actual AVC configuration: **`avc1.640020`**, H.264 High profile, level 3.2.
- Native dimensions: **1280×720**. The original has declared 60 FPS and B-frames.
- Initialization segment: 811 bytes in the inspected remux.
- The bounded file check yielded 42 fragments over 8.3167 seconds of remuxed
  decode time, with verified IDR starts at 0 and 6 seconds.
- Signed composition offsets were accepted without rewriting fragment bytes.
- A real installed headless Chromium played the file-derived HTTP/MSE stream,
  produced video presentation callbacks, and reported no native media errors.

The existing feed application's read-only status reported both publishers stopped.
They were left stopped. **RTSP integration, normal GPU-enabled desktop playback,
Wi-Fi continuity, sustained bitrate, CPU/memory stability and true latency are
not established by the automated browser check.** No endurance claim follows.

No inference, Coral/CUDA session, publisher start, service restart, configuration
change, new dependency, new stored media, commit or push occurred. WAMF-DEV,
Kingfisher, original footage and previous reports/evidence were not modified.

## 2. Files added

All implementation/test/report files are new; no existing source was edited:

- `inference-lab/mse_preview.py`: finite foreground experiment entry point.
- `inference-lab/mse_poc/__init__.py`: isolated package; no inference imports.
- `inference-lab/mse_poc/mp4.py`: bounded incremental box parser, AVC initialization,
  fragment timing/sample validation and IDR identification.
- `inference-lab/mse_poc/server.py`: owned remux subprocess, bounded GOP store,
  single-viewer lease and finite-response HTTP server.
- `inference-lab/mse_poc/index.html`, `style.css`: experimental native-video page.
- `inference-lab/mse_poc/append.js`: serialized SourceBuffer operations.
- `inference-lab/mse_poc/player.js`: finite fetch/append loop, diagnostics/recovery.
- `inference-lab/tests/test_mse_poc.py`: parser/store/HTTP/process tests and opt-in
  original-file remux test.
- `inference-lab/tests/test_mse_append.cjs`: SourceBuffer sequencing/error tests.
- `inference-lab/tests/mse_browser_fixture.py`: finite in-memory original-file
  HTTP fixture, used only by the browser test, not by the RTSP entry point.
- `inference-lab/tests/mse_browser_smoke.cjs`: existing Chromium/CDP smoke check
  with owned process groups and temporary-profile cleanup.
- This separate report. Historical endurance reports remain unchanged.

## 3. Architecture and process ownership

```text
QA simulated camera (or future real RTSP camera)
  -> one owned FFmpeg subprocess: RTSP/TCP, video stream copy, fMP4 stdout
  -> one Python reader thread: incremental MP4 validation
  -> bounded shared current-GOP store
  -> finite HTTP initialization/fragment responses
  -> one browser fetch/append operation at a time
  -> MediaSource / SourceBuffer -> native video element
```

MediaMTX is exclusively the simulated camera. Its WebRTC, HLS and browser player
are not used. This experiment has its own RTSP connection and shares nothing
with inference ingestion. Combining those paths remains outside Phase 1.

The process is created once by the entry point, never by an HTTP request.
The reader drains stdout independently of viewer writes. stderr goes to DEVNULL:
raw FFmpeg messages can contain source credentials. Status and page responses
contain no source URL; HTTP request logging is disabled. Sources are server-side
only (`MSE_RTSP_SOURCE`, default `rtsp://bird-lab:8555/birdtest`), never supplied
by browser requests. As with ordinary FFmpeg invocation, another sufficiently
privileged local OS user can inspect subprocess argv; this is not credential
isolation from local administrators.

No Python inference modules or models are imported. The existing ordinary
GIL-enabled QA Python 3.14 environment is used; production HTTP deployment,
authentication and remote access are deliberately out of scope. Default binding
is loopback. LAN binding is explicit and remains trusted-LAN research access.

## 4. FFmpeg configuration

Inspected installed FFmpeg **6.1.1-3ubuntu5**, including `-h muxer=mp4`.
The installed muxer supports the selected options. Effective command, with the
server-side source represented as a placeholder rather than logged:

```sh
ffmpeg -nostdin -hide_banner -loglevel error \
  -rtsp_transport tcp -timeout 4000000 -i '<server-side RTSP source>' \
  -map 0:v:0 -an -sn -dn -c:v copy \
  -map_metadata -1 -map_chapters -1 \
  -movflags +empty_moov+default_base_moof+frag_keyframe+negative_cts_offsets+skip_trailer \
  -frag_duration 200000 -flush_packets 1 -f mp4 pipe:1
```

There is no FPS filter, resize, decoder/re-encoder or audio output. Duration
fragmentation targets approximately 200 ms; keyframes also cut fragments. A
fragment need not itself be independently decodable. Only a fragment whose first
sample is marked sync **and contains an IDR NAL** can begin a viewer window.

`empty_moov` emits initialization early; `default_base_moof` makes fragment
addressing relative to the movie fragment. `negative_cts_offsets` permits signed
composition offsets for reordered pictures. No wall-clock timestamp substitution,
SourceBuffer sequence mode or arbitrary per-frame timestamp rewriting is used.
Original MP4 absolute timestamps may be normalized by FFmpeg; this experiment
preserves the resulting DTS/PTS relationship, not original file timestamp origin.

The parser requires one AVC video track with SPS/PPS in avcC, and a supported
single-trun movie-fragment-relative layout. It parses size-prefixed boxes across
arbitrary pipe reads and emits only complete moof+mdat pairs. It validates track,
sample lengths, offsets, durations, signed CTS and contiguous output decode time.
Malformed, oversized, incomplete and unsupported layouts fail closed. It is a
small parser for the selected FFmpeg output, **not a general MP4 demuxer**.

Reference: [FFmpeg MOV/MP4 fragmentation documentation](https://www.ffmpeg.org/ffmpeg-formats.html),
[MSE ISO BMFF byte stream format](https://www.w3.org/TR/mse-byte-stream-format-isobmff/).

## 5. HTTP and browser policies

Endpoints:

| Endpoint | Behaviour |
|---|---|
| `GET /` | Experimental page; Start is explicit. |
| `GET /api/status` | Sanitized readiness, codec/dimensions, store size and owned remux PID. |
| `POST /api/open` | Claims the single viewer and returns codec/current IDR sequence. |
| `GET /api/init` | Initialization only; `video/mp4`. |
| `GET /api/fragment?after=N` | Next complete fragment, or 204 if none newer; `video/mp4`. |
| `POST /api/close` | Releases the caller's viewer lease. |

Media requests use a random in-memory lease token in `X-MSE-Viewer`, not URL
parameters. This is resource ownership, **not production authentication**.
Malformed methods/paths/queries/bodies are rejected. Cross-origin POSTs with an
Origin header are rejected. There is no CORS grant. Responses use no-store,
nosniff and an experiment-specific same-origin CSP allowing blob media URLs.

There are no per-viewer fragment queues and no long-running media response.
Responses carry explicit sequence, random-access and current server media-edge
headers. A slow socket retains only its selected finite response; ingestion
continues. The HTTP admission cap and socket deadlines bound abandoned writes.

The browser derives its codec string from actual avcC bytes, checks that exact
MIME configuration, then verifies playback through native video state/callbacks.
A capability query alone is not treated as success. SourceBuffer uses timestamped
`segments` mode. Append/remove operations await updateend, error/abort or deadline;
there is no append queue. HTTP chunks are never appended as presumed fragments.

The browser fetches the retained GOP from its IDR before joining the recent
decodable tail. It trims old history before later appends, only at an already
appended random-access point at least 500 ms behind the playhead. Removing inside
a GOP can also remove dependent pictures through the next random-access point;
the player deliberately avoids that operation. Falling more than two
seconds behind its buffered edge triggers a seek to approximately 350 ms behind
that edge. Repeated seeks within three seconds are explicit failure. Expired
windows and transient transport errors may rebuild MediaSource/lease, at most
twice per Start. Codec, native decode, quota and append errors stop explicitly.
Source loss/discontinuity requires a deliberate server restart; there is no
hidden FFmpeg restart loop or transcoding fallback.

Stop/page close aborts requests, cancels presentation callbacks and append waits,
removes video listeners, releases the lease, clears video src and revokes the
object URL. Failed close notification is covered by lease expiry. Start resets
diagnostics; no per-frame history is accumulated.

## 6. Experimental resource limits

These are experiment settings, not approved Raven defaults or whole-process
memory budgets. Copies, decoder surfaces, browser internals and kernel buffers
are additional bounded/implementation-managed allocations requiring measurement.

| Resource | Limit and rationale |
|---|---|
| Initialization | 1 MiB, comfortably above the observed 811 bytes. |
| MP4 box / complete fragment | 4 MiB each; oversized or zero-length boxes rejected. Pipe reads ≤64 KiB. |
| Shared server media | 8 MiB, 120 fragments, 12 seconds, whichever first. Enough for the observed six-second GOP with margin. |
| Random access | Retain only the latest IDR-started GOP. On a new IDR, discard the preceding GOP. An over-limit GOP fails rather than retaining unusable dependent frames. |
| Viewer | One active lease; one media response in flight. A second viewer receives 409. |
| HTTP | Eight active handlers, listen backlog eight; 3-second socket inactivity timeout and 5-second absolute accepted-connection lifetime. Shutdown closes active sockets. |
| Lease | 15 seconds idle; 600 seconds absolute. Timed-out old responses cannot grow a viewer queue. |
| Browser pending data | One fetched/awaited fragment, ≤4 MiB; init ≤1 MiB. Declared and actual response lengths validated. |
| Browser retained media | Fail above 8 seconds buffered duration. Once history exceeds 3.5 seconds, remove to the latest known random-access point at least 500 ms behind playhead. Six-second GOPs therefore retain more than 3.5 seconds between safe cuts. Browser may retain decoder references internally. |
| Browser operations | Fetch/body read, MediaSource opening, SourceBuffer operation and play start: 5-second deadlines. |
| Experiment | Foreground server defaults to 600 seconds, CLI maximum 900. Browser Start lifetime is 600 seconds including recoveries. |
| FFmpeg | RTSP timeout 4 seconds; complete-fragment watchdog 8 seconds; startup readiness deadline 20 seconds. |
| Cleanup | Owned process group TERM, wait ≤2 seconds; KILL, wait ≤1 second; reader join ≤4 seconds. Failure is explicit. |
| Diagnostics | 1 Hz display; constant-size counters, max 12 error/recovery messages, one callback outstanding. |

SourceBuffer trimming and short automated playback do not establish leak-free
browser native memory. No CPU/memory-stability conclusion is made.

Multiple viewers would need independent bounded cursors/leases, admission/resource
budgets, shared immutable fragment ownership and a retention policy that permits
joining without allowing slow clients to pin old GOPs. Socket and browser bounds
must remain per viewer as well as aggregate. This is not implemented here.

## 7. Automated verification

Commands from repository root:

```sh
PYTHONPATH=inference-lab MSE_FILE_SMOKE=1 \
  .runtime-lab/venvs/coral-e1-py314/bin/python -B -m unittest discover \
  -s inference-lab/tests -p test_mse_poc.py -v
node inference-lab/tests/test_mse_append.cjs
PYTHONPATH=inference-lab \
  .runtime-lab/venvs/coral-e1-py314/bin/python -B -m unittest discover \
  -s inference-lab/tests -p 'test_*.py'
node inference-lab/tests/mse_browser_smoke.cjs
```

- **29 focused Python tests passed**, including opt-in read-only original-file
  remux. Tests cover split/malformed/extended boxes, avcC, signed CTS, invalid
  offsets, sync/IDR distinction, timestamp jumps, resource limits, leases, slow
  viewers, broken sockets, sanitized startup failure, startup deadlines and real
  process TERM/KILL/reaping. Their subprocesses do not run inference.
- **Seven JavaScript tests passed** using Node's built-in runner: append/remove
  sequencing, size limits, asynchronous failure, quota exception, cancellation
  missing-updateend timeout and random-access-aware history eviction.
- **Full Python discovery: 88 tests, 79 passed, nine skipped, zero failures.**
  Eight are existing hardware opt-ins; one is the new original-file opt-in.
- JavaScript syntax checks passed for the browser code and smoke harness.
- Real browser smoke on the final implementation: exact codec/dimensions verified,
  native playback and presentation callbacks observed across a six-second GOP
  boundary, history eviction verified, zero media/JS errors,
  explicit Stop released the viewer and removed video src. Browser/fixture process
  groups were terminated/reaped and the unique temporary browser profile removed.

The smoke uses the already installed headless Chromium with `--disable-gpu` and
Node CDP; no browser/test package was installed. Its file fixture keeps remuxed
bytes in memory and paces complete fragments into the current-GOP store. It is
deliberately distinct from RTSP/Wi-Fi validation. Repeated smoke checks exposed a
harness readiness race: it could click Start before the deferred script installed
its handler. Timeout diagnostics showed an untouched stopped player. The check
now waits for the actual handler; the fixture is also paced to leave future frames
after joining its tail. The final smoke recorded **388 presentation callbacks,
two dropped frames and one stall event**, at media time 7.325 seconds with about
2.0 seconds retained in SourceBuffer and 2,215,463 received media bytes. These
short startup observations are **not** a steady frame-rate/drop-rate, bandwidth,
latency or smoothness benchmark. The stall remains a measured observation for
manual comparison, not a claimed network diagnosis.

Local sockets are blocked inside the execution sandbox. The real browser smoke
was explicitly approved outside that sandbox. Existing publishers stayed stopped.

## 8. Short manual Windows Wi-Fi test

1. In the existing test-feed UI at `http://bird-lab:8080`, select the unchanged
   `birdtest.mp4` for `birdtest`, choose Loop, and Start. Confirm **Stream copy**.
   This is a manual prerequisite; implementation did not start a publisher.
   Leave inference stopped and do not start Coral/CUDA.
2. On Bird-Lab, from `~/WAMF-QA/WAMF-QA`, run the separate preview in the foreground.
   For initial loopback inspection:

   ```sh
   .runtime-lab/venvs/coral-e1-py314/bin/python -B \
     inference-lab/mse_preview.py --seconds 180
   ```

   For the Wi-Fi laptop, replace `BIRD_LAB_ETHERNET_IP` below with Bird-Lab's
   trusted LAN Ethernet address. This explicitly binds only that interface; do
   not add firewall forwarding or expose this research server to the Internet.

   ```sh
   .runtime-lab/venvs/coral-e1-py314/bin/python -B \
     inference-lab/mse_preview.py --host BIRD_LAB_ETHERNET_IP --seconds 180
   ```

3. Wait for the ready message. On the Windows Wi-Fi laptop open
   **`http://bird-lab:8091/`**, or `http://BIRD_LAB_ETHERNET_IP:8091/` if name
   resolution differs. Press **Start preview** in one visible tab. Do not run the
   localhost smoke simultaneously: the experiment permits one viewer.
4. Observe about 60–120 seconds after initial catch-up. Record codec, dimensions,
   visual continuity, callback FPS, cumulative presented/dropped counters,
   media bytes/bitrate, stalls/duration, buffered duration, edge distances,
   errors and recoveries. Inspect a moving-bird section where practical.
5. For server resources, read `http://bird-lab:8091/api/status` for the owned FFmpeg
   PID. Record the preview Python PID separately, then sample both with existing
   tools, without printing full process arguments or camera credentials:

   ```sh
   ps -p PYTHON_PID,FFMPEG_PID -o pid,ppid,comm,pcpu,rss,nlwp
   ```

   Windows Task Manager and Chromium/Edge browser Task Manager can record browser
   CPU/memory/GPU use. Record browser version, video hardware decode status if
   available, foreground/background state, and before/after resource values.
   This short observation is not endurance validation.
6. If desired, briefly disconnect/reconnect the laptop Wi-Fi once and observe
   bounded recovery or an explicit failure. Press Stop/Start if recovery exhausts
   its two attempts. Do not change camera/publisher settings to mask failures.
7. Press **Stop preview**, then follow server cleanup below.

The diagnostics' received bitrate counts fMP4 media response-body bytes, excluding
init (shown separately), HTTP headers, TCP retransmissions and unrelated traffic.
It is a one-second estimate and may be bursty. Network tools are needed for true
on-wire traffic. Compare its steady values with the approximately **29.6 Mbit/s
JPEG image payload** baseline, not with a falsely equivalent wire-rate figure.

`requestVideoFrameCallback` observes frames submitted for composition; callback
FPS can differ from screen refresh and from actual picture continuity. Dropped
counts are browser-provided. Neither proves physical screen presentation.
[Callback semantics](https://developer.mozilla.org/en-US/docs/Web/API/HTMLVideoElement/requestVideoFrameCallback).

Buffered-edge distance and server-remux-edge distance are **not source-to-screen
latency**. They omit camera capture, upstream buffering and potentially source
clock offsets. True latency requires a separately established source reference.

## 9. Stop and verify cleanup

Browser Stop releases its lease and media objects. It does not terminate the
server's shared remuxer. In the foreground server terminal press Ctrl+C, or let
the short `--seconds` deadline expire. SIGTERM also performs owned cleanup.
Expect `MSE experiment stopped; owned FFmpeg reaped` and command exit.

Before stopping, note Python/FFmpeg PIDs; afterward:

```sh
ps -p PYTHON_PID,FFMPEG_PID -o pid,ppid,comm
curl --max-time 2 http://BIRD_LAB_ETHERNET_IP:8091/api/status
```

Both process entries should be absent and the endpoint should no longer connect.
Do not kill every FFmpeg process on the host. Stop the test-feed publisher through
its existing UI only if it was started for this manual test; do not disturb other
workloads. Port 8090 and the existing JPEG laboratory remain independent.

## 10. Limitations and next decisions

- RTSP startup and domestic Wi-Fi behaviour still require the manual test.
- Six-second source GOPs constrain join/recovery. A slow viewer may lose its
  window at the next IDR and must reopen; repeated inability to catch up fails.
- FFmpeg can normalize input discontinuities. The parser detects discontinuous
  **output** decode time, not every possible source clock reset.
- Only this FFmpeg AVC layout is supported. Camera codec/profile/parameter-set
  changes, other MP4 layouts and additional tracks fail rather than silently adapt.
- No source keyframe requests, adaptive bitrate, transcoding, mobile compatibility
  claim, overlay synchronization, inference isolation measurement, production
  authorization, reverse-proxy deployment or multiple-viewer support is provided.
- The original-file browser smoke is short, software-decoded and has no live
  camera timing reference. Existing Chromium native-memory growth is unresolved.
- Physical-camera interoperability, GPU decoding, restricted-bandwidth behaviour
  and long-run memory remain open. WebRTC remains an alternative.

## 11. Scope deviations

No implementation expansion beyond the approved isolated proof of concept.
Live RTSP/browser testing was not substituted with a publisher configuration
change: the stopped publishers were preserved, and an explicitly labelled
in-memory original-file remux supplied focused parser/browser verification.
No experimental server, remuxer or browser is left running.
