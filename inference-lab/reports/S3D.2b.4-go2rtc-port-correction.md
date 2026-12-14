# S3D.2b.4 — Client/server port mapping correction

13 December 2026. Isolated QA harness correction. No full 600-second manual
evaluation was started. The upstream binary/player, custom MSE, JPEG/inference and
simulated camera/publisher implementations remain unchanged. No commits or pushes.

## Root cause and scope of investigation

The original harness conflated two address spaces: Bird-Lab listener ports and
Windows SSH-forwarded ports. It generated the browser URL, control URL, allowed
browser Origin and SSH command from the server's `api_port`/`control_port`.
When the browser moved to `http://127.0.0.1:21984`, control requests correctly carried
that Origin but the control server allowed only `http://127.0.0.1:11984`.
Strict preflight validation consequently rejected Start before a session began.
This is a harness configuration defect, not established media-delivery failure.

The user's reported CORS error is preserved as manually supplied evidence; no
missing raw browser trace has been fabricated. Existing manual run directories
`go2rtc-v1.10.0-l1f1g1hw` and `go2rtc-v1.10.0-s16ad_pz` have been hashed read-only
before the correction. Neither contains an accepted `session-start.json` or final
browser playback record. Their existing result/cleanup records remain untouched;
one reports a setup deadline and the other an exit during setup. Those statuses
must not be interpreted as a measured go2rtc playback failure.

Other audited assumptions:

- Video WebSocket and static asset URLs were already page-relative and follow the
  browser-facing API port. No upstream player change is needed.
- Internal authenticated readiness probes, process/socket sampling and cleanup
  correctly use Bird-Lab listener ports; they continue doing so.
- All browser control operations—Start, heartbeat, final evidence and page-close—
  share the generated control origin and now use the client-facing control port.
- The new browser-origin check gives a useful expected URL before sending Start
  if the page was opened through an undeclared mapping or hostname.
- Diagnostics, ready/supervision evidence and printed operator commands now use
  the same validated endpoint mapping.

## Correction and security

New independent options:

| Option | Meaning | Default |
|---|---|---|
| `--api-port` | Bird-Lab loopback HTTP/WebSocket listener | 11984 |
| `--control-port` | Bird-Lab loopback control listener | 11985 |
| `--client-api-port` | Windows loopback browser/WebSocket forward | API listener port |
| `--client-control-port` | Windows loopback control forward | Control listener port |

`network_endpoints()` validates both port pairs and derives all URLs, the exact
allowed browser origin and both SSH forwards. Ports must be 1024–65535. API and
control ports must differ on each machine; equality across different machines is
allowed. Client ports are not incorrectly probed as available Bird-Lab ports.
Defaults preserve the previous equal-port setup when it is available.

The control server still accepts exactly **one configured Origin**, plus its
existing per-run token. It does not infer an allowlist from request Origin/Host,
reflect arbitrary origins, accept `localhost` as an alias, or enable wildcard CORS.
The pinned go2rtc Basic-auth/local-auth settings, loopback bindings, restricted
modules/routes, finite deadlines, resource limits and owned cleanup are unchanged.
The browser endpoint diagnostics contain URLs, not passwords or capability tokens.

A same-origin arrangement was considered. go2rtc's unmodified static server cannot
register the Python control endpoints. A single browser origin would therefore
require a media/WebSocket proxy, an upstream change, or another integration layer.
That adds infrastructure or changes the approved media path. Retaining the existing
two loopback listeners and correcting explicit mappings is the proportionate fix.
Only the smoke fixture uses bounded raw TCP relays to model SSH port routing;
they are not part of the operator harness or a production proxy.

## Files changed

- `inference-lab/go2rtc_eval/harness.py`: independent client port options and one
  mapping helper; consistent public config, CORS, ready/supervision and SSH output.
- `inference-lab/go2rtc_eval/observer.js`: expected-origin guard and endpoint
  diagnostics; all control operations use the generated client control origin.
- `inference-lab/tests/test_go2rtc_eval.py`: default/custom listener mappings,
  mixed/fully remapped clients, collision/range checks and strict CORS regressions.
- `inference-lab/tests/go2rtc_browser_smoke.cjs`: optional client-port flags,
  bounded loopback TCP forwarding, actual WebSocket URL/control/export assertions.
- This new report and new private correction/validation evidence.

## Validation

Focused Python: **21 passed**. Relevant complete lab discovery: **118 tests,
109 passed and nine expected skips**. Existing metrics JavaScript: **seven passed**.
Hardware/live-inference opt-ins remained disabled. Regression logs are preserved
in `.runtime-lab/evidence/go2rtc-port-correction-x2mihfoq/`.

The real browser fixture checks authentication, native MSE, actual media/codec
configuration, callback/native counter agreement, a single upstream camera
connection, zero control failures, automatic exports and bounded process cleanup.
It compares printed SSH/browser URLs, generated control config, browser endpoint
diagnostics and the actual CDP-observed WebSocket URL against the same mapping.
The deterministic HTTP fixtures separately verify that remapped-origin preflight
and POST succeed while old origins, hostname aliases and incorrect tokens fail.

The first 18-second smoke used **both changed client ports**:

```text
Client page/WebSocket 127.0.0.1:21984 -> Bird-Lab 127.0.0.1:11984
Client control        127.0.0.1:21985 -> Bird-Lab 127.0.0.1:11985
```

Run `.runtime-lab/go2rtc-v1.10.0-sjvj6g12/` completed at 18005.8 ms, with 527
callbacks, 528 presented frames, two native dropped frames, zero control failures,
zero media errors and one camera connection. Native MSE and automatic server/browser
export passed; process/cgroup/listener/connection cleanup passed. The dropped-frame
cause was not investigated or attributed to scene complexity.

A second 18-second smoke used the exact reported mixed mapping, with client control
remaining 11985. Run `.runtime-lab/go2rtc-v1.10.0-1xudvm3n/` completed at 18005.1 ms:
531 callbacks/presented frames, two native drops, zero control failures, zero media
errors and one camera connection. Native MSE, actual WebSocket port 21984, browser
and server evidence export, and owned server cleanup all passed.

Both fixtures are local headless Chromium with existing
`--no-sandbox --disable-gpu` flags, not Windows/Wi-Fi, SSH-encryption, visual bird
motion, physical screen timing or 600-second reliability evidence. TCP relays change
neither payloads nor HTTP headers and are explicitly closed with their sockets.

Final independent host verification and hashes are in
`.runtime-lab/evidence/go2rtc-port-correction-x2mihfoq/validation.json`. It checks all
four loopback ports, active QA units, go2rtc/browser processes and established camera
connections, as well as unchanged manual-attempt hashes and preserved MSE/player/
binary identities. This evidence directory also contains the user-supplied CORS
failure transcription and pre-change source identities. Failed manual evidence was
preserved in place; validation adds records rather than rewriting those attempts.

## Revised operator instructions

An old running harness must be stopped using its own Bird-Lab foreground Ctrl+C
and allowed to verify cleanup. Do not edit its saved runtime files or overwrite
its evidence. Stop obsolete SSH forwards; leave VS Code and the publisher alone.
The 300-second setup allowance and full 600-second post-Start measurement remain
unchanged. If setup has expired, create a fresh run using the corrected command.

**Bird-Lab**, for the exact established Windows mapping:

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/go2rtc-preview.sh --client-api-port 21984 --client-control-port 11985
```

**Windows PowerShell**, in one visible terminal:

```powershell
ssh -N -o ExitOnForwardFailure=yes -o ControlMaster=no -o ControlPath=none -o ServerAliveInterval=15 -o ServerAliveCountMax=2 -L 127.0.0.1:21984:127.0.0.1:11984 -L 127.0.0.1:11985:127.0.0.1:11985 ian@bird-lab
```

Open **`http://127.0.0.1:21984/`**, authenticate as `qa` with the fresh Bird-Lab
startup password, then press **Start** once. The expected browser Origin is
`http://127.0.0.1:21984`; control is `http://127.0.0.1:11985`; media WebSocket is
`ws://127.0.0.1:21984/api/ws?src=qa_preview`. Use numeric loopback exactly.
If the existing SSH forward already matches these two mappings, it can be reused
while active and healthy; the printed command is for establishing it afresh.

If Windows control port 11985 also becomes unavailable, choose e.g.
`--client-control-port 21985` in the Bird-Lab command and use the **newly generated**
SSH command; its second forward becomes `21985:127.0.0.1:11985`. The browser page
stays on 21984. Do not change a forward alone without declaring that client mapping
to the harness. No port collision is a reason to bind the API to the LAN.

At completion save the automatic JSON export, close the tab, stop the Windows SSH
forward with Ctrl+C, and check Bird-Lab reports cleanup verified. Early Stop still
exports evidence. No full manual evaluation has been initiated by this correction.
