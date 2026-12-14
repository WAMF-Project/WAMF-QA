# S3D.2b.4 — Temporary direct LAN go2rtc MSE evaluation

13 December 2026. Implemented and validated with short finite local smokes.
**The full manual 600-second direct LAN experiment has not started.** Await review
and approval before running it. This work makes no Raven architecture selection.

## Implementation

The isolated harness now supports `--mode lan`; its default remains `--mode ssh`.
LAN mode binds only the explicitly requested Bird-Lab address **192.168.1.98**:

```text
Existing simulated RTSP camera/publisher, unchanged
 -> same RTSP/TCP source -> go2rtc v1.10.0 native copy/remux
 -> 192.168.1.98:11984 HTTP + fMP4/WebSocket
 -> Windows Chrome / domestic Wi-Fi, unmodified upstream VideoRTC native MSE

Browser -> 192.168.1.98:11985 control/evidence endpoint
Python supervisor -> same finite user-systemd unit and resource monitoring
```

There is no media proxy, SSH media forward, transcoding or alternate browser
delivery component in LAN mode. MediaMTX remains the simulated RTSP camera only.
The source is still `rtsp://bird-lab:8555/birdtest#media=video#backchannel=0`, supplied
by the existing stream-copy publisher using `birds-720p30-gop30-20min.mp4`.

The common endpoint helper generates the LAN browser/control origins, media
WebSocket URL and evidence metadata together. Client forwarding-port overrides are
rejected in LAN mode. SSH mode retains independent client/server port mapping,
loopback binding and its generated SSH command. The page and JSON now identify the
actual transport rather than incorrectly labelling every run as SSH.

The only observer changes are transport text/metadata. Presentation/drop/stall/
bitrate/sample accounting and all SourceBuffer/player behaviour are retained.
`metrics.mjs` and the upstream player are byte-for-byte unchanged. Native MSE and
video-only selection remain forced. Visibility handling, history trimming, catch-up
rate changes and reconnection policies have not been altered to improve results.

## Files changed

- `inference-lab/go2rtc_eval/harness.py`: explicit mode/LAN endpoints, control peer
  allowlist, no-proxy readiness requests, real bad-origin upgrade validation,
  mode-specific exposure evidence and bound-address cleanup checks.
- `inference-lab/go2rtc_eval/observer.js`: reads the mode-specific transport label.
- `inference-lab/go2rtc_eval/index.html`: dynamic transport paragraph.
- `inference-lab/tests/test_go2rtc_eval.py`: LAN mappings, client validation, real
  control-peer rejection, exact control-origin/token checks and config parity.
- `inference-lab/tests/go2rtc_browser_smoke.cjs`: direct-LAN smoke option; same player,
  counter/export checks, LAN exposure assertions and preserved SSH-mode tests.
- This report and new private run/validation evidence.

No custom MSE, JPEG, inference, publisher, production WAMF or Kingfisher code changed.
No dependencies were installed, no persistent service/firewall change was created,
and nothing was committed or pushed. Previous evidence was preserved.

## Exposure and security safeguards

LAN mode requires an explicit `--allowed-client` IPv4 address. Current SSH peer
inspection established the Windows laptop as **192.168.1.58**. The address must be
a distinct unicast host in Bird-Lab's inspected 192.168.1.0/24 LAN; missing, wildcard,
loopback, broadcast, server-self or non-literal values are rejected before startup.

| Surface | Effective restrictions |
|---|---|
| Native media/API 11984 | Bound only to 192.168.1.98; fresh random Basic password, local auth enforced; only public static files and `/api/ws` routes |
| Control/evidence 11985 | Bound only to 192.168.1.98; accepts peers 192.168.1.58 and Bird-Lab itself for local validation; other peers rejected before HTTP handling |
| Control request Origin | Exact `http://192.168.1.98:11984`; token also required; wildcard CORS and request-origin reflection remain absent |
| Media WebSocket Origin | Preserved upstream Host/Origin check; authenticated bad-origin upgrade verified to return 403 |
| Modules | `api/ws/rtsp/mp4`; mandatory app/streams initialization remains upstream; WebRTC, RTSP output and executable-source modules disabled |
| Management | Config/restart/exit/streams/WebRTC/JPEG endpoints verified unavailable; no config directory exposed as static content |
| Process | Unprivileged, NoNewPrivileges, 512 MiB MemoryMax, 128 TasksMax; private config/password/evidence paths |

**Important limitation:** the unmodified native go2rtc HTTP server has no inspected
client-IP allowlist. Its media/API endpoint is protected by authentication and
upstream origin checks, **not a network-layer laptop-only ACL**. Other LAN hosts
can reach its authentication challenge; someone possessing the generated credential
could access it. CORS is not a substitute for authentication or a firewall.
The Python control endpoint has the explicit peer-IP restriction described above.

The host has nftables tooling but passwordless sudo is unavailable, and unprivileged
BPF is disabled. No privileged firewall operation or proxy was added just for this
temporary comparison. A strict media source-IP allowlist would require a separately
arranged privileged temporary rule or another enforcement boundary. This limit is
explicitly recorded as `media_ip_allowlist: false` in `exposure.json`, not silently
claimed as implemented.

HTTP/WebSocket over the LAN is unencrypted; the experiment uses fresh disposable QA
credentials on the controlled domestic LAN, never production credentials. Basic
authentication is preserved but does not itself encrypt traffic. Internal readiness
requests explicitly bypass environment HTTP proxies so their temporary credential
cannot be sent through a configured proxy. No global proxy settings are changed.
Camera URLs/credentials are not browser evidence fields. Treat the private startup
password and runtime configuration as secrets when sharing artifacts.

The identified upstream RTSP allocation issue remains a production blocker; the
configured source here is the trusted simulated camera. `allow_paths` restricts
registered routes, not arbitrary authenticated WebSocket source requests. This is
temporary controlled QA exposure, not a production authorization boundary.

## Preserved deadlines and resource bounds

Default setup allowance: 300 seconds after readiness. The full browser measurement
is still 600 seconds after Start acknowledgement, unaffected by setup time. Default
go2rtc RuntimeMaxSec remains 960 seconds including setup/cleanup margin. The shared
heartbeat/evidence deadlines remain unchanged: 30 seconds without heartbeat and
15 seconds final evidence grace. Unit termination remains bounded to five seconds.

Resource collection remains every five seconds, up to 220 rows: process CPU, RSS,
readable PSS/USS, threads/tasks, process count and camera/socket ownership. Explicit
short smoke mode samples every two seconds. Logs remain capped at 2 MiB; control
bodies/stored evidence at 1 MiB; browser samples at 610 and event/outcome lists at 24.
The control server still has four active handler slots and bounded request lifetime.
Viewer handling, automatic export, process ownership and single-Start admission are
shared across modes. No upstream buffer or retry limit has been increased.

Cleanup now probes the **actual bound address**, so refusal on 127.0.0.1 cannot
mistakenly establish cleanup of a still-listening LAN endpoint. Socket/cgroup/process
and active-unit checks are retained. SSH's legacy loopback cleanup field remains;
LAN records it as unavailable and uses `endpoint_connections_refused` plus its
explicit `listen_address`.

## Automated tests

| Check | Result |
|---|---|
| Focused harness Python | **26 passed** |
| Complete relevant lab Python discovery | **123 tests: 114 passed, nine expected skips** |
| Existing JavaScript measurement tests | **Seven passed** |
| Direct LAN browser smoke | **18-second deadline, passed** |
| Existing SSH/remapped-port browser smoke | **18-second deadline, passed** |

Tests cover LAN config and endpoint generation, ambiguous port/client rejection,
SSH default/remapped-port preservation, peer-IP rejection with a real denied
127.0.0.2 source socket, correct-origin/token requirements, auth and bad-origin
WebSocket checks, bounded storage/request ownership, finite setup/session expiry,
process failure/cleanup fixtures and actual automatic browser/server evidence export.
Hardware/live-inference opt-ins were disabled. No Coral or CUDA inference ran.

Validation evidence directory:
**`.runtime-lab/evidence/go2rtc-direct-lan-validation-7z2poehl/`**.
It contains pre-change source hashes, a preservation hash index for the successful
SSH run `go2rtc-v1.10.0-fddttbr6`, focused/regression logs, smoke summaries and final
independent verification. Neither the SSH baseline nor previous failed evidence was
overwritten.

## Smoke evidence and cleanup

Direct LAN smoke: **`.runtime-lab/go2rtc-v1.10.0-lhx3m751/`**.

| Measured smoke field | Value |
|---|---:|
| Actual browser / media URL | `http://192.168.1.98:11984/` / `ws://192.168.1.98:11984/api/ws?src=qa_preview` |
| Elapsed | 18007.8 ms |
| Callback / presented frames | 511 / 512 |
| Native drops | Two; cause not established |
| Startup | 893.2 ms |
| Maximum callback presentation gap | 66.7 ms |
| Media bytes | 4632042 |
| Media errors / recoveries / control failures / runtime JS exceptions | 0 / 0 / 0 / 0 |
| Codec advertisement / actual avcC | `avc1.42001F` / `avc1.42C01F` |
| Dimensions | 1280×720 |
| Camera connections / process count | Maximum one / one, no unexpected subprocesses |
| RSS / PSS / USS, KiB | 16940–23964 / 16936–23960 / 16936–23960 |
| Threads | 8–11 |
| Interval CPU, one-core basis | ~1.98–2.97% |

Native video actually presented frames; a capability check alone was not treated
as playback. Counters matched native browser observations. Initialization/media
fragment markers, correct endpoint metadata, actual WS URL, automatic download
and server browser-final.json were verified. Effective cgroup limits and auth probes
passed: anonymous/bad-password requests 401, bad-origin WS 403, disabled routes 404.
The expected failed-origin readiness probe adds a go2rtc validation error log entry;
it is not a playback/media failure.

The browser connected to Bird-Lab's actual LAN IP on the same host, without SSH,
forwarder or proxy. Linux can route its own LAN address locally: **this smoke is
not a remote Windows/Wi-Fi test** and does not establish physical network traversal.
Existing headless Chromium used `--no-sandbox --disable-gpu --no-proxy-server`; these
are smoke-fixture flags, not instructions to alter Windows Chrome. They preclude
performance/hardware-decoding conclusions from the short smoke.

SSH regression smoke: **`.runtime-lab/go2rtc-v1.10.0-fwiqdcpv/`**, remapped client
21984→11984 and control 11985 unchanged. It completed 18005 ms, with 530 callbacks,
531 presented frames, two native drops and zero media/control errors or recoveries.
It retained loopback endpoints and used test-only bounded TCP forwarding, not a real
SSH encryption benchmark. Both tests verified automatic export and cleanup.

Both cleanup records show the owned process absent, cgroup empty/absent, unit inactive,
actual endpoint connections refused, no related listeners and no remaining owned
established media/control/camera connections. The smoke driver reaped its browser
process group/profile and any fixture forwarders. Final independent checks also
inspect the LAN and loopback addresses and relevant ports. The simulated camera,
publisher and unrelated SSH/VS Code services are deliberately left untouched.

## Manual experiment, after approval

Keep inference stopped and the existing publisher unchanged. Use the same Windows
Chrome/laptop/Wi-Fi, one viewer and one visible tab. Keep the tab selected and the
window visible for the **entire** 600-second post-Start session; no minimising,
tab switching, screen lock or sleep. Existing visibility/heartbeat observer limitations
were not changed, to preserve the controlled comparison.

Exact Bird-Lab command, unprivileged and foreground:

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/go2rtc-preview.sh --mode lan --allowed-client 192.168.1.58
```

Exact Windows browser URL: **`http://192.168.1.98:11984/`**.

Log in as `qa` using the fresh private password printed by startup, then press
Start. No SSH media-forward command is needed. SSH may still carry the operator's
terminal; opening the LAN URL removes it from the media path. Windows loopback port
11984 being occupied by VS Code does not conflict with the remote LAN address.
Use the direct LAN URL, not the old 127.0.0.1:21984 URL. If the laptop's DHCP address
changes, confirm it and use that address in `--allowed-client`; do not widen the
control allowlist or bind endpoints to all interfaces.

Record the new printed evidence directory. At completion save the automatic JSON
download; verify the matching server browser-final.json, completed-deadline result,
actual duration/counter continuity, socket timeline and cleanup. Preserve failures.
Stop early with Stop/export or Bird-Lab Ctrl+C. Keep the supervisor terminal open.
Close the browser tab after saving evidence. Native go2rtc is not installed globally
and has no persistent service to disable afterward.

Compare this run primarily with the successful SSH record `fddttbr6`: presentation
gaps, stalls, buffer/received-edge values, active FPS, payload rate, drops, control
outcome and per-process resources. Removing SSH addresses one confounder; source
phase, foreground scheduling, browser OS/GPU load and Wi-Fi conditions still vary.
Do not infer true source-to-screen latency from buffered-edge distance. Wire bandwidth,
SSH process costs and Windows RSS/PSS/USS are not automatically measured here.

No conclusion that SSH caused the earlier interruptions follows from implementation
or either short smoke. The manual run remains the next empirical step. No later
network impairment, multiple-viewer, B-frame or concurrent inference stage was run.

## Limitations/deviations requiring awareness at review

The native media listener's source-IP restriction is limited to authentication/
upstream origin controls, while control requests have an IP allowlist. HTTP remains
unencrypted. No privileged or permanent firewall changes were made; no new proxy,
TLS infrastructure or dependency was added. This is the explicit practical access
limitation, not a claim of full laptop-only network isolation.

Only mode metadata, address handling and access validation changed; upstream player
policies and numerical instrumentation remain unchanged. The short smoke was host-local,
not the authorised laptop over Wi-Fi. All owned work is stopped after validation.
Await approval before starting the full manual direct LAN experiment.
