"""Fixed stream configuration and shutdown; each Publisher owns its own process."""
import logging
import os
import re
from urllib.parse import urlsplit

from .publisher import Publisher


def validate_publishers(publishers):
    if not publishers:
        raise ValueError('Configure at least one stream.')
    destinations = set()
    directory = next(iter(publishers.values())).directory
    for stream_id, publisher in publishers.items():
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', stream_id):
            raise ValueError('Invalid stream ID.')
        parsed = urlsplit(publisher.target)
        if (parsed.scheme != 'rtsp' or not parsed.hostname
                or not re.fullmatch(r'/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*', parsed.path)
                or parsed.query or parsed.fragment):
            raise ValueError('Each stream needs an RTSP host and a simple, fixed path.')
        destination = (parsed.hostname.lower(), parsed.port or 554, parsed.path)
        if destination in destinations:
            raise ValueError('Streams must have unique RTSP destinations.')
        destinations.add(destination)
        if publisher.directory != directory:
            raise ValueError('Streams must share the video directory.')
    return publishers


def configured_publishers():
    directory = os.getenv('VIDEO_DIR', '/videos')
    targets = {
        'birdtest': os.getenv('MEDIAMTX_URL', 'rtsp://mediamtx:8554/birdtest'),
        'birdtest2': os.getenv('MEDIAMTX_URL_2', 'rtsp://mediamtx:8554/birdtest2'),
    }
    return validate_publishers({key: Publisher(directory, target) for key, target in targets.items()})


def close_publishers(publishers):
    # Continue cleaning up the other feed even if one process cannot be stopped.
    error = None
    for stream_id, publisher in publishers.items():
        try:
            publisher.close()
        except Exception as exc:
            logging.getLogger(__name__).exception('Could not close stream %s.', stream_id)
            error = error or exc
    if error is not None:
        raise error
