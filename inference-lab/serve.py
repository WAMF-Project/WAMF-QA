"""Desktop laboratory server. No reloader, authentication, database or RTSP."""

import argparse
import atexit
import signal
import threading

from werkzeug.serving import make_server
from lab.web import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    app = create_app()
    lab = app.extensions["laboratory"]
    atexit.register(lab.close)
    if args.host in ["127.0.0.1", "localhost"]:
        app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
    server = make_server(args.host, args.port, app, threaded=True)

    def stop(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig in [signal.SIGTERM, signal.SIGINT]:
        signal.signal(sig, stop)
    print(f"Inference laboratory: http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    finally:
        lab.close()
        server.server_close()


if __name__ == "__main__":
    main()
