import logging
import signal

from waitress import create_server

from .web import create_app
from .streams import close_publishers


def main():
    logging.basicConfig(level=logging.INFO)
    app = create_app()
    publishers = app.extensions['publishers']

    def shutdown(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    server = None
    try:
        server = create_server(app, host='0.0.0.0', port=8080, threads=4)
        server.run()
    finally:
        try:
            close_publishers(publishers)
        finally:
            if server is not None:
                server.close()


if __name__ == '__main__':
    main()
