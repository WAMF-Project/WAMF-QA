"""Controlled protocol failures for ordinary tests; no inference imports."""

import json
import ctypes
import signal
import os
import sys
import time

ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0)
print(json.dumps(dict(id=0, ok=True, ready=True, uid=os.getuid())), flush=True)
for line in sys.stdin:
    request = json.loads(line)
    action = request["action"]
    if action == "sleep":
        print("{", end="", flush=True)
        time.sleep(10)
    if action == "exit":
        os._exit(23)
    if action == "bad_json":
        print("not JSON", flush=True)
        continue
    print(
        json.dumps(
            dict(
                id=request["id"] + (1 if action == "bad_id" else 0),
                ok=True,
                result=dict(action=action, pid=os.getpid()),
            )
        ),
        flush=True,
    )
    if action == "shutdown":
        break
