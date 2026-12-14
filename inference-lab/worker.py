"""One owned persistent inference process. Newline JSON only on stdout."""

import argparse
import ctypes
import json
import os
import resource
import signal
import sys
import traceback


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["cpu", "coral"], required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--parent", type=int, required=True)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if (
        os.getppid() != args.parent
        or ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) != 0
        or os.getppid() != args.parent
    ):
        raise RuntimeError("Worker parent disappeared")
    from lab.engine import Detector, LabError, device_state, memory, device_fds
    from lab.config import MODEL_ID

    config = json.loads(args.config)
    model = None
    print(
        json.dumps(dict(id=0, ok=True, ready=True, pid=os.getpid(), uid=os.getuid())),
        flush=True,
    )
    try:
        for line in sys.stdin:
            request = {}
            try:
                request = json.loads(line)
                action = request["action"]
                if action in ["load", "detect"]:
                    model_id = request.get("model", MODEL_ID)
                    if model is not None and model.model_id != model_id:
                        model.close()
                        model = None
                    if model is None:
                        model = Detector(args.backend, model_id, config)
                    result = (
                        model.identity
                        if action == "load"
                        else model.detect(
                            request["path"], request.get("threshold", 0.5),
                            request.get("raw_size"), request.get("region"), request.get("prepared")
                        )
                    )
                elif action == "diagnostics":
                    result = dict(
                        loaded=model is not None,
                        identity=model.identity if model else None,
                        memory=memory(),
                        device=device_state(),
                        own_device_fds=device_fds(),
                        pid=os.getpid(),
                        uid=os.getuid(),
                        runtime=dict(
                            python=sys.version.split()[0],
                            numpy=__import__("numpy").__version__,
                            litert=__import__(
                                "importlib.metadata", fromlist=["version"]
                            ).version("ai-edge-litert"),
                        ),
                    )
                elif action == "unload":
                    result = model.close() if model else dict(loaded=False)
                    model = None
                elif action == "shutdown":
                    result = model.close() if model else dict(loaded=False)
                    model = None
                    print(
                        json.dumps(
                            dict(id=request["id"], ok=True, result=result),
                            allow_nan=False,
                        ),
                        flush=True,
                    )
                    break
                else:
                    raise LabError("protocol", "Unknown worker action")
                response = dict(id=request["id"], ok=True, result=result)
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                response = dict(
                    id=request.get("id"),
                    ok=False,
                    error=dict(
                        code=getattr(exc, "code", "worker_error"),
                        type=type(exc).__name__,
                        message=str(exc),
                    ),
                )
            print(json.dumps(response, allow_nan=False), flush=True)
    finally:
        if model is not None:
            model.close()


if __name__ == "__main__":
    main()
