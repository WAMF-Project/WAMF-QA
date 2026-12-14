# S3D.2b.4 browser-probe correction — approval checkpoint

12 December 2026. Focused QA harness correction. S3D.2b.4 and Coral validation
remain subject to review; neither is marked complete. No production code, model,
Coral configuration or CUDA configuration was changed. No commit or push.

## A. Root cause

The monitor's UTC stamp includes uppercase `T` and `Z`; the browser probe accepts
only `[a-z0-9-]+`. The original monitor passed that stamp unchanged in
`LAB_PROBE_RUN`, so Node rejected it before Chromium launched. The correction
lowercases the browser identifier only. Endurance filenames retain their original
uppercase UTC/microsecond format. JavaScript validation and exclusive directory
creation remain unchanged.

The previous lifecycle code also had two gaps: it did not recheck an exit between
the last sample and finalisation, and deadline/shutdown termination could produce
no browser terminal record or browser error. Monitoring-duration completion was
therefore insufficient evidence of browser completion.

## B. Implementation

Changed files:

- `inference-lab/monitor_endurance.py`: browser ID correction; one idempotent
  lifecycle helper; explicit terminal outcomes and error accounting; final exit
  recheck; correlated run ID/evidence directory; bounded Node/Chromium cleanup;
  separate monitoring/cleanup elapsed times; final status includes the same
  terminal browser record as JSONL. Existing sidecars are also protected against
  overwrite. Active status now says `running` rather than a premature completion
  reason.
- `inference-lab/tests/preview_probe.mjs`: exclusively records `chromium.pid`
  immediately after launch, enabling the owning monitor to clean the separate
  Chromium process group if Node cannot. Existing ID validation and directory
  exclusivity were preserved.
- `inference-lab/tests/test_monitor_endurance.py`: 16 focused regressions with
  mocked subprocesses and controlled clocks.
- `inference-lab/reports/S3D.2b.4.md`: historical-evidence clarification and link
  to this review; this report is new.

Each requested browser has exactly one terminal record:

| Outcome | Meaning | Browser error count |
|---|---|---:|
| `completed` | Probe exited 0; owned Chromium cleanup succeeded | 0 |
| `nonzero_exit` | Probe exited non-zero | 1 |
| `launch_failed` | Probe could not be started / exclusive directory unavailable | 1 |
| `monitor_deadline` | Still running at the deadline; terminated as incomplete | 1 |
| `monitor_interrupted` | Interrupted by external monitor shutdown | 1 |
| `cleanup_failed` | Exit 0 but owned Chromium cleanup did not succeed | 1 |

Terminal recording is idempotent. Incomplete probes stay incomplete even if their
signal handler returns 0. A browser that already exited before finalisation is
accounted for without sending a termination signal. Browser failures make the
browser-enabled monitor return non-zero; monitoring reason remains separate.
Browser-disabled monitoring keeps its existing duration/exit policy, and resource
errors remain recorded in JSONL/status.

At the deadline, monitoring stops sampling and does not grant extra workload time.
Cleanup is separately timed and bounded: Node TERM wait 2 seconds, KILL wait
1 second, then up to 2 seconds of owned Chromium-group cleanup. Only the exclusive
probe's PID/profile is targeted. Equal browser/monitor durations are allowed, but
startup/finalisation can cause an explicit incomplete outcome and error; they are
never silently extended or reported as successful.

## C. Automated tests

Existing QA interpreter: `.runtime-lab/venvs/baseline-py312/bin/python`, Python
3.12.3. No environment or dependency installation/change.

```sh
PYTHONPATH=inference-lab .runtime-lab/venvs/baseline-py312/bin/python -B \
  -m unittest discover -s inference-lab/tests -p test_monitor_endurance.py -v
PYTHONPATH=inference-lab .runtime-lab/venvs/baseline-py312/bin/python -B \
  -m unittest discover -s inference-lab/tests -p 'test_*.py'
node --check inference-lab/tests/preview_probe.mjs
```

Results: **16 focused tests passed**; complete ordinary discovery **59 tests:
51 passed, eight hardware tests skipped**. The hardware cases require independent
accelerator ownership and were not run against the active, protected Coral session.
No tests failed. Initial 14 focused cases passed, then two additional cases verified
cleanup-failure accounting and browser-disabled compatibility.

Coverage includes generated ID contract/uniqueness, unchanged filename format,
one-time success/non-zero/launch outcomes, the final-sample race, equal-duration
incompleteness, interruption, JSONL/status agreement, browser-disabled behaviour,
exclusive evidence/sidecars/browser directories, cleanup failure and bounded
TERM/KILL escalation. No meaningful prior test coverage was removed.

Logs: `.runtime-lab/evidence/s3d2b4-browser-fix/focused-tests-final.log` and
`ordinary-tests-final.log`.

## D. Short monitor-driven real Chromium validation

Read-only health checks established the existing Coral session was running,
connected, producing detections and holding the real device before validation.
The lab was **not restarted, reconfigured or replaced**.

Exact invocation:

```sh
.runtime-lab/venvs/baseline-py312/bin/python -B inference-lab/monitor_endurance.py \
  --duration-seconds 180 --interval 10 --browser-seconds 120
```

New parent evidence prefix:

`.runtime-lab/evidence/s3d2b4/endurance-20261212T193822198382Z`

This includes `.jsonl`, `.status.json`, `.browser.log` and `.pid`.

Browser run ID:

`endurance-client-20261212t193822198382z`

Browser evidence directory:

`.runtime-lab/evidence/s3d2b4/endurance-client-20261212t193822198382z/`

Verified results:

- Monitoring window **180.000175 seconds**, **18 samples**, reason
  `duration_completed`, **zero errors**, process exit 0.
- Exactly **one** `browser_completed` terminal record, outcome `completed`,
  success true, exit 0 and no cleanup errors; final status and JSONL agree.
- Browser measurement period **120.512 seconds**, 120 browser samples,
  119 containing displayed preview activity.
- **1,766 preview requests**, **1,751 installed preview images**, median warm
  browser FPS approximately **14.62**.
- Meaningful CDP performance counters, including positive JS heap measurements;
  **zero JavaScript exceptions**.
- `samples.json`, a nontrivial valid `preview.png`, `chromium.stderr` and the
  exclusive Chromium PID record were generated.
- No remaining Node/Chromium process-group members or matching profile processes
  after monitor exit.

This verification explicitly checked preview activity, performance counters and
artifacts; zero exit code alone was not treated as evidence of working video.

Coral remained healthy afterward at approximately 4.94 detection FPS. Session UUID,
complete settings, worker PID **1277924** and decoder PID **1277951** matched the
pre-test snapshot. Processed frames increased from 35,569 to 36,773 across the
before/after checks. Device ownership remained valid. No publisher control, model
reload or inference setting change was performed.

Additional verification evidence:

`.runtime-lab/evidence/s3d2b4-browser-fix/real-validation.json`,
`session-before.json`, `session-after.json`, and `verify-real.py`.

## E. Existing evidence integrity

All five files matching the original prefix
`endurance-20261212T173820Z` were SHA-256 recorded before changes and verified
unchanged afterward: JSONL, status, browser log, monitor log and PID file.
Manifest: `.runtime-lab/evidence/s3d2b4-browser-fix/original-evidence.sha256`.

The original evidence still records 3,600 seconds, 60 samples, monitoring-duration
completion and **one browser failure**. It was not retrospectively corrected.
The supplied final-five-sample stability observations support accepting the
resource-stability portion subject to wider review. They do not establish
browser-loaded endurance because Chromium never launched in that original run.

## F. Outstanding findings and limitations

`measure_pipeline.py` was inspected and left unchanged. It validates with
`args.run_id.replace('-','').isalnum()`, which also accepts uppercase and Unicode.
For example, `RunA` or a Unicode alphanumeric ID passes Python validation but
produces a browser ID rejected by the existing JavaScript contract. Previously
used lowercase ASCII run IDs avoid this. Aligning that caller's validation before
its directory/feed actions is a separate scoped correction; it was reported
before expanding implementation scope and was not implemented here.

The existing probe records video/performance activity but its zero exit code alone
is not a sufficient acceptance criterion. Future workload review must inspect its
samples, preview requests, artifacts and exception list, as was done here.
Two minutes of successful browser activity does not validate 30-minute browser
resource stability. Deadline/interruption/launch-error branches were covered by
controlled automated tests; the real validation exercised normal completion.

No new full-hour run, 30-minute browser workload, CUDA work, production change,
commit or push occurred.

## G. Next-stage recommendation — awaiting approval

The corrected harness is ready for the outstanding **1,800-second Coral browser
workload**, subject to review and explicit approval. Keep the existing healthy
session and provide **1,920 seconds** of monitoring so startup, the full browser
measurement period, screenshot writing and cleanup have 120 seconds of margin.
A slow/stalled probe still stops at the monitoring deadline and is recorded as
incomplete rather than extending the run.

Proposed command from the QA repository root — **not executed**:

```sh
.runtime-lab/venvs/baseline-py312/bin/python -B inference-lab/monitor_endurance.py \
  --duration-seconds 1920 --interval 60 --browser-seconds 1800
```

Default timestamped naming creates fresh evidence and preserves exclusive-creation
safeguards. Review the terminal browser outcome **and** actual activity/artifacts
before accepting that workload. S3D.2b.4 and Coral validation remain open.
Stop here for approval; do not proceed to the 30-minute workload or CUDA.
