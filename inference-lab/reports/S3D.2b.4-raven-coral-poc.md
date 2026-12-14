# S3D.2b.4 — go2rtc and Coral proof of concept

Implemented and smoke validated on 13 December 2026. This is a temporary,
trusted-LAN QA proof of concept. The accepted standalone live-view evaluation
and its evidence are preserved; no further streaming optimisation was performed.

## Integration and files

The foreground launcher starts the existing verified go2rtc v1.10.0 binary,
then starts the existing Coral inference worker and FFmpeg decoder automatically:

```text
Existing MediaMTX simulated camera: rtsp://bird-lab:8555/birdtest
    -> go2rtc qa_preview (preloaded video; one maintained upstream connection)
        -> rtsp://127.0.0.1:18554/qa_preview -> existing FFmpeg RGB decoder
            -> existing latest-frame scheduling -> existing Coral detector
        -> optional native MSE/fMP4 WebSocket live view
```

The existing publisher remains independently owned and running. No publisher
configuration, source media, production repository or custom MSE implementation
was changed. Video restreaming and MSE delivery use compressed stream copy;
FFmpeg decodes for inference only.

Files added:

- `inference-lab/raven-coral.sh` and `raven_coral.py`: foreground entry points.
- `inference-lab/go2rtc_eval/coral_poc.py`: small integrated supervisor, status
  page, optional upstream player page and explicit diagnostic snapshot endpoint.
- `inference-lab/tests/test_coral_poc.py`: opt-in JPEG suppression and integrated
  configuration contracts, without hardware.
- `inference-lab/tests/raven_coral_smoke.cjs`: explicitly opted-in, finite real
  Coral/RTSP/browser integration smoke test.
- This report.

Files modified:

- `inference-lab/go2rtc_eval/harness.py`: remove Basic login/password generation
  and login instructions; small supervisor hooks for integration; optional
  loopback restream/preload configuration; cleanup includes the restream port.
- `inference-lab/lab/live.py`: optional `jpeg_preview=False`. Existing callers
  retain their original default behaviour. The integrated path runs neither the
  JPEG preview encoder thread nor per-inference JPEG encoding. One latest
  processed RGB frame supports JPEG encoding on explicit snapshot request.
- `inference-lab/tests/test_go2rtc_eval.py` and `go2rtc_browser_smoke.cjs`:
  updated configuration/no-login expectations and browser test setup.

The model, delegate, preprocessing, worker protocol, thresholds and scheduling
remain those of the existing laboratory: MobileDet COCO, 320×320 uint8 input,
full frame, threshold 0.5 and target 5 inference FPS. This is object detection,
including the COCO `bird` class, without species classification or CUDA changes.
The simple page polls current results and shows up to 20 recent positive results.
Live overlays, event clips and automatic event snapshot storage are not implemented.

## Login removal and limits

No username/password is generated, stored or requested for new QA sessions.
Production WAMF authentication is untouched. Unauthenticated access is authorised
only for this temporary trusted-LAN experiment.

- Media/static HTTP and WebSocket bind only to `192.168.1.98:11984`.
- The read-only detection/snapshot page binds to `192.168.1.98:11985`; its existing
  connection limits and IP restriction allow the configured laptop (default
  `192.168.1.58`) and Bird-Lab itself.
- Local RTSP output binds only to `127.0.0.1:18554`.
- Restricted go2rtc modules remain `api`, `ws`, `rtsp`, `mp4`; management routes,
  WebRTC and executable-source modules remain unavailable. The integrated page
  forces MSE and video only using the hash-verified, unmodified upstream player.
- Native go2rtc retains its same-origin WebSocket check; the supervisor verified
  a bad Origin gets HTTP 403. The control page is read-only; POST is rejected.
- No firewall, router, external access or persistent service changes were made.
  The native media listener has no IP allowlist: other trusted-LAN hosts can
  access it during a run. HTTP is unencrypted; origin checks are not authentication.
- go2rtc still runs unprivileged with NoNewPrivileges, 512 MiB MemoryMax and
  128 TasksMax. These cgroup limits apply to go2rtc; the reused inference worker
  and decoder retain their existing bounded buffers and shutdown ownership.
- Detection runs for 600 seconds by default (configurable 20–900 seconds).
  go2rtc has an additional finite systemd runtime guard of detection duration
  plus 90 seconds. Ctrl+C closes detection first, then go2rtc and HTTP listeners.
- Evidence sampling is every five seconds, capped at 220 rows, with the existing
  2 MiB go2rtc log cap. Recent detections and RGB snapshot storage are bounded.

The documented [go2rtc production security concerns](S3D.2b.4-go2rtc-investigation.md),
including unchecked RTSP allocation and source/SSRF risks, remain unresolved.
Only the trusted existing simulated camera is used. This does not approve
production adoption or exposure to untrusted cameras/networks.

## Validation and evidence

Real hardware smoke evidence:
`.runtime-lab/go2rtc-v1.10.0-5jgrh63k/`.
Regression logs and independent cleanup evidence:
`.runtime-lab/raven-coral-validation-kcu5365g/`.

The smoke test started a finite 75-second maximum session and stopped it early
after its functional assertions; this was not a Wi-Fi or endurance rerun.

| Check | Result |
|---|---|
| Before any video browser | 8 processed live RTSP frames; bird results already present |
| With native MSE video playing | 21 processed frames; 61 video presentation callbacks observed |
| After video closed and page navigated away | 31 processed frames; 22 bird-positive result frames observed cumulatively |
| Inference continuity | Same Coral worker and FFmpeg decoder; connection generation 1, connection attempts 1 |
| JPEG suppression | Zero preview frames encoded; explicit `/snapshot.jpg` returned a valid JPEG |
| Hardware identity | `edgetpu-custom-op` loaded, worker-owned `/dev/apex_0` descriptors, device owned during inference; no CPU fallback |
| Camera sharing | One established upstream RTSP connection in every active sampled row; zero before preload connected; one go2rtc process, no child encoders |
| Cleanup | Worker, decoder and go2rtc absent; unit inactive/cgroup empty; listeners and owned connections closed; Coral ownership returned to zero |

The compiled model SHA-256 was
`4a2be2bbb614e576d56dcb914fa52752bf0f13411512710d355d97faa1b35641`;
delegate SHA-256 was
`3609cdf3470bc5c0e21d52ef635cb77cc48533db6243db07fa1a77eea694bdf3`.
The worker used the existing QA Python 3.14.11 / LiteRT 2.4.1 environment and
verified native delegate. `coral-hardware.json` preserves the full identity.
`binary-identity.json` confirms go2rtc 1.10.0 (e220416), AMD64, with unchanged ELF
SHA-256 `8f62906778a00f4ea99d596f840f214ff413a8d7533d570ee978499e09fc0f5a`
and pinned upstream player hash.

Focused tests plus existing non-hardware regressions: **125 Python tests run,
116 passed, nine opt-in hardware/RTSP tests skipped**. All **four JavaScript
test files passed**, covering go2rtc metrics and existing MSE append/session/player
behaviour. The initial sandbox run could not create test sockets (ten errors);
the identical non-hardware suite passed on the host. That attempt is recorded
separately and is not reported as an implementation failure.

Independent post-run checks confirmed PIDs 1822022 (go2rtc), 1822035 (Coral) and
1822072 (decoder) absent; all three endpoints refused connections; no related
listeners remained. The existing publisher PID 1812934 was still running.
The smoke was headless local browser validation, not new evidence of physical
screen presentation, Wi-Fi performance or long-term resource stability.

## Manual start and stop

On Bird-Lab, with no other inference owner and these temporary ports free:

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/raven-coral.sh
```

Detection starts automatically without any browser. On the authorised Windows
laptop open **http://192.168.1.98:11985/**. Watch `processed_frames`, current
labels/confidences and `observed_bird_results` update. Use the optional live-video
link (**http://192.168.1.98:11984/live.html**) and click **Play**. Closing that
video leaves inference running. The main page's diagnostic snapshot link encodes
the latest processed frame on demand. No login or SSH tunnel is required.

If the laptop address changes, use `--allowed-client WINDOWS_IPV4`; it must be
another host on the existing `192.168.1.0/24` LAN. Optional `--seconds 900` extends
the bounded demonstration. The launcher refuses unavailable/busy Coral hardware
and does not stop other owners.

Press **Ctrl+C** in the foreground terminal, or allow the finite deadline to
expire. Wait for `Stopped; cleanup verified`. Review `coral-cleanup.json` and
`cleanup.json` in the newly printed private evidence directory if needed. The
simulated camera publisher remains running. No test-owned services remain after
validation; the manual demonstration has not been started.

No functional blocker was found. No dependencies were added, no commits/pushes
were made, and no scope expansion into species classification, CUDA, overlays,
production UI or further standalone streaming optimisation was undertaken.
