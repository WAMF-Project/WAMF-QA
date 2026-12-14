"""Local Flask UI; validated images are identified by server-owned catalogue IDs."""

import io
from functools import wraps
import math
import os
from pathlib import Path
import sys
import threading
import time
import uuid
import warnings
from urllib.parse import urlsplit

from flask import Response, Flask, jsonify, render_template, request, send_file
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.exceptions import HTTPException

from lab.config import ROOT, STATE, FILES, MODEL_ID, fixtures, digest
from lab.controller import Laboratory, WorkerError

Image.MAX_IMAGE_PIXELS = 20_000_000


def validate_image(path):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(path) as image:
            if image.format not in ["PNG", "JPEG", "WEBP"]:
                raise ValueError("Use PNG, JPEG or WebP images")
            if image.width * image.height > 20_000_000:
                raise ValueError("Image exceeds 20 megapixels")
            image.verify()


def create_app(laboratory=None):
    app = Flask(
        __name__,
        template_folder=str(ROOT / "inference-lab/templates"),
        static_folder=str(ROOT / "inference-lab/static"),
    )
    app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
    lab = laboratory or Laboratory()
    app.extensions["laboratory"] = lab
    from lab.live import LiveSession, PRESETS, labels
    live = LiveSession(lab)
    lab.live = live
    catalog = fixtures()
    lock = threading.RLock()
    uploads = STATE / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    for path in uploads.glob("*.png"):
        if len(path.stem) == 32 and all(c in "0123456789abcdef" for c in path.stem):
            catalog["upload-" + path.stem] = dict(
                id="upload-" + path.stem,
                label="Uploaded image " + path.stem[:8],
                path=str(path),
                sha256=digest(path),
                provenance="Local upload, normalized PNG",
            )

    def serial_operation(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            with lab.lock:
                if live.active and request.path in ["/api/detect", "/api/compare", "/api/load"]:
                    return jsonify(error=dict(code="live_active", message="Stop live detection before static testing or model loading")), 409
                return view(*args, **kwargs)

        return wrapped

    @app.before_request
    def same_origin():
        if request.method == "POST" and request.headers.get("Origin"):
            if urlsplit(request.headers["Origin"]).netloc != request.host:
                return jsonify(
                    error=dict(
                        code="origin", message="Cross-origin requests are not accepted"
                    )
                ), 403

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; script-src 'self'; style-src 'self'; frame-ancestors 'none'"
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(Exception)
    def error(exc):
        if isinstance(exc, WorkerError):
            code = (
                400
                if exc.code
                in ["backend", "model", "threshold", "image", "model_backend_mismatch"]
                else 503
            )
            return jsonify(
                error=dict(code=exc.code, message=str(exc), details=exc.details)
            ), code
        if isinstance(exc, HTTPException):
            return jsonify(error=dict(code="http", message=exc.description)), exc.code
        if isinstance(
            exc,
            (
                ValueError,
                KeyError,
                UnidentifiedImageError,
                Image.DecompressionBombError,
                Image.DecompressionBombWarning,
            ),
        ):
            return jsonify(error=dict(code="request", message=str(exc))), 400
        app.logger.exception("Laboratory error")
        return jsonify(
            error=dict(code="internal", message=type(exc).__name__ + ": " + str(exc))
        ), 500

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/catalog")
    def get_catalog():
        with lock:
            images = [
                {k: v for k, v in row.items() if k != "path"}
                for row in catalog.values()
            ]
        for row in images:
            if row["id"].endswith("-crop"):
                full_id = row["id"].removesuffix("-crop") + "-full"
                if full_id in catalog:
                    row["label"] = f'{row["id"]} (cropped {full_id})'
        images.sort(
            key=lambda row: (
                row["id"].removesuffix("-full").removesuffix("-crop"),
                row["id"].endswith("-crop"),
                row["id"],
            )
        )
        return jsonify(
            images=images,
            models=[
                dict(
                    id=MODEL_ID,
                    label="SSDLite MobileDet · COCO objects",
                    backends=["cpu", "coral"],
                )
            ],
        )

    @app.get("/api/status")
    @serial_operation
    def status():
        config = lab.config
        node = Path("/dev/apex_0")
        try:
            owned = (
                Path("/sys/class/apex/apex_0/is_device_owned").read_text().strip()
                == "1"
            )
        except OSError:
            owned = None
        workers = {}
        for backend, worker in lab.workers.items():
            running = worker.process is not None and worker.process.poll() is None
            workers[backend] = dict(
                running=running,
                startup_ms=worker.startup_ms,
                last_error=worker.last_error,
            )
            if running:
                workers[backend]["diagnostics"] = worker.request("diagnostics")
        own_coral = bool(workers["coral"].get("diagnostics", {}).get("own_device_fds"))
        coral_available = (
            node.exists()
            and os.access(node, os.R_OK | os.W_OK)
            and Path(config["delegate"]).is_file()
            and (not owned or own_coral)
        )
        reason = (
            "Device node missing"
            if not node.exists()
            else "Device permission denied"
            if not os.access(node, os.R_OK | os.W_OK)
            else "Native delegate missing"
            if not Path(config["delegate"]).is_file()
            else "Device owned by another process"
            if owned and not own_coral
            else None
        )
        cpu_available = (
            Path(config["cpu_python"]).is_file()
            and (Path(config["models_dir"]) / FILES["cpu"][0]).is_file()
        )
        if (
            not Path(config["coral_python"]).is_file()
            or not (Path(config["models_dir"]) / FILES["coral"][0]).is_file()
        ):
            coral_available = False
            reason = "Worker environment or compiled model missing"
        return jsonify(
            ui_python=sys.version.split()[0],
            backends=dict(
                cpu=dict(
                    available=cpu_available,
                    reason=None
                    if cpu_available
                    else "Worker environment or CPU model missing",
                ),
                coral=dict(available=coral_available, reason=reason),
            ),
            workers=workers,
            delegate=dict(
                path=config["delegate"],
                sha256=digest(config["delegate"])
                if Path(config["delegate"]).is_file()
                else None,
            ),
            model=MODEL_ID,
            device=dict(node=str(node), owned=owned),
            threshold_policy="score >= threshold",
            offline=True,
        )

    @app.get("/images/<image_id>")
    def image(image_id):
        if image_id not in catalog:
            return jsonify(error=dict(code="image", message="Unknown image")), 404
        with (
            Image.open(catalog[image_id]["path"]) as source,
            ImageOps.exif_transpose(source) as oriented,
            oriented.convert("RGB") as rgb,
        ):
            output = io.BytesIO()
            rgb.save(output, format="PNG")
            output.seek(0)
        return send_file(output, mimetype="image/png", download_name="image.png")

    @app.post("/api/upload")
    def upload():
        if "image" not in request.files:
            raise ValueError("Choose an image to upload")
        incoming = request.files["image"]
        data = incoming.read(12 * 1024 * 1024 + 1)
        if not data or len(data) > 12 * 1024 * 1024:
            raise ValueError("Image must be nonempty and at most 12 MiB")
        validate_image(io.BytesIO(data))
        token = uuid.uuid4().hex
        path = uploads / (token + ".png")
        with (
            Image.open(io.BytesIO(data)) as source,
            ImageOps.exif_transpose(source) as oriented,
            oriented.convert("RGB") as rgb,
        ):
            rgb.save(path, format="PNG")
        row = dict(
            id="upload-" + token,
            label=Path(incoming.filename or "Uploaded image").name[:100],
            path=str(path),
            sha256=digest(path),
            provenance="Local upload, normalized PNG; no EXIF copied",
        )
        with lock:
            catalog[row["id"]] = row
        return jsonify(image={k: v for k, v in row.items() if k != "path"})

    def parameters():
        data = request.get_json()
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object")
        image_id = data.get("image_id")
        backend = data.get("backend", "cpu")
        model = data.get("model", MODEL_ID)
        threshold = data.get("threshold", 0.5)
        if not isinstance(image_id, str) or image_id not in catalog:
            raise ValueError("Unknown image ID")
        if backend not in ["cpu", "coral"]:
            raise ValueError("Unknown backend")
        if model != MODEL_ID:
            raise ValueError("Unknown model family")
        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, (float, int))
            or not math.isfinite(threshold)
            or not 0 <= threshold <= 1
        ):
            raise ValueError("Threshold must be between zero and one")
        path = Path(catalog[image_id]["path"])
        validate_image(path)
        return data, path, float(threshold), model, backend

    @app.post("/api/detect")
    @serial_operation
    def detect():
        data, path, threshold, model, backend = parameters()
        start = time.perf_counter()
        result = lab.detect(backend, path, threshold, model)
        return jsonify(
            results={backend: result},
            image_id=data["image_id"],
            request_wall_ms=(time.perf_counter() - start) * 1000,
        )

    @app.post("/api/compare")
    @serial_operation
    def compare():
        data, path, threshold, model, backend = parameters()
        start = time.perf_counter()
        # Keep one result if the other backend fails; never call CPU a Coral fallback.
        results = {}
        errors = {}
        for name in ["cpu", "coral"]:
            try:
                results[name] = lab.detect(name, path, threshold, model)
            except WorkerError as exc:
                errors[name] = dict(code=exc.code, message=str(exc))
        return jsonify(
            results=results,
            errors=errors,
            image_id=data["image_id"],
            request_wall_ms=(time.perf_counter() - start) * 1000,
        )

    @app.post("/api/load")
    @serial_operation
    def load():
        data = request.get_json() or {}
        backend = data.get("backend", "cpu")
        if backend not in lab.workers:
            raise ValueError("Unknown backend")
        return jsonify(
            identity=lab.workers[backend].request(
                "load", model=data.get("model", MODEL_ID)
            )
        )

    @app.post("/api/release")
    def release():
        lab.close()
        return jsonify(released=True)

    @app.get("/api/live/catalog")
    def live_catalog():
        return jsonify(presets=PRESETS, labels=labels(lab.config), model=MODEL_ID)

    @app.get("/api/live/status")
    def live_status():
        return jsonify(live.snapshot())

    @app.post("/api/live/start")
    def live_start():
        live.start(request.get_json())
        return jsonify(live.snapshot())

    @app.post("/api/live/update")
    def live_update():
        live.update(request.get_json())
        return jsonify(live.snapshot())

    @app.post("/api/live/stop")
    def live_stop():
        live.stop()
        return jsonify(live.snapshot())

    @app.get("/api/live/preview")
    def live_preview():
        after = request.args.get('after', type=int)
        frame = live.presentation(request.args.get('mode','live'), request.args.get('session'), after)
        if frame is None:
            return Response(status=204)
        jpeg, metadata = frame
        import json
        response = Response(jpeg, mimetype='image/jpeg')
        response.headers['X-Lab-Frame'] = json.dumps(metadata,separators=(',',':'),ensure_ascii=True)
        return response

    @app.get("/api/live/frame/<int:sequence>")
    def live_frame(sequence):
        with live.lock:
            found = next((frame for frame in live.frames if frame[0] == sequence), None)
        if found is None:
            return jsonify(error=dict(code="expired_frame", message="Frame expired; request latest result")), 410
        return send_file(io.BytesIO(found[1]), mimetype="image/jpeg")

    return app
