# S3D.2b.4 — Read-only source-path and repeated-pigeon investigation

13 December 2026. No service, publisher, configuration, implementation or original
evidence was changed. No RTSP viewer was opened by this investigation. Existing files were inspected,
historical/runtime state was read, and new analysis artifacts were preserved.

## Conclusion

The latest manual go2rtc run genuinely consumed the continuously published
`rtsp://bird-lab:8555/birdtest` stream. No file-playback fallback, test-fixture
substitution or harness-triggered publisher restart was found.

**The two recent manual starts both contain a pigeon, but match different positions
in the existing source file:** the successful SSH run starts at approximately
**18:02**, and the direct LAN run at **14:01**. Their early received-byte sequences
uniquely match those source positions. Offline reference frames show the pigeon
feeding in the same fixed scene, with different head/seed arrangements. A pigeon
appearing at each start is therefore compatible with continuous live publishing;
it does not establish a rewind to one fixed frame or source position.

This is strong source-phase evidence, not a captured screen recording or a direct
decoded-frame identifier from the browser. An assertion that entire opening action
sequences are identical cannot be tested from the available browser records alone.
The user's observation of repeated pigeon presence is consistent with the two
recent source-frame references below.

## State when inspected

The first process/connection inspection was at approximately **16:07:47 UTC**.
The LAN run `go2rtc-v1.10.0-wte1c2aq` had already ended at the operator's Stop:

- Accepted Start: 16:05:24.412900 UTC.
- Browser duration: **118550.8 ms**, reason `operator_stop`, not a completed 600 s.
- MediaMTX reader opened 16:05:24.459141 and closed 16:07:22.973664 UTC.
- Its go2rtc process/HTTP listeners were gone by inspection; saved cleanup passed.
- The camera publisher and MediaMTX remained running.

Consequently no claim is made to have inspected a still-running go2rtc process or
queried its live management API. The actual saved runtime files were read and
cross-checked against recorded per-PID sockets, browser export and independent
MediaMTX logs/API state—not inferred solely from current source code/docs.

## Actual saved runtime configuration and media path

The latest run's **`go2rtc.yaml`** contains:

```yaml
app:
  modules: [api, ws, rtsp, mp4]
api:
  listen: 192.168.1.98:11984
  username: qa
  password: "[REDACTED]"
  local_auth: true
  static_dir: /home/ian/WAMF-QA/WAMF-QA/.runtime-lab/go2rtc-v1.10.0-wte1c2aq/public
  allow_paths: [/, /api/ws]
rtsp:
  listen: ""
streams:
  qa_preview: rtsp://bird-lab:8555/birdtest#media=video#backchannel=0
```

The runtime binary identity is v1.10.0/e220416, ELF SHA-256
`8f62906778a00f4ea99d596f840f214ff413a8d7533d570ee978499e09fc0f5a`.
No FFmpeg/file/exec source module is enabled. The browser export names
`ws://192.168.1.98:11984/api/ws?src=qa_preview`; it is native MSE, not a JPEG loop,
MediaMTX browser player or a direct MP4-file URL. Public files are only the observer,
metrics/player scripts, HTML, run metadata and licence; there is no MP4 asset there.

Recorded data path:

```text
Windows browser 192.168.1.58
 -> HTTP/WS 192.168.1.98:11984, src=qa_preview
 -> go2rtc PID 1802159, native RTSP/depay/fMP4 mux
 -> TCP 127.0.0.1:36796 -> 127.0.1.1:8555
 -> Docker host-port mapping 8555 -> MediaMTX container port 8554
 -> live path birdtest
 -> publishing RTSP session 7b49eb75-ec54-401a-83e1-3ce79b6c51d7
 -> test-feed container 172.20.0.3:43208, FFmpeg publisher
 -> /videos/birds-720p30-gop30-20min.mp4
```

`bird-lab` resolves on Bird-Lab to **127.0.1.1**. Runtime Docker mappings—not an
assumed port convention—confirm host 8555 maps to MediaMTX 8554. MediaMTX logs
identify reader session `a093a820` reading **birdtest**, H.264 over TCP, during the
LAN session. Twenty-four active resource samples attribute the camera connection
to PID 1802159; recorded API peer addresses are the actual Windows laptop,
192.168.1.58. No camera duplicate or unexpected go2rtc subprocess is recorded.

## The hardcoded pathname: its actual role

**A hardcoded filename does exist** in `go2rtc_eval/harness.py` preflight: it scans
`/proc` for an existing FFmpeg process whose arguments contain
`/videos/birds-720p30-gop30-20min.mp4`, then verifies `-c:v copy` and requires one
matching publisher. This is a validation check, not the go2rtc input or a command
that starts publishing. Runtime `preflight.json` identifies PID **1679055**.

The harness launch is `systemd-run ... <private go2rtc binary> --config <run/go2rtc.yaml>`.
It does not call Publisher.start(), the feed's Start API, Docker Compose or a new
FFmpeg publisher. Stop/cleanup targets its own generated unit and owned process,
not the existing publisher. Source is the RTSP URL in the actual YAML above.

At a later read-only host check, **16:26:30 UTC**, publisher PID 1679055 and its
10:51:24 start time were still unchanged. MediaMTX logs also show later direct
RTSP/UDP readers from the Windows laptop beginning around 16:24–16:26. These are
separate from the already stopped go2rtc session and were not started by this
investigation; their application identity was not established. They do not indicate
an alternative publisher or a publisher restart.

The separate **custom-MSE file fixture** genuinely has a hardcoded
`/home/ian/frigate-test-videos/birdtest.mp4` input. It is deliberately invoked only
by `mse_browser_smoke.cjs`, uses a 14-second original-file sample and a finite
25-second fixture server, and explicitly is not RTSP evidence. Neither the manual
go2rtc entrypoint nor the go2rtc smoke runner invokes that fixture. The latter
starts the same go2rtc harness with `--smoke-seconds 18`; it changes duration and
metadata, not source. All **15 preserved go2rtc runtime configurations** have the
same `qa_preview` RTSP source. No fixture has carried into manual LAN mode.

## Independent publisher identity and current progress

| Runtime fact | Observed value |
|---|---|
| Host PID / parent | **1679055 / 720976**, parent is the existing test-feed Python app |
| Process start | **10:51:24 UTC**, unchanged through the investigation |
| Container PID / start ticks | **34906 / 23550934**, stable across samples |
| Actual input fd | fd 3, `/videos/birds-720p30-gop30-20min.mp4` |
| Host bind-mounted file | `/home/ian/frigate-test-videos/birds-720p30-gop30-20min.mp4` |
| Input inode | **5767280**, matching the host file |
| File length/profile | 1200 s, 36000 frames, H.264 Constrained Baseline 720p30, no B-frames |

Actual publisher arguments:

```text
ffmpeg -hide_banner -loglevel warning -nostdin -re -stream_loop -1
  -i /videos/birds-720p30-gop30-20min.mp4 -map 0:v:0 -an -c:v copy
  -f rtsp -rtsp_transport tcp rtsp://mediamtx:8554/birdtest
```

The file is supposed to loop every 20 minutes independently of viewers. That is
different from restarting it on a browser connection. There is no input seek
argument. The stable PID/start time, persistent publishing session and advancing
file read head contradict a harness-created replacement publisher.

At **16:13:22.139803 UTC**, fd 3 was at byte **30641602**, within the source packet
at PTS approximately **118.0 s** of the current loop. At **16:13:27.318491**, it was
at **31916208**, within the packet at **123.0 s**. These are timestamped input
read-head observations, not exact emitted/presented-frame positions: FFmpeg buffers
input. File offsets were mapped with offline FFprobe packet metadata.

During both observations, **MediaMTX had zero readers**. Its inbound byte count
increased by **1294670 bytes** over **5.179 s**, with the same source-session ID and
ready-since time. Publishing therefore advances with no go2rtc session running.
The process can loop while retaining the same PID, as `-stream_loop -1` requires.

## MediaMTX actual path state: no reader-triggered replay

Read-only GETs of the current MediaMTX API establish:

- Path `birdtest` is online/ready since **10:51:24.506730 UTC**.
- Source type is **rtspSession**, state **publish**, from the test-feed container;
  source connection/session creation is also 10:51:24.
- Actual path configuration: `source: publisher`, `sourceOnDemand: false`.
- `runOnInit`, `runOnDemand`, `runOnRead` and corresponding restart hooks are empty.
- `alwaysAvailable: false`, `alwaysAvailableFile: ""`, recording disabled and no
  redirect or configured RTSP range start.
- There is one active publishing session and no alternate active publisher.

The historical log contains one publisher-established event at 10:51:24 and later
reader arrivals/departures. The same live publishing session is still present after
the reader exits. This is a broadcast of the independently advancing FFmpeg output,
not MediaMTX starting a file per viewer.

The pinned go2rtc RTSP **Play()** issues PLAY without a rewind Range header.
The `npt=0.000-` string elsewhere in that client file belongs to **Record()**, the
publishing operation, and is not this ingestion request. The configured source has
no keyframe-replay/resetup option. Waiting for the next usable IDR is normal joining
behaviour; the file's IDR spacing is one second, not a whole-file replay.

## Source-phase cross-check: the starts differ

The raw browser traces preserve cumulative received media bytes. The source MP4
provides packet sizes; the pinned native mux provides deterministic framing:

```text
predicted media bytes = sum(source AVC packet sizes)
                     + 108 bytes per moof/mdat sample
                     + 40 bytes SPS/PPS per IDR
```

The 40 bytes are independently derived from 28-byte SPS plus 4-byte PPS, each with
a four-byte NAL length. The 108-byte framing follows the zero-CTS fragment writer.
Early untrimmed buffered durations constrain received access-unit counts, allowing
a few in-flight append frames. Searching every one of the file's **1200 IDRs**
produces exactly **one** matching source-start candidate for each run, with exact
byte agreement across 13–14 early samples, not just one bitrate value:

| Actual manual run | Unique first-source-PTS match | Early prefixes matched |
|---|---:|---:|
| Interrupted SSH `ju9pymdl` | **331 s / 5:31** | 13 |
| Completed SSH `fddttbr6` | **1082 s / 18:02** | 14 |
| LAN `wte1c2aq` | **841 s / 14:01** | 13 |

This is high-confidence **byte-size sequence identification**, not a hash comparison
of captured browser payloads. The model, measured prefix counts and all matches are
preserved in `source-start-size-fingerprints.json`. Clock-based phase estimates also
agree, but are not needed as the sole source-position evidence.

Offline diagnostic stills decoded from the unchanged file show:

- 5:31: the feeder is empty in that first reference frame.
- 18:02: a pigeon feeding with its head lowered into the tray.
- 14:01: a pigeon at the same side of the tray with a different head position and
  seed arrangement. The pictures differ; both contain the pigeon the user reports.

These are **reference-file frames at the inferred join positions**, not screenshots
captured during the browser sessions. They were generated only for this read-only
analysis, using file-only decoding; no RTSP stream or publisher was created.

[LAN reference frame, 14:01](../../.runtime-lab/evidence/go2rtc-source-path-review-pshzjcs1/source-frame-841s.png)
and [SSH reference frame, 18:02](../../.runtime-lab/evidence/go2rtc-source-path-review-pshzjcs1/source-frame-1082s.png).

The browser's media clock starting near zero on every session is expected: a new
MP4 consumer initializes its own decode accumulator at zero. That clock is not the
original file position. Frame identity/capture time cannot be inferred from it.

## Previous custom MSE and go2rtc evidence

Go2rtc's manual runs are independently corroborated as live RTSP consumption of the
same configured camera path and reference file, including the phase identification
above. Its file source is the *camera publisher's* file, not a browser fixture.

The real custom-MSE entrypoint `mse_preview.py` also uses
`rtsp://bird-lab:8555/birdtest` by default, via FFmpeg stream-copy ingestion. Its
separate `MSE_RTSP_SOURCE` environment override was not captured for the manually
reported successful baseline, so this review cannot retrospectively attest the
entire original command/environment. The user's preserved conditions specify the
same camera-like source. The camera log has a **663.564 s birdtest reader from
11:26:37**, consistent with the documented 660 s server plus initialization, but
that historical reader alone does not identify the originating process.

There is no evidence that the custom-MSE manual baseline accidentally used its
14-second original-file fixture; a 600-second 30 FPS Constrained Baseline observation
also differs from that short original 60 FPS/B-frame compatibility fixture. Earlier
original-footage compatibility tests deliberately used different media and must not
be described as the same 720p30 camera-like test. Original file tests and live RTSP
tests remain distinct evidence categories.

The suspicion of fixture/replay substitution **does not invalidate the live-RTSP
throughput/playback evidence** established here. Comparison limits still apply:
different source phases, stream delivery protocols, player policies, foreground
visibility and missing source-to-screen timing prevent a matched frame-by-frame
or causal performance comparison.

One newly relevant confounder: the completed SSH run starts at source 1082 s and
therefore crosses the natural 1200 s file loop about 118 media seconds later. Its
longest recorded 699.9 ms callback gap emerges around browser elapsed 122 s, with
native waiting increasing nearby. This is **temporal correlation, not proof that
looping caused the interruption**, but should be checked before attributing it to
SSH. The stopped LAN run spans roughly source 841–959 s and does not cross that
boundary. A future LAN result without a loop cannot isolate SSH causation by itself.

## Preservation and remaining limits

New evidence: **`.runtime-lab/evidence/go2rtc-source-path-review-pshzjcs1/`**.
It contains redacted runtime configuration/path trace, all 15 source configurations,
original evidence hashes, MediaMTX runtime config/session/log extracts, paired live
publisher snapshots, file-offset analysis, source-start size fingerprints and three
private offline reference stills. Input video and existing run artifacts are unchanged.

No currently running go2rtc reader was available to capture at request time; no new
one was started. There are no contemporaneous first-screen images, raw browser
payload hashes or live RTP source timestamps. Exact identical opening action
sequences cannot be established visually from metrics alone. No claim is made that
the mere presence of a pigeon identifies a unique instant in this fixed scene.

The user has indicated willingness to proceed after the starts differ. The evidence
supports different starts; the existing LAN harness may be used for a fresh manual
run without altering the source or publisher. Record its fresh evidence directory,
keep the video tab visible, and account for natural loop crossings when interpreting
the result. This investigation stops here; no test or service was started for that
next run.
