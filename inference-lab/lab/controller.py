"""A bounded structured interface to persistent runtime-specific workers."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
import os
import selectors
import signal
import subprocess
import threading
import time
import uuid

from lab.config import ROOT, LOCAL, STATE, settings


# Linux parent-death signals track the creating thread, not just its process.
# A Flask request thread ends after its response. Spawn through one lasting owner
# thread so persistent workers survive requests and still die with the UI process.
_SPAWNER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inference-owner")


class WorkerError(RuntimeError):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


class WorkerClient:
    def __init__(self, backend, config=None):
        if backend not in ["cpu", "coral"]:
            raise WorkerError("backend", "Unknown backend")
        self.backend = backend
        self.config = config or settings()
        self.process = None
        self.buffer = b""
        self.lock = threading.RLock()
        self.sequence = 0
        self.startup_ms = None
        self.last_error = None
        self.log_path = None

    def _read(self, timeout):
        deadline = time.monotonic() + timeout
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while b"\n" not in self.buffer:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise WorkerError(
                        "worker_timeout", f"{self.backend} worker exceeded {timeout}s"
                    )
                chunk = os.read(self.process.stdout.fileno(), 65536)
                if not chunk:
                    self.process.wait(timeout=1)
                    raise WorkerError(
                        "worker_exit",
                        f"{self.backend} worker exited with status {self.process.returncode}",
                        dict(exitcode=self.process.returncode),
                    )
                self.buffer += chunk
                if len(self.buffer) > 4 * 1024 * 1024:
                    raise WorkerError(
                        "worker_protocol", "Worker response exceeds limit"
                    )
            line, self.buffer = self.buffer.split(b"\n", 1)
        try:
            return json.loads(line)
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise WorkerError("worker_protocol", "Invalid worker JSON") from exc

    def command(self):
        return [
            self.config[self.backend + "_python"],
            "-B",
            "-u",
            str(ROOT / "inference-lab/worker.py"),
            "--backend",
            self.backend,
            "--config",
            json.dumps(self.config),
            "--parent",
            str(os.getpid()),
        ]

    def _start(self):
        STATE.mkdir(exist_ok=True)
        logs = STATE / "logs"
        logs.mkdir(exist_ok=True)
        self.log_path = logs / f"{self.backend}-{uuid.uuid4().hex}.stderr"
        env = dict(
            PATH=os.defpath,
            LANG="C.UTF-8",
            TMPDIR=str(LOCAL / "tmp"),
            PYTHONDONTWRITEBYTECODE="1",
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS=str(self.config["threads"]),
        )
        started = time.perf_counter()
        with self.log_path.open("wb") as log:
            self.process = _SPAWNER.submit(
                subprocess.Popen,
                self.command(),
                cwd=ROOT,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                start_new_session=True,
            ).result()
        self.buffer = b""
        ready = self._read(self.config["timeout_s"])
        if ready.get("id") != 0 or not ready.get("ready"):
            raise WorkerError("worker_protocol", "Missing startup handshake")
        self.startup_ms = (time.perf_counter() - started) * 1000
        self.uid = ready["uid"]

    def _terminate(self):
        process = self.process
        if process is not None:
            if process.poll() is None:
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            with suppress(OSError):
                process.stdin.close()
            process.stdout.close()
        self.process = None
        self.buffer = b""

    def request(self, action, timeout=None, **payload):
        with self.lock:
            try:
                if self.process is None or self.process.poll() is not None:
                    self._terminate()
                    self._start()
                self.sequence += 1
                request = dict(id=self.sequence, action=action, **payload)
                self.process.stdin.write(
                    (json.dumps(request, allow_nan=False) + "\n").encode()
                )
                self.process.stdin.flush()
                response = self._read(
                    self.config["timeout_s"] if timeout is None else timeout
                )
                if response.get("id") != self.sequence:
                    raise WorkerError(
                        "worker_protocol", "Mismatched worker response ID"
                    )
                if not response.get("ok"):
                    error = response.get("error", {})
                    raise WorkerError(
                        error.get("code", "worker_error"),
                        error.get("message", "Worker failed"),
                        error,
                    )
                self.last_error = None
                return response["result"]
            except WorkerError as exc:
                if exc.code == "worker_exit" and self.log_path is not None:
                    exc.details["stderr_tail"] = self.log_path.read_text(
                        errors="replace"
                    )[-2000:]
                self.last_error = dict(
                    code=exc.code, message=str(exc), details=exc.details
                )
                if exc.code in ["worker_timeout", "worker_exit", "worker_protocol"]:
                    self._terminate()
                raise
            except (OSError, ValueError) as exc:
                self._terminate()
                raise WorkerError("worker_transport", str(exc)) from exc

    def close(self):
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                try:
                    self.request("shutdown", timeout=2)
                    self.process.wait(timeout=2)
                except (WorkerError, subprocess.TimeoutExpired):
                    pass
            self._terminate()


class Laboratory:
    def __init__(self, config=None):
        self.config = config or settings()
        self.lock = threading.RLock()
        self.live = None
        self.workers = {
            name: WorkerClient(name, self.config) for name in ["cpu", "coral"]
        }

    def detect(self, backend, path, threshold, model):
        if backend not in self.workers:
            raise WorkerError("backend", "Unknown backend")
        with self.lock:
            return self.workers[backend].request(
                "detect", path=str(path), threshold=threshold, model=model
            )

    def compare(self, path, threshold, model):
        with self.lock:
            return {
                name: self.detect(name, path, threshold, model)
                for name in ["cpu", "coral"]
            }

    def close_workers(self):
        with self.lock:
            for worker in self.workers.values():
                worker.close()

    def close(self):
        if self.live is not None:
            self.live.stop()
        self.close_workers()
