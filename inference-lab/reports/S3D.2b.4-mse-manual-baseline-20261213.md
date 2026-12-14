# S3D.2b.4 — Preserved manual MSE Wi-Fi baseline

Test date: 13 December 2026. This new record preserves the user's supplied results
from the corrected isolated MSE experiment. Earlier failed tests, automated smoke
checks, implementation reports and evidence remain unchanged.

## Provenance and interpretation

**The observations below were supplied manually by the user**, including
transcriptions of browser diagnostic snapshots, visual observations and a terminal
message. They are not newly collected automatic telemetry. No original JSON log,
screenshots, packet capture, resource samples or process/port audit was supplied.
No missing telemetry has been reconstructed or invented.

The reported run supports accepting this MSE implementation as a **successful
600-second, single-viewer, inference-stopped domestic Wi-Fi preview baseline**.
It does not select Raven's final architecture or establish the unverified
properties listed below.

Structured transcription:
`.runtime-lab/evidence/mse-manual-baseline-20261213/manual-observations.json`.
The same exclusively created directory contains `source-sha256.json` and
`preservation-time-mse-source.tar`. Those identify/preserve the current working
MSE source at preservation time; they are not an independently captured identity
of the binary/source used during the manual run. No implementation was modified.

## Reported conditions

- Bird-Lab Ethernet; Windows laptop on ordinary domestic Wi-Fi.
- Chrome; one visible tab, one viewer; inference stopped.
- `birds-720p30-gop30-20min.mp4`: H.264 Constrained Baseline, 1280×720, 30 FPS,
  no B-frames, verified one-second GOP as supplied by the user.
- Existing MediaMTX publisher in stream-copy mode. MediaMTX acted only as the
  simulated RTSP camera, not as the browser delivery service.
- Laboratory MSE server lifetime 660 seconds; browser session lifetime 600 seconds.
- No deliberate network interruptions.

## Transcribed checkpoints

| Metric | 43.8 s | 178.8 s | 247.8 s | 417.8 s | Final |
|---|---:|---:|---:|---:|---:|
| Presentation callbacks | 1285 | 5332 | 7402 | 12502 | 17970 |
| Presented frames | 1286 | 5333 | 7403 | 12503 | 17971 |
| Dropped frames | 100 | 472 | 472 | 472 | 472 |
| Presentation FPS | 30.02 | 30.00 | 30.01 | 30.01 | N/A after disposal |
| Media bytes | 11246874 | 45513789 | 63059900 | 106993451 | 153464679 |
| Estimated media Mbit/s | 2.03 | 2.15 | 1.99 | 2.02 | N/A after disposal |
| Maximum callback gap, ms | 66.63 | 83.30 | 83.30 | 83.30 | 83.30 |
| Maximum presentation interruption, ms | 55.2 | 84.5 | 84.5 | 84.5 | 84.5 |
| Live-edge distance, ms | 918 | 918 | 918 | 918 | N/A after disposal |
| Buffered duration, s | 2.6 | 2.6 | 2.6 | 1.6 | 0 after disposal |
| Recovery attempts | 0 | 0 | 0 | 0 | 0 |
| Media errors | 0 | 0 | 0 | 0 | 0 |
| Request-pressure retries | 0 | 0 | 0 | 0 | 0 |

Checkpoint times are the supplied approximate labels. The final elapsed value
below is the supplied diagnostic value, not an independently timed duration.
Instantaneous FPS, bitrate and edge distance after disposal are not interpreted
as operational playback values. Zero final buffering is expected after disposal.

Additional supplied final values:

| Field | Value |
|---|---|
| Connection | `completed deadline` |
| Elapsed | 600038.2 ms |
| Startup delay | 924.1 ms |
| Codec | `avc1.42C01F` |
| Initialization bytes | 791 |
| Native stalls | One, zero recorded duration |
| Recovery generation / blackout | Zero / zero |
| Pending append bytes | Zero |
| Session deadline event | 600036.9 ms |
| Terminal message | `MSE experiment stopped; owned FFmpeg reaped` |

The terminal message is **reported evidence of the cleanup path**, not independent
verification that the process tree and listening ports were absent afterward.
A stall count with zero recorded duration does not prove no transient waiting
condition occurred, nor does it establish a substantive playback stall.

## Visual observations and dropped frames

The user observed smooth pigeon movement, natural bird arrivals and departures,
multiple great tits moving without visible stuttering, and playback comparable
to watching the original video in VLC.

The pigeon remained present from the 178.8-second checkpoint through the
247.8-second checkpoint. The reported drop counter remained 472 during that
interval. This is evidence against casually attributing all reported drops to
that bird's presence. **The cause of the 472 drops is unknown.** No scene-complexity,
network, browser, decoder or instrumentation explanation has been established.

The counter increased by 372 between the first and second snapshots, then did
not increase in the supplied later snapshots. Sparse checkpoints cannot locate
the individual drops in time. Callback/presented counters and native dropped-frame
counters measure different browser observations; they are not silently combined
into a reconstructed source-frame-loss series.

## Derived result and limits

Average received media payload bitrate, calculated from the supplied totals:

```text
153464679 × 8 / 600.0382 / 1000000 = 2.0460654538 Mbit/s
```

Thus approximately **2.05 Mbit/s**, excluding initialization (reported separately),
HTTP/TCP overhead, retransmissions, link-layer traffic and unrelated UI traffic.
No total-network-bandwidth result is claimed. The reported 918 ms live-edge
distance is not source-to-screen latency. Presentation callbacks observe browser
composition activity, not independently measured physical screen output.

The following remain unverified:

- Cause of the 472 reported dropped frames.
- Sustained CPU and memory stability.
- Independent process and port cleanup verification.
- Physical screen presentation timing and actual source-to-screen latency.
- Total network bandwidth including protocol overhead.
- Concurrent inference performance, multiple viewers and longer-duration reliability.

The working MSE implementation is preserved as the control for subsequent
experiments. No new playback, inference, publisher, endurance or cleanup test was
run while creating this record.
