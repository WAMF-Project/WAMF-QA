# S3D.2b.4 — visual Coral bird detections

Implemented and validated on 13 December 2026. This replaces the POC's raw JSON
display with a minimal visual detections page; the JSON status endpoint remains
available for tests and diagnostics.

The page displays detector status, Coral backend, measured recent inference FPS,
and a cumulative bird-positive inference-result count. It automatically displays
annotated bird snapshots, confidence values, inference frame IDs and timestamps.
**Only objects labelled `bird` enter the feed and count**; benches and other COCO
classes are excluded. Multiple birds in one result count as one positive result.

Each card is created from the original RGB frame passed through the existing
inference preprocessing, together with that same completed result. A small
optional completed-result callback supplies this pair directly, avoiding any
race between polling a newer snapshot and an older detection result. Existing
JPEG and inference callers retain their default behaviour with no callback.

Bird boxes are drawn on the full-resolution source snapshot using the result's
pixel coordinates, clipped to image boundaries. Images retain their original
dimensions and browser scaling preserves the aspect ratio. The timestamp is
Bird-Lab inference completion time, rendered in the viewer's local timezone;
it is not a camera capture timestamp or latency measurement.

The server keeps at most **12 cards and 8 MiB of annotated JPEG data**, evicting
oldest cards as necessary. Card creation is limited to one bird-positive frame
per second; **every completed bird-positive result still increments the count**.
Expired image URLs return 404. The page removes expired cards on its next poll
and runs only one status request at a time. No card is written to persistent
storage during ordinary operation. The latest diagnostic snapshot remains
available separately. Browser requests neither start nor sustain inference.

No synchronised live overlays were added. The optional unmodified go2rtc MSE
player remains linked separately. No model, threshold, scheduling, streaming
configuration, publisher, CUDA, species classification, production code,
authentication policy or dependency changes were made in this step.

Files changed:

- `inference-lab/go2rtc_eval/coral_poc.py`: visual page, bounded bird-only card
  store, annotated image route and cumulative result accounting.
- `inference-lab/lab/live.py`: optional exact-frame completed-result callback.
- `inference-lab/tests/test_coral_poc.py`: filtering, exact frame/hash/box matching,
  result counting, throttling, byte/count limits and eviction tests.
- `inference-lab/tests/raven_coral_smoke.cjs`: real annotated-card and browser-page
  validation, preserving existing hardware, live-view independence and cleanup checks.
- This report.

Validation:

- Python: **128 tests run, 119 passed, nine opt-in tests skipped**.
- JavaScript: **four existing test files passed**.
- Genuine Coral smoke: inference processed **8 frames before a browser, 27 during
  live viewing and 37 after closure**, with **13 bird-positive result frames**.
  Worker/device diagnostics confirmed the existing compiled Edge TPU model and
  device ownership; the same worker and decoder remained active throughout.
- Browser automation loaded the actual page, verified decoded card images and
  their confidence labels, and captured a screenshot. Visual inspection confirmed
  boxes around birds. A saved card is frame **61**, invocation **7**, backend
  **coral**, bird confidence **0.76953125**. Its image response frame header and
  SHA-256 matched its metadata; dimensions were 1280×720. Unit tests separately
  verify that the callback receives the original inference frame and that box
  pixels are drawn at the supplied coordinates.
- The smoke also opened/closed optional native MSE video (62 presentation
  callbacks observed). One upstream camera connection was sampled; detection
  continued after video closure. This is functional validation, not another
  streaming-performance evaluation.
- The first smoke attempt checked for an image immediately after the first
  positive count, while its JPEG was still encoding. Its test assertion failed;
  final evidence confirmed the card completed and cleanup passed. The test now
  waits explicitly for a completed card. Failed evidence is preserved at
  `.runtime-lab/go2rtc-v1.10.0-fancksd9/`.
- Successful smoke evidence: `.runtime-lab/go2rtc-v1.10.0-e37a8wu1/`, including
  `visual-detection-card.json`, `visual-detection-card.jpg`, `visual-page.json`,
  `visual-page.png`, hardware diagnostics and cleanup records.
- Regression logs and independent host cleanup checks:
  `.runtime-lab/raven-visual-validation-f15zks_a/`. All owned processes and three
  listeners were gone, Coral ownership was zero, and the original publisher
  remained running. Previous evidence was preserved; no commits or pushes.

Manual startup on Bird-Lab:

```sh
sh ~/WAMF-QA/WAMF-QA/inference-lab/raven-coral.sh
```

Open **http://192.168.1.98:11985/** on the authorised laptop. No login or Start
button is required. Wait for birds in the continuously running source; cards
arrive automatically when the unchanged detector returns a bird-positive result.
The optional live-view link is still available. Stop with foreground **Ctrl+C**,
or allow the default 600-second deadline to expire, and wait for cleanup verified.
No validation-owned process is left running.
