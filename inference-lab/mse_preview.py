"""Run a finite, independent RTSP-to-MSE experiment; never imports inference."""
import argparse
import os
import signal
import threading

from mse_poc.server import Remuxer, Server, Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8091)
    parser.add_argument('--seconds', type=int, default=600, choices=range(1, 901), metavar='1..900')
    args = parser.parse_args()
    store = Store()
    # Keep credentials out of command-line history and HTTP input/output.
    remux = Remuxer(os.environ.get('MSE_RTSP_SOURCE', 'rtsp://bird-lab:8555/birdtest'), store)
    server = Server((args.host, args.port), store)
    deadline = None
    serving = threading.Event()

    def stop(*_):
        remux.stop_event.set()
        if serving.is_set():
            threading.Thread(target=server.shutdown, daemon=True).start()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    try:
        print('MSE experiment: waiting for RTSP initialization and IDR', flush=True)
        remux.start()
        if remux.stop_event.is_set():
            return
        deadline = threading.Timer(args.seconds, stop)
        deadline.daemon = True
        deadline.start()
        print(f'MSE experiment ready: http://{args.host}:{args.port}/ (finite {args.seconds}s)', flush=True)
        serving.set()
        server.serve_forever(poll_interval=.2)
    except RuntimeError as exc:
        print(str(exc), flush=True)
        return 1
    finally:
        if deadline:
            deadline.cancel()
        remux.stop()
        server.server_close()
        print('MSE experiment stopped; owned FFmpeg reaped', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
