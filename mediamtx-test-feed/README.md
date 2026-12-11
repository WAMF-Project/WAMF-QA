# MediaMTX Test Feed

A tiny WAMF-QA UI for publishing two independent local test videos through an **existing, separate MediaMTX instance** to fixed RTSP inputs used by Frigate/WAMF. It does not change WAMF Core, Frigate configuration or MediaMTX configuration.

## Run with Docker Compose

1. Put test videos in a host directory readable and writable by container UID 10001. Supported extensions: `.mp4`, `.m4v`, `.mkv`, `.mov`, `.avi`, `.webm`, `.ts`, `.mts`, `.m2ts`, `.mpg`, `.mpeg` (case insensitive). Files are listed from the directory's top level; there is no recursive browser. The UI also accepts uploads of `.mp4`, `.mov` and `.mkv` files.
2. In this directory, create a local `.env` file:

   ```dotenv
   TEST_VIDEO_DIR=/absolute/path/to/test-videos
   MEDIAMTX_NETWORK=your_existing_mediamtx_docker_network
   MEDIAMTX_URL=rtsp://mediamtx:8554/birdtest
   MEDIAMTX_URL_2=rtsp://mediamtx:8554/birdtest2
   UI_PORT=8080
   ```

   On Windows, use a Docker Desktop-accessible path such as `C:/test-videos`.
3. Set `MEDIAMTX_NETWORK` to an existing Docker network shared with MediaMTX (`docker network ls` lists networks). The Compose example joins that network; it does not create or start MediaMTX. The default hostname `mediamtx` must resolve there, for example as the existing container's service name or network alias. If MediaMTX runs elsewhere, set its reachable hostname/IP in `MEDIAMTX_URL` and use a suitable existing network.
4. Start the UI:

   ```sh
   docker compose up --build -d
   ```

5. Open http://localhost:8080, choose a video, optionally enable Loop, and press **Start**. Use the configured `UI_PORT` if different.

The mount is writable and must already exist. Its host permissions must allow container UID 10001 to create files. Compose publishes the UI on all host interfaces by default; use the host firewall or an explicit loopback binding when access should be local. For a remote Docker host, use an SSH tunnel (`ssh -L 8080:localhost:8080 user@host`). This is an unauthenticated QA tool intended for a trusted environment.

## Independent fixed RTSP paths

The configured collection contains two publishers:

| Feed ID | Environment variable | Default publisher destination |
| --- | --- | --- |
| `birdtest` | `MEDIAMTX_URL` | `rtsp://mediamtx:8554/birdtest` |
| `birdtest2` | `MEDIAMTX_URL_2` | `rtsp://mediamtx:8554/birdtest2` |

Each feed has its own video selector, Loop checkbox, Start, Stop, status and actual publishing mode. Starting, replacing or stopping one feed never stops the other. Both can use the same video. Uploads and metadata use the shared library; deletion is refused while either feed uses the file, including a hard-link alias. Deletion holds both publisher locks while checking and removing the file, preventing races with Start.

The panels use equal-width columns on desktop and stack on narrower screens, with shared uploads below. On initial page load, running feeds populate their video selection and Loop checkbox from active playback. Later status polls update status without overwriting pending selections.

Destinations must be distinct RTSP host/port/path combinations with simple path segments (letters, digits, underscores or hyphens). Credentials remain server configuration and are never returned to the browser. Hostnames that alias the same server cannot be detected automatically; configure distinct paths on that server.

The existing `MEDIAMTX_URL` variable is retained. Selecting another file never changes the configured destination. Stop any old script publisher targeting the same path to avoid publisher conflicts. MediaMTX must already permit publishing to both paths.

On Bird-Lab the application publishes internally to port 8554; MediaMTX is exposed on **host port 8555**. Direct host/LAN readers use `rtsp://<Bird-Lab-host>:8555/birdtest` and `rtsp://<Bird-Lab-host>:8555/birdtest2`. Host port 8554 belongs to Frigate's own RTSP service. Containers on the shared network can use the internal destinations above.

## Upload a video

Use **Choose File** and **Upload** beside the video selector. Uploads are saved to `/videos` (the host `TEST_VIDEO_DIR`) and limited to 2 GiB per request. Filenames are sanitized; paths and unsupported extensions are rejected. Existing files are never overwritten. After success, the dropdown refreshes and selects the uploaded filename in the first feed while preserving the second selection; uploading does not start or replace a feed. A small message reports success or errors.

After updating an existing installation, run `docker compose up --build -d test-feed` from this directory to rebuild and recreate the container with the writable mount and upload UI. Recreating the container stops any active feed.

## Start, Stop and status

The video dropdown shows file sizes in MB while selecting by filename. A compact line beneath it shows the selected video's resolution, codec, FPS and duration from FFprobe; unavailable values are shown as unknown. Metadata is fetched on selection, not on every status poll.

**Delete selected video** asks for browser confirmation and removes the file from the mounted host directory. Videos active in either feed, symbolic links and unsafe paths cannot be deleted. After deletion the list and metadata refresh, selecting another file if available. Stop every feed using the file before deleting it.

The publishing mode shows **Stream copy**, **Transcoding** or **Idle**, using the publisher's actual launch decision. Selecting a different file does not change the active mode.

API additions: `GET /api/videos` includes a `sizes` map of filename to bytes alongside the existing `files` list; `GET /api/videos/<filename>` returns metadata; `DELETE /api/videos/<filename>` deletes an inactive video; `GET /api/streams` returns a `streams` map of feed IDs to status objects, each including `mode`. `POST /api/streams/<id>/start` accepts `{ "filename": "clip.mp4", "loop": true }`; `POST /api/streams/<id>/stop` accepts `{}`. The original `/api/start`, `/api/stop` and `/api/status` endpoints remain aliases for the first feed only. Metadata fields are `width`, `height`, `codec`, `fps` and `duration` (seconds), with `null` for unavailable values.

* **Start** validates the file, stops and waits for that feed's previous FFmpeg publisher, then starts the chosen video from its beginning. Invalid selections leave the current feed running.
* **Stop** terminates and waits for FFmpeg, escalating to a kill if needed. Repeated Stop requests are harmless. The same cleanup runs on container shutdown, and requests for the same feed are serialized; different feeds have independent locks. Shutdown attempts cleanup of both publishers even if one fails. Compose allows 40 seconds for in-flight probes and sequential terminate/kill cleanup.
* **Loop** repeats indefinitely using FFmpeg's input loop option. Changing the checkbox takes effect on the next Start. With Loop off, reaching the end returns the status to stopped.
* One aggregate status request polls both feeds every second and reports whether the FFmpeg process is running, its current filename and active loop setting for each feed. It is not an end-to-end Frigate reception check. An early FFmpeg failure appears on the next poll; see `docker compose logs test-feed` for diagnostics.
* Video is paced in real time and published over RTSP/TCP, with audio omitted. On each Start, FFprobe checks the first video stream (the stream that is published). H.264 with positive integer dimensions, no known incompatible pixel format and no attached-picture flag uses `-c:v copy`, avoiding video decoding and encoding and reducing CPU use. Selection is based on stream metadata, not the filename extension; compatible H.264 MP4 files can be copied directly.
* Unknown or missing pixel format, profile and level do not prevent stream copy. Known pixel formats other than `yuv420p`, non-H.264 codecs, attached pictures, failed probes, malformed metadata or missing/invalid dimensions use the existing `libx264` path with the `veryfast` preset, `zerolatency` tuning and `yuv420p` output. When transcoding, odd dimensions are padded to even dimensions. Probes time out after 10 seconds and fall back to transcoding. Container logs report **H.264 stream copy** or **libx264 transcoding** for each launch. Selection is automatic, with no codec controls in the UI. Both paths retain real-time pacing, Loop behaviour and each feed's fixed MediaMTX destination. A successful metadata probe does not guarantee that a damaged file will play; FFmpeg failures still appear in status and logs.
* Restarting the container leaves both feeds stopped until Start is pressed. There is no automatic retry after an FFmpeg failure. The container uses `unless-stopped` and an init process to reap children. Run one app instance; do not add multiple web workers or replicas.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `TEST_VIDEO_DIR` | Required by Compose | Existing host directory to mount read/write. |
| `VIDEO_DIR` | `/videos` | Directory inside the app/container. Compose sets this to `/videos`. |
| `MEDIAMTX_URL` | `rtsp://mediamtx:8554/birdtest` | Fixed destination for the first feed. |
| `MEDIAMTX_URL_2` | `rtsp://mediamtx:8554/birdtest2` | Fixed destination for the second feed. |
| `MEDIAMTX_NETWORK` | `mediamtx` | Existing Docker network used by the Compose example. |
| `UI_PORT` | `8080` | Host UI port; container listens on 8080. |

`GET /health` is an app liveness endpoint used by the Docker healthcheck. It does not require an active feed or verify MediaMTX. Missing mounts and unreadable directories are reported by the video list endpoint/UI.

## Local development and tests

Python 3.12 and FFmpeg with libx264 and FFprobe are required to publish locally (the Docker image includes both executables). Install dependencies in a virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
node --test tests/*.js
VIDEO_DIR=/path/to/videos MEDIAMTX_URL=rtsp://localhost:8555/birdtest MEDIAMTX_URL_2=rtsp://localhost:8555/birdtest2 python -m app
```

On Windows, activate `.venv\Scripts\Activate.ps1` and set variables with `$env:VIDEO_DIR` and `$env:MEDIAMTX_URL`. Tests use fake publisher processes and probe results; they do not require MediaMTX, FFmpeg or FFprobe. They cover copy/transcode selection, probe fallbacks, concurrent publishers, independent lifecycle and status, shared-media protection and shutdown cleanup. The symlink test skips on Windows if symlink creation is unavailable.

For deployment verification, start a short known video and check the unchanged RTSP URL in Frigate or a media player. Confirm natural completion without Loop, continued playback with Loop, replacement via Start, Stop and `docker compose stop` cleanup. A corrupt video or unreachable MediaMTX should produce a stopped/error state and useful FFmpeg container logs.

## Bird-Lab deployment

MediaMTX configuration is managed separately from WAMF-QA. The following procedure documents deployment; the application itself does not edit MediaMTX or Frigate configuration.

1. Back up `/home/ian/docker/mediamtx/mediamtx.yml`. This file belongs to the separate MediaMTX deployment, not WAMF-QA. Keep the complete existing `birdtest` entry unchanged. Add only the following sibling under its existing `paths:` mapping (do not replace that mapping):

   ```yaml
     birdtest2:
       source: publisher
   ```

2. MediaMTX v1.21.4 supports hot reload of additional paths. Its single-file bind mount can complicate editor file replacement/change notification. After an approved edit, check logs and `GET /v3/config/paths/list` on the local API at port 9997: both `birdtest` and `birdtest2` must appear. Preserve existing global/auth settings. A separate restart/recreation approval is needed if the mounted file does not update or reload. Do not use a restart as the default path-addition procedure.
3. Preserve the existing application `.env` settings for `TEST_VIDEO_DIR`, `MEDIAMTX_NETWORK` and `MEDIAMTX_URL`. Ensure the first URL still ends in `/birdtest`; optionally add `MEDIAMTX_URL_2=rtsp://mediamtx:8554/birdtest2` (also the new Compose default).
4. After deployment approval, run `docker compose up --build -d test-feed` from this directory. This rebuilds/recreates only the test-feed application; both feeds initially remain stopped. No MediaMTX or Frigate service change is included in that command.
5. Choose different videos, enable Loop as needed and start both feeds. Confirm both show **Stream copy**, both MediaMTX paths become ready, and both RTSP inputs can be read simultaneously. Replace/stop one and confirm the other continues. Frigate camera configuration remains a separate approved task.

During Stage 1C, the updated configuration was visible inside MediaMTX but hot reload did not occur. A separately approved restart loaded both explicit paths. Only the test-feed application was rebuilt/recreated; its existing media mount, network and published ports were retained.

All five existing Bird-Lab videos were probed during Stage 1B: `birdtest.mp4` and `birdtest2.mp4` are H.264 at 1280×720 / 60 FPS; `birdtest3.mp4`, `birdtest4.mp4` and `birdtest5.mp4` are H.264 at 854×480 / 29.97 FPS. All select stream copy under the existing rules. The probe does not report a pixel format for `birdtest.mp4`; the existing compatibility rule permits unknown format. No video conversion is recommended or performed. Metadata eligibility does not guarantee uninterrupted playback.

Live validation confirmed simultaneous readable H.264 stream-copy feeds, independent playback controls and FFmpeg cleanup on application shutdown. Both original videos were left looping. The final UI passed 14 JavaScript tests; 53 Python tests passed in isolated containers. Dual-camera operation was subsequently accepted in Frigate 0.18.3 and WAMF Kingfisher, including species detections and snapshots with correct camera attribution. Extended playback, complete loop-cycle verification and detailed WAMF clip/review aggregation checks remain ongoing.

For an isolated Python regression run without installing host dependencies, use an existing application image (tests are read from the checkout, which is mounted read-only):

```sh
docker run --rm --pull=never --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges \
  --tmpfs /tmp:rw,nosuid,nodev,size=64m \
  --mount type=bind,source="$PWD",target=/workspace,readonly \
  --workdir /workspace --entrypoint python mediamtx-test-feed-test-feed \
  -B -m unittest discover -s tests -v
node tests/test_upload_progress.js
```

The Python tests use fake media/processes in disposable `/tmp` storage; no live media mount or MediaMTX connection is used. JavaScript tests run the inline UI script in Node VM contexts with simulated DOM/network calls. No new application dependencies, background workers, persistence, recovery or detector functionality are introduced.
