# S3D.2b.4 — go2rtc managed-streaming suitability investigation

13 December 2026. Documentation and pinned-source review only. No go2rtc binary,
image or dependency was installed, downloaded or executed. Text source and public
release metadata were preserved for review. Existing MSE, JPEG, inference,
publisher, WAMF-DEV and Kingfisher implementations were not modified.

## Recommendation

**Proceed to a separately approved, contained MSE-only go2rtc experiment**, while
preserving the successful custom MSE baseline. Evaluate an unmodified, pinned
upstream native binary, not a fork or a newly bundled Raven dependency.

There is enough verified source-level capability to justify that experiment, but
not production adoption. The most material unresolved issues are accurate RTSP
B-frame timing, source/browser timeline mapping, strict aggregate resource bounds,
preview/detection fault isolation, security exposure and real-camera behaviour.
An unchecked RTSP allocation remains in the pinned source; that is a specific
production blocker requiring upstream resolution or a separate approved remedy,
not a reason to silently patch the proposed evaluation binary.

The proposed first test disables WebRTC and executable-source modules and uses
only the existing trusted simulated RTSP camera. It does not expose management
ports to the LAN. [Exact proposed evaluation commands](S3D.2b.4-go2rtc-evaluation-plan.md)
are review material, not actions already performed.

## Release, licence and provenance

Candidate: **v1.10.0**, stable/non-prerelease, published **29 November 2026,
20:33:31 UTC**, commit **`e220416fd477324be6d4e85491b1b2903a8bf4ee`**.
The GitHub latest-release API returned this version on the investigation date.
It includes a substantial MSE player revision, unlike the older releases often
mentioned in integrations. This is a suitable stable *evaluation* candidate;
"stable" is not a security or operational acceptance finding.
[Release](https://github.com/AlexxIT/go2rtc/releases/tag/v1.10.0),
[commit](https://github.com/AlexxIT/go2rtc/commit/e220416fd477324be6d4e85491b1b2903a8bf4ee).

| Asset | GitHub release-asset SHA-256 digest |
|---|---|
| `go2rtc_linux_amd64.tar.gz` | `345d02a82ccd36028d98ef821cdc50cedabe919710c0d7506a86ed0e397d179b` |
| `go2rtc_linux_arm64.tar.gz` | `8951fda217fd637969b9936c8fc49ab2392e87fea6979b2ee99b755a70a8399d` |
| `go2rtc_linux_amd64` | `4446615151954aa0dd107f69f93cbc643058d891c685c02ac93c385c67c5b922` |

These are metadata observations, **not checksums calculated from downloaded
binaries**. No binary was fetched. Release metadata reports `immutable: false`.
A future download must match the already recorded digest before execution.

The release provides Linux AMD64, 386, ARM64, ARMv7, ARMv6, MIPS little-endian and
RISC-V64 assets; macOS AMD64/ARM64; FreeBSD AMD64/ARM64/RISC-V64; Windows x86,
AMD64 and ARM64. Archive naming differs from legacy raw-binary naming for 386
and MIPS. AMD64 and ARM64 availability is confirmed from the actual asset list.
The native archives are preferable to legacy UPX-compressed raw Linux assets for
inspection. The release Makefile archives `go2rtc_linux_amd64` as that member name.
[Build/release recipe](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/Makefile).

GitHub displays a verified SSH signature on the source commit. This does **not**
verify binary provenance. Release assets expose SHA-256 digests; no detached
publisher signature, checksum-signature bundle, SBOM or binary-build attestation
was found in the fetched release assets. The inspected build workflow does not
supply a provenance-attestation step. Publisher-account HTTPS plus a recorded
asset digest protects version/integrity checks, not against a malicious original
publisher upload or a compromised build.
[Workflow](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/.github/workflows/build.yml).

Project licence is **MIT**, copyright 2022 Alexey Khit. Retain the copyright and
permission notice with redistributed copies or substantial portions. A source
copy of LICENSE accompanies the research snapshot. The compiled Go dependencies
have their own licences; project MIT alone does not discharge their notices.
An eventual distribution needs a dependency-notice audit. Native go2rtc does not
bundle FFmpeg; the upstream Docker image does, adding package/licence maintenance
and possible FFmpeg redistribution obligations.
[Licence](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/LICENSE),
[dependency declarations](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/go.mod).

## Fit to Raven's required architecture

The intended future arrangement is:

```text
Camera low-resolution RTSP -> named low stream -> detector decoder -> Coral/CUDA worker
Camera high-resolution RTSP -> named high stream -> stream-copy recorder / event imagery
                              each named stream may also supply preview consumers
```

Those are **two distinct camera streams/connections**, not a claim that two
camera renditions can be obtained from one RTSP connection. Several consumers of
one named stream can share its producer. Do not put low and high renditions into
one multi-source name and assume all clients will receive their intended
resolution: codec negotiation/source matching is not a semantic low/high selector.

Raven would own source configuration, detector scheduling, latest-frame policies,
Coral/CUDA lifecycle, WAMF LiteRT species classification, recording policy,
event association, authentication, resource admission and supervision. go2rtc is
not an object detector, species classifier, NVR event database or replacement for
those responsibilities. Existing original PyCoral prototype intent comes from the
user's requirements; this review does not assert that an original script was
recovered, production-ready, or mandatory as a dependency.

No Frigate process is required by go2rtc's named RTSP/MSE/restream paths. A future
Raven worker can read a local named RTSP restream using FFmpeg or another approved
decoder, independently of its CPU/Coral/CUDA inference backend. The accepted
inference numerical/model evidence remains evidence for unchanged input/model
paths; new ingestion, colour conversion and scheduling need new validation.

## Camera ingestion, sharing and lifecycle

**Confirmed from code:** the RTSP module registers direct `rtsp`, `rtsps` and
`rtspx` producers independently of whether its local RTSP server is enabled.
Plain RTSP defaults to TCP unless UDP is requested. TLS-verification-bypassing
`rtspx` is a different choice and should not be Raven's default.
[RTSP setup](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/rtsp/rtsp.go),
[client](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/rtsp/client.go).

Named stream objects own producer candidates and consumers. Producer Dial/GetTrack
state reuses an existing connection/receiver; removing a consumer stops its
senders, then stops producers that have no remaining track users, subject to
pending additions. Therefore a preview disconnection ordinarily removes that
consumer, not a detector consumer using the same track. This is a code-path
finding, not a measured guarantee against all concurrency/native failures.
[Stream lifecycle](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/streams/stream.go),
[matching](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/streams/add_consumer.go).

Default producers are demand-driven. `preload` installs a persistent probe consumer
and keeps selected tracks active even without a browser. Continuous detection
itself is also a consumer. High-resolution recording needs a high-stream consumer;
pre-event capture requires it already running rather than starting at the event.
Do not duplicate the same camera URL under unrelated names and assume global
URL-based deduplication. Share the same named stream or an explicit alias.
[Preload](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/streams/preload.go),
[named streams](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/streams/streams.go).

Producer reconnection retries failed dialing with delays of 1 second initially,
then 5, 10 and 60 seconds as retry counts increase. It matches replacement tracks,
moves consumers, stops the previous connection and restarts its worker. Worker
identity invalidates obsolete reconnect attempts. A source TODO explicitly
acknowledges reconnect logic still needs attention; no bounded recovery-time
promise follows from these mechanisms.
[Producer lifecycle](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/streams/producer.go).

**Important sharing qualification:** adding a new RTSP track while a producer is
already playing can invoke connection reconnection. Preview/detection consumers
should request the same pre-established video track set, and camera backchannel
support must be deliberate. Keyframe options `resetup`/`replay` may create a
separate temporary camera connection; PLI/FIR or PLAY have different camera-side
behaviour. Connection-count and disruption tests remain necessary.
[Track setup](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/rtsp/producer.go),
[keyframe options](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/rtsp/README.md).

## Backpressure, memory and fault isolation

`core.Sender` has a separate channel/goroutine per outgoing track. Enqueue is
nonblocking and counts drops when full: capacity 4096 packets for RTP video,
64 items for non-RTP video, 128 for audio. A blocked consumer handler therefore
ordinarily fills/drops its own queue instead of waiting on its network write
inside the camera receive loop.
[Sender implementation](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/core/track.go).

These are item-count limits, **not a universal per-viewer byte/time budget**.
For the MSE path, the sender is created from the source codec before RTP depay,
so typical RTSP video uses the RTP queue. Depay handles FU-A continuity and has a
rough access-unit accumulation guard around 5 MiB; that is not an overall process
memory guarantee or proof every Pion sub-buffer is bounded.
[H.264 depay](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/h264/rtp.go).

The MSE output writes through `core.WriteBuffer`, initially a `bytes.Buffer`, then
a network writer. No explicit byte cap on that initial buffer was found. WebSocket
writes have a five-second deadline, but consumer registration/initial writer-attach
races and Close/write lock interactions still warrant tests. There is no inspected
global viewer, total retained-media or aggregate pending-byte admission ceiling
comparable to the custom experiment's explicit limits.
[WriteBuffer](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/core/writebuffer.go),
[WebSocket transport](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/api/ws/ws.go).

Queue overflow drops packets; it is not a whole-GOP retention/resume protocol.
Damaged/missing reference pictures may therefore require another keyframe or a
browser reconnect. Multiple viewers are supported by separate consumers, but
outgoing traffic and state grow with viewers. The reviewed core does not establish
that overloaded viewers leave inference throughput unchanged.

A process panic, OOM or management misuse can affect **all consumers** of the
managed process, including detection. Isolated queues do not provide process-level
fault isolation. Raven would need a separate supervised streaming process,
independent detector workers, bounded restart policy, stale-frame expiry and
concurrent-load tests. No promise that preview failures can never affect detection
is justified yet.

## Actual MSE and WebRTC delivery

The upstream MSE path is **fMP4 over WebSocket**, not the custom experiment's
finite HTTP fragment pulls. The player sends a JSON `mse` capability message to
`/api/ws?src=<name>`, receives a negotiated MIME/codec string, then binary data.
A consumer writes initialization first, waits for a keyframe before video output,
and muxes access units into moof/mdat fragments. It does not expose the custom
sequence/rolling-GOP HTTP cursor API or a shared compressed pre-event ring.
[WS/MSE handler](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/mp4/ws.go),
[MP4 consumer](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/mp4/consumer.go).

The upstream player can be imported/extended as `VideoRTC` without editing its
source; `VideoStream` is its upstream UI extension. Force `mode='mse'`, video-only,
to prevent its default multi-technology negotiation from opening WebRTC or falling
back to other modes. Reuse pinned upstream assets through an observer subclass or
an isolated iframe; a maintained fork is not inherently necessary. Raven-specific
instrumentation and integration glue still have a maintenance cost. Repeated
component mount/unmount and listener cleanup need review; destroying an iframe
also destroys its document context.
[Player API](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/www/README.md),
[player source](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/www/video-rtc.js).

Verified player policies in v1.10.0:

- SourceBuffer operations are sequenced; asynchronous errors close the socket.
- Pending append queue defaults to 8 MiB; batching can allocate a second combined
  buffer. The immediate append path is not a universal incoming-message size cap.
- History targets about 15 seconds behind playback and roughly 30 seconds from
  the buffered edge; removal is batched. These are policies, not a strict 8-second
  history cap like the custom experiment.
- Chrome-like browsers accelerate playback to 1.1× when buffered-edge gap exceeds
  two seconds, and restore 1× below one second. WebKit instead seeks when more
  than five seconds behind.
- Reconnect scheduling limits connection-start frequency using a 15-second interval;
  DOM/visibility disconnection has a five-second delay. No finite retry-count policy
  matching the custom two-recovery limit was found.

These affect FPS, buffering, memory and interruption comparisons. An 8 MiB JS
pending queue does not bound browser networking buffers, SourceBuffer surfaces or
all server memory. Ordinary domestic Wi-Fi suitability remains an empirical
question; the custom implementation now has a positive manual baseline.

WebRTC is an additional RTSP-to-browser path with ICE/DTLS-SRTP, PLI/FIR and bounded
NACK-related functionality in the release. It is disabled for the first evaluation.
It would add networking, security and codec-compatibility decisions; it is not an
approved MSE replacement, nor evidence that B-frame camera streams are universally
browser-compatible.
[WebRTC module](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/webrtc/webrtc.go).

## Timestamps, B-frames and detection synchronisation

For ordinary RTSP-to-RTSP packet forwarding, the inspected packet writer retains
incoming RTP timestamp, sequence number and SSRC while assigning its output payload
type. Repacketization from non-RTP data, packet-size processing, reconnects and
other transports can change identity; this is not a universal preservation promise.
[RTSP writer](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/rtsp/consumer.go).

The RTSP receive path parses an RTCP header and fires a notification; the full
RTCP packet unmarshal is commented out in the inspected path. No exposed
RTP-to-NTP Sender Report mapping usable by Raven's browser overlays was found.
Keyframe PLI/FIR support is not evidence of camera capture-time synchronization.
[RTSP receive handling](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/rtsp/conn.go).

**Material timing limitation:** the MP4 muxer derives sample duration from an
unsigned difference between successive packet timestamps, clamps zero/large
values, starts its own decode accumulator at zero, and reads composition offset
from `packet.ExtensionProfile` for sources that supply it. Standard H.264 RTSP
RTP does not provide an independent DTS/CTS pair through the inspected depay path.
Consequently this is not established as a faithful RTSP PTS/DTS-preserving remux
for reordered B-frame streams. Nonmonotonic RTP presentation times can hit the
unsigned-duration clamp. MPEG-TS CTS handling elsewhere must not be mistaken for
RTSP B-frame support.
[Muxer](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/mp4/muxer.go),
[fragment writer](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/iso/atoms.go),
[packet model](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/core/node.go).

Original 60 FPS B-frame footage therefore remains a necessary later compatibility
probe, with no silent transcoding. Actual playback success/failure has not been
measured. The initial 720p30 no-B profile deliberately avoids that unresolved case.

MP4 timestamps are consumer-relative and may reset on reconnect. No public message
mapping source SSRC/RTP/frame identity to a specific fMP4/browser mediaTime was
found. Accurate overlays would require Raven to retain source identity/timing,
map decoded inference frames through presentation, and handle generations,
reordering, age and expiry. Independent metadata delivery remains feasible, but
accurate synchronization is not provided merely by embedding the upstream player.

Low/high camera streams can have different SSRCs, arbitrary RTP offsets, encoder
latency, GOPs, crops and aspect ratios. Shared physical camera does not establish
matching timestamps or coordinate transforms. Source clock correlation or a
measured alternative and spatial calibration are required before claiming that a
low-resolution detection matches an exact high-resolution image. Nothing inspected
establishes cross-substream frame synchronization.

## Recording and snapshots

Native `/api/stream.mp4?src=<name>&duration=<seconds>&filename=<name>` attaches an
MP4 consumer and ends it using request-context duration/cancellation. It provides
future fragmented-MP4 capture, not an event recorder, storage-retention service or
pre-event retrieval API. Requested wall-clock consumer duration is not proof of
an exact playable file duration or full recording integrity.
[MP4 endpoints](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/mp4/mp4.go),
[recording documentation](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/mp4/README.md).

FFmpeg can instead record the named high RTSP restream using `-c:v copy`, with
bounded segments/disk retention managed by Raven. That avoids video re-encoding
and can share the high camera producer. Container finalization, missing packets,
clock resets and file cleanup remain Raven validation responsibilities.

`/api/frame.mp4` returns initialization plus a keyframe, not a JPEG. The JPEG
endpoint attaches a keyframe consumer and, for H.264/H.265, invokes FFmpeg to decode
and encode a JPEG. Native camera JPEG input can avoid that conversion. This is
snapshot processing, not automatically a second live video transcode. It is not
part of the first no-transcoding comparison.
[JPEG extraction](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/mjpeg/mjpeg.go),
[FFmpeg JPEG helper](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/ffmpeg/jpeg.go).

When a named source/track is already active, a snapshot can share its producer.
When inactive, it can initiate a camera connection; another named source or a new
track requirement can also change connection behaviour. A keyframe snapshot
normally means a subsequently available keyframe, **not the exact detector-event
frame**. Optional JPEG caching introduces another age consideration. The inspected
cache has no apparent global entry eviction for arbitrary cache keys, another
reason not to expose unrestricted snapshot requests.

No inspected native endpoint supplies a bounded multi-GOP *pre-event* recording
history. For pre-event recordings and event-time high-resolution stills, Raven
would need its own bounded compressed-media/segment ring, or an independently
approved recorder offering equivalent behaviour. It must keep high video active
before the event and decode from a valid prior IDR for frame extraction. A browser
SourceBuffer or sender packet queue is not that recording ring.

## Security and deployment findings

Defaults listen on all interfaces for HTTP 1984, RTSP 8554 and WebRTC 8555 TCP/UDP,
with no configured credentials. **Those defaults must not be used unchanged for
Raven or this QA evaluation.** Native Linux unprivileged execution is sufficient
for RTSP copy/remux; no root, device mapping, GPU or Coral access is needed.
[API defaults/auth](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/api/api.go).

API Basic authentication exists; localhost and Unix-socket requests bypass it by
default unless `local_auth: true`. RTSP localhost authentication bypass is a
separate behaviour. Neither is WAMF's per-user/per-camera authorization. A trusted
proxy can become a confused deputy if it forwards every path, method, duplicate
query parameter or WebSocket message. Camera names must be validated as authorized
identifiers rather than arbitrary URLs. A raw management API must not sit behind
an ordinary viewer role.

`api.allow_paths` restricts route registration, not HTTP methods, `src` values or
WebSocket message types. `GetOrPatch` accepts raw sources as well as stream names;
RTSP destinations are therefore an SSRF surface even when exec/HTTP sources are
disabled. Runtime configuration/write, restart, exit, discovery/debug and arbitrary
source operations need deliberate exclusion. No source allowlist or per-camera
viewer ACL was established in the inspected core.
[Source resolution](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/streams/streams.go),
[source validation](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/streams/handlers.go).

`exec`, `echo`, `expr`, FFmpeg/device and other modules can execute subprocesses or
expand the attack surface. v1.10.0 supports selecting `app.modules` and exec
binary-path restrictions. The initial test enables only api/ws/rtsp/mp4; it does
not merely trust UI users not to select an executable source. Source selection in
trusted configuration is distinct from validating untrusted media requests.
[Module selection](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/main.go),
[exec handler](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/exec/exec.go).

Credential masking exists for registered secrets and URI userinfo; stream-info
responses use a masking writer. Systemd credential files/environment substitutions
are supported. This is useful but not a universal secret-isolation proof: raw
config/log surfaces, query-string secrets and module-specific errors require
review. Keep configuration/password files 0600 and parent directories 0700, disable
unneeded management routes and debug/trace logging, avoid camera credentials in
browser URLs and argv, and protect any captured HTTP Basic headers. Config write
code uses mode 0644 for newly created paths; do not rely on it to establish private
file permissions.
[Masking](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/creds/secrets.go),
[credential substitution](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/creds/creds.go),
[configuration writing](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/internal/app/config.go).

The WebSocket server does not show a read-message size limit or a limit on repeated
consumer-creating messages. Go HTTP headers have a timeout, but the core does not
supply a complete Raven admission/resource policy. A future authenticated media
proxy must validate more than a path prefix. This is a security/deployment decision,
not a reason to modify WAMF authentication during this investigation.

### Advisories and dependency review

- GitHub Security Lab documented older XSS/CSRF/command-execution paths in
  CVE-2024-29191/29192/29193. Do not turn a localhost management API into a public
  API through a permissive reverse proxy.
  [Primary disclosure](https://securitylab.github.com/advisories/GHSL-2023-205_GHSL-2023-207_go2rtc/).
- ZDI-26-561 describes a Home Assistant/go2rtc command-injection issue and reports
  a fix in v1.9.14. It does not prove v1.10.0 is free of other issues.
  [ZDI](https://www.zerodayinitiative.com/advisories/ZDI-26-561/).
- A Frigate advisory describes unchecked negative RTSP Content-Length allocation
  in an embedded older go2rtc. **The same unchecked `Atoi` then `make` pattern is
  still visible in both request/response parsing in the pinned v1.10.0 source**.
  A malicious/compromised RTSP peer can consequently threaten availability; large
  positive lengths are also not explicitly bounded there. This is a static finding;
  no exploit, binary test or new CVE assignment is claimed.
  [Advisory](https://github.com/blakeblackshear/frigate/security/advisories/GHSA-4xp7-86rr-9758),
  [pinned parser](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/pkg/tcp/textproto.go).
- Declared Pion WebRTC v4.2.29 is newer than the v4.2.28 fix stated in
  GHSA-9pr8-85xc-qhv7. This is version-level evidence for that issue, not a complete
  binary/reachability audit. WebRTC is disabled in the initial comparison.
  [Pion advisory](https://github.com/pion/webrtc/security/advisories/GHSA-9pr8-85xc-qhv7).
- Gorilla WebSocket v1.5.3 is declared. Search results include conflicting bounds
  for GHSA-w67g-5rqw-f597. The Go database withdrew GO-2026-6278 on 9 December 2026,
  explaining the third-party advisory/version-bound problem. It should not be
  presented as a confirmed active vulnerability in this candidate.
  [Go database](https://pkg.go.dev/vuln/GO-2026-6278).
- Integration advisories such as lightNVR CVE-2026-136624 concern proxy authorization,
  not proof that every go2rtc deployment has that specific bug. They reinforce
  strict parsed-source/method authorization at Raven's integration boundary.
  [Maintainer advisory](https://github.com/opensensor/lightNVR/security/advisories/GHSA-pvw7-7j8c-qx96).

The repository's own advisories page showed no published advisories on inspection;
that is not a clean bill of health. `go.mod` declares Go 1.26.0 and the build recipe
selects Go 1.27. Actual release-binary toolchain/module metadata, complete dependency
vulnerability matching, reachability and SBOM remain unverified because no binary
was downloaded. No Go toolchain/audit tool is currently installed in the inspected
PATH; installing one requires separate approval. Do not call this an exhaustive
security audit. [Project advisories](https://github.com/AlexxIT/go2rtc/security/advisories).

The native pinned binary minimizes initial moving parts. The official Docker
image is independent of Frigate but additionally includes Python, FFmpeg and other
utilities and runs without an explicit non-root USER in its Dockerfile. If later
chosen, pin an image digest, use non-root/read-only execution, no devices or Docker
socket, restricted ports and resource limits; audit image packages separately.
No Docker installation/pull is part of the proposed first comparison.
[Dockerfile](https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/docker/Dockerfile).

## Custom MSE versus go2rtc

| Area | Corrected custom MSE | go2rtc v1.10.0 |
|---|---|---|
| Current evidence | Successful user-reported 600-second domestic Wi-Fi baseline. | Source/documentation review only; no local execution. |
| Input/remux | FFmpeg RTSP copy/remux; existing original B-frame file smoke. | Native RTSP/depay/MP4 mux; RTSP B-frame timing unresolved. |
| Browser transport | Finite HTTP init/fragment pulls and sequence cursors. | Binary fMP4 over WebSocket, negotiated MIME. |
| Retention | Explicit 12 s / 8 MiB / 120 fragment multi-GOP ring. | Packet queues and streaming consumer, no equivalent replay ring established. |
| Browser bounds | 4 MiB pending fragment, 8 s retained playback, two recoveries. | 8 MiB pending queue policy, longer history/catch-up, reconnect scheduling. |
| Stream management | One isolated preview source; no shared inference rewrite. | Named producers, consumers, demand/preload, restream and lifecycle mechanisms. |
| Inference | Existing independent lab unaffected. | Raven must supply decoders, backends and scheduling; concurrent behaviour untested. |
| Recording | Not an event recording implementation. | Native MP4 capture and FFmpeg restream recording possible; pre-event policy still needed. |
| Overlays | Existing investigation; none in MSE Phase 1. | No established source-to-browser timing contract; Raven work still needed. |
| Deployment/security | Small known experimental boundary with explicit caps. | Larger native dependency and protocol/API surface; careful containment required. |
| Maintenance | Raven owns parser/server/player/recovery. | Upstream owns gateway/player; Raven owns pinning, supervision, integration and validation. |

## Decision gates and unresolved questions

A positive first MSE comparison would establish only the tested no-B-frame,
single-viewer, inference-stopped path. Before managed production adoption:

1. Resolve unsafe RTSP parser allocation and establish binary/dependency provenance.
2. Verify real-camera compatibility, B-frame handling and reconnect discontinuities.
3. Demonstrate bounded memory and slow-consumer behaviour, not just bounded item queues.
4. Verify producer connection counts and preview/detector isolation under simultaneous load.
5. Establish dual-stream time/geometry mapping and event-time high-resolution imagery.
6. Establish bounded pre-event recording/storage and snapshot process concurrency.
7. Design per-camera authorization and a constrained media proxy; do not expose raw API.
8. Decide deployment ownership: user-installed optional component, managed sidecar,
   bundled binary or another arrangement. No bundling decision follows from this review.

Research evidence is in
`.runtime-lab/evidence/go2rtc-investigation-v1.10.0-20261213/`: release metadata,
commit metadata, MIT licence and pinned text source. These are research artifacts,
not an installed/runnable go2rtc distribution. The MSE manual baseline is preserved
separately. Stop here for review before installation, harness implementation or
any go2rtc execution.

`manifest.json` records the 69 preserved upstream text files, pinned URLs and local
SHA-256 identities. `documentation-validation.json` records JSON consistency,
unchanged hashes for all nine preserved MSE source files, and syntax-only checks
of proposed Bash, embedded Python and JavaScript examples. These checks do not
establish binary integrity, runtime correctness or browser-instrument accuracy.
No playback, inference or implementation regression suite was run for this
documentation-only task.
