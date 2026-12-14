"""Owned remuxer, bounded GOP ring, and finite HTTP fragment pulls.

No inference imports, per-request subprocesses, RTSP proxy, or streaming writes.
The sole ingestion thread always drains FFmpeg independently of viewer sockets.
"""
from collections import deque
import json
import os
from pathlib import Path
import secrets
import selectors
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from .mp4 import StreamParser, MAX_BOX

MAX_MEDIA = 8 * 1024 * 1024
MAX_FRAGMENTS = 120
MAX_SECONDS = 12
VIEWER_IDLE = 15
VIEWER_LIFETIME = 600
SOCKET_TIMEOUT = 3
CONNECTION_LIFETIME = 5
STARTUP_TIMEOUT = 20
FRAME_TIMEOUT = 8


def source_url(value):
    try:
        url = urlsplit(value)
        if (len(value) > 2048 or any(c.isspace() or ord(c) < 32 for c in value)
                or url.scheme != 'rtsp' or not url.hostname or not url.path.strip('/')
                or url.fragment or url.port is not None and url.port < 1):
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError('Invalid server-side RTSP source') from None
    return value


def command(source):
    return ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-rtsp_transport', 'tcp', '-timeout', '4000000', '-i', source,
            '-map', '0:v:0', '-an', '-sn', '-dn', '-c:v', 'copy',
            '-map_metadata', '-1', '-map_chapters', '-1',
            '-movflags', '+empty_moov+default_base_moof+frag_keyframe+negative_cts_offsets+skip_trailer',
            '-frag_duration', '200000', '-flush_packets', '1', '-f', 'mp4', 'pipe:1']


class RequestError(Exception):
    def __init__(self, status, code, message=None):
        self.status, self.code, self.message = status, code, message or code.replace('_', ' ')


# A finishing response and the next sequential response may overlap. These
# budgets are global across leases/generations, including evicted payloads.
MAX_RESPONSES = 2
MAX_INFLIGHT = MAX_BOX


class ResponseOwner:
    def __init__(self, identity, token, generation, kind, cursor, data, headers):
        self.identity, self.token, self.generation = identity, token, generation
        self.kind, self.cursor, self.data, self.headers = kind, cursor, data, headers


class Store:
    def __init__(self, clock=time.monotonic):
        self.lock = threading.RLock()
        self.clock = clock
        self.created = clock()
        self.items = deque()
        self.bytes = 0
        self.sequence = 0
        self.init = b''
        self.config = None
        self.error = None
        self.viewer = None
        self.responses = {}
        self.response_sequence = 0
        self.inflight_bytes = 0
        self.evicted_gops = 0

    def publish(self, parser, item):
        with self.lock:
            self.init, self.config = parser.init, parser.config
            if self.error:
                raise ValueError('Media store failed')
            if len(item.data) > MAX_BOX:
                self.fail('Fragment exceeds byte limit')
                raise ValueError(self.error)
            if not self.items and not item.random_access:
                return
            self.sequence += 1
            self.items.append((self.sequence, item))
            self.bytes += len(item.data)
            while (self.bytes > MAX_MEDIA or len(self.items) > MAX_FRAGMENTS
                   or item.end-self.items[0][1].start > MAX_SECONDS*self.config.timescale):
                # Drop a complete oldest GOP, never individual reference pictures.
                boundary = next((i for i, (_, f) in enumerate(self.items)
                                 if i and f.random_access), None)
                if boundary is None:
                    self.fail('Individual GOP exceeds experiment bounds')
                    raise ValueError(self.error)
                for _ in range(boundary):
                    self.bytes -= len(self.items.popleft()[1].data)
                self.evicted_gops += 1

    def fail(self, message):
        with self.lock:
            self.error = message
            self.items.clear()
            self.bytes = 0

    def ready(self):
        return self.config is not None and bool(self.items) and not self.error

    def expire(self):
        if self.viewer and (self.clock()-self.viewer['last'] > VIEWER_IDLE
                            or self.clock()-self.viewer['started'] > VIEWER_LIFETIME):
            self.viewer = None

    def authenticate(self, token, generation=None):
        self.expire()
        if not self.viewer or not secrets.compare_digest(self.viewer['token'], token or ''):
            raise RequestError(410, 'lease_expired')
        if generation is not None and generation != self.viewer['generation']:
            raise RequestError(409, 'stale_generation')
        self.viewer['last'] = self.clock()

    def anchor(self):
        if not self.ready():
            raise RequestError(503, 'media_unavailable', self.error or 'Waiting for initialization and IDR')
        edge = max(f.pts_end for _, f in self.items)/self.config.timescale
        points = [(n, f) for n, f in self.items if f.random_access]
        # A little pre-roll when available, without starting at the retention tail.
        suitable = [(n, f) for n, f in points if f.pts_start/self.config.timescale <= edge-.35]
        return (suitable or points)[-1][0]-1

    def claim(self):
        with self.lock:
            self.expire()
            if self.viewer:
                raise RequestError(409, 'viewer_in_use')
            after = self.anchor()
            token = secrets.token_hex(24)
            self.viewer = dict(token=token, last=self.clock(), started=self.clock(),
                               generation=0, anchor=after, previous_generation=None)
            return dict(token=token, after=after, **self.info())

    def resync(self, token, generation):
        with self.lock:
            self.authenticate(token)
            current = self.viewer['generation']
            if generation == current:
                after = self.anchor()
                self.viewer.update(generation=current+1, previous_generation=current, anchor=after)
            elif generation != self.viewer['previous_generation']:
                raise RequestError(409, 'stale_generation')
            # Idempotent retry after a lost resync response does not advance twice.
            return dict(after=self.viewer['anchor'], **self.info())

    def release(self, token, generation):
        with self.lock:
            self.expire()
            if self.viewer and secrets.compare_digest(self.viewer['token'], token or ''):
                if generation != self.viewer['generation']:
                    raise RequestError(409, 'stale_generation')
                self.viewer = None

    def next(self, after):
        with self.lock:
            if not self.ready():
                raise RequestError(503, 'media_unavailable', self.error or 'No decodable media')
            if after > self.sequence:
                raise RequestError(409, 'cursor_ahead')
            if after < self.items[0][0]-1:
                raise RequestError(409, 'cursor_expired')
            return next(((n, f) for n, f in self.items if n > after), None)

    def reserve(self, token, generation, kind, after=None):
        with self.lock:
            self.authenticate(token, generation)
            if not self.ready():
                raise RequestError(503, 'media_unavailable')
            headers = {'X-MSE-Generation': generation}
            if kind == 'init':
                data = self.init
            else:
                found = self.next(after)
                if found is None:
                    return None
                sequence, item = found
                data = item.data
                headers.update({'X-MSE-Sequence': sequence,
                                'X-MSE-Live-Edge': self.info()['live_edge'],
                                'X-MSE-Start-PTS': item.pts_start/self.config.timescale,
                                'X-MSE-Random-Access': int(item.random_access)})
            duplicate = any(r.token == token and r.generation == generation and
                            r.kind == kind and r.cursor == after for r in self.responses.values())
            if duplicate or len(self.responses) >= MAX_RESPONSES or self.inflight_bytes+len(data) > MAX_INFLIGHT:
                raise RequestError(409, 'request_in_progress', 'Outstanding response budget; retry this request')
            self.response_sequence += 1
            response = ResponseOwner(self.response_sequence, token, generation, kind, after, data, headers)
            self.responses[response.identity] = response
            self.inflight_bytes += len(data)
            return response

    def finish(self, response):
        with self.lock:
            if self.responses.get(response.identity) is response:
                self.inflight_bytes -= len(response.data)
                del self.responses[response.identity]
                response.data = b''
            # No lease/generation mutations: stale cleanup cannot affect new work.

    def info(self):
        with self.lock:
            cfg = self.config
            self.expire()
            return dict(state='failed' if self.error else 'ready' if self.ready() else 'starting',
                        error=self.error, codec=cfg.codec if cfg else None,
                        width=cfg.width if cfg else None, height=cfg.height if cfg else None,
                        media_bytes=self.bytes, fragments=len(self.items), sequence=self.sequence,
                        retained_first=self.items[0][0] if self.items else None,
                        retained_last=self.items[-1][0] if self.items else None,
                        recovery_generation=self.viewer['generation'] if self.viewer else None,
                        elapsed_ms=round((self.clock()-self.created)*1000, 3),
                        outstanding_responses=len(self.responses), inflight_media_bytes=self.inflight_bytes,
                        evicted_gops=self.evicted_gops, viewer=bool(self.viewer),
                        live_edge=max((f.pts_end for _, f in self.items), default=0)/cfg.timescale if cfg else 0,
                        remux_pid=getattr(self, 'pid', None))

    def diagnostic(self, error, endpoint, cursor):
        with self.lock:
            info = self.info()
            return dict(code=error.code, message=error.message, endpoint=endpoint,
                        requested_cursor=cursor,
                        **{k: info[k] for k in ('retained_first', 'retained_last',
                                               'recovery_generation', 'elapsed_ms')})


class Remuxer:
    def __init__(self, source, store, popen=subprocess.Popen):
        self.source, self.store, self.popen = source_url(source), store, popen
        self.stop_event = threading.Event()
        self.process_lock = threading.Lock()
        self.process = None
        self.thread = None
        self.ready_event = threading.Event()

    def start(self):
        try:
            self.process = self.popen(command(self.source), stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      start_new_session=True, bufsize=0)
        except OSError:
            self.store.error = 'FFmpeg could not start'
            raise RuntimeError(self.store.error) from None
        self.store.pid = self.process.pid
        self.thread = threading.Thread(target=self.run, name='mse-remux-reader', daemon=True)
        self.thread.start()
        if not self.ready_event.wait(STARTUP_TIMEOUT) or not self.store.ready():
            problem = self.store.error or 'Remux startup deadline exceeded'
            self.stop()
            raise RuntimeError(problem)

    def terminate(self):
        with self.process_lock:
            p = self.process
            if p is None:
                return
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    p.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    p.wait(timeout=1)
            else:
                p.wait(timeout=1)

    def run(self):
        parser = StreamParser()
        last = time.monotonic()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(self.process.stdout, selectors.EVENT_READ)
                while not self.stop_event.is_set():
                    deadline = FRAME_TIMEOUT if self.store.ready() else STARTUP_TIMEOUT
                    if time.monotonic()-last > deadline:
                        raise TimeoutError()
                    if not selector.select(.2):
                        continue
                    chunk = os.read(self.process.stdout.fileno(), 65536)
                    if not chunk:
                        parser.finish()
                        raise EOFError()
                    for item in parser.feed(chunk):
                        last = time.monotonic()
                        self.store.publish(parser, item)
                        if self.store.ready():
                            self.ready_event.set()
        except Exception:
            if not self.stop_event.is_set():
                # Do not relay FFmpeg stderr, source URLs, or exception arguments.
                with self.store.lock:
                    if not self.store.error:
                        self.store.fail('Remux input ended, stalled, or failed validation; restart required')
        finally:
            try:
                self.terminate()
            finally:
                self.ready_event.set()

    def stop(self):
        self.stop_event.set()
        self.terminate()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(4)
            if self.thread.is_alive():
                raise RuntimeError('Remux reader cleanup deadline exceeded')
        if self.process and self.process.stdout:
            self.process.stdout.close()
        with self.store.lock:
            self.store.viewer = None
            self.store.fail(self.store.error or 'Experiment stopped')


STATIC = Path(__file__).parent


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'  # Finite response, then close; no streaming socket queue.

    def log_message(self, *_):
        pass  # No URLs, tokens, camera metadata or untrusted request text in logs.

    def reply(self, status, body=b'', content_type='application/json', extra=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self' blob:; frame-ancestors 'none'")
        for key, value in (extra or {}).items():
            self.send_header(key, str(value))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        store = self.server.store
        token = self.headers.get('X-MSE-Viewer', '')
        owner = None
        cursor = None
        endpoint = 'unknown'
        try:
            parsed = urlsplit(self.path)
            allowed = ('/', '/player.js', '/append.js', '/session.js', '/style.css',
                       '/api/status', '/api/open', '/api/resync', '/api/close', '/api/init', '/api/fragment')
            if parsed.path in allowed:
                endpoint = parsed.path
            if len(self.path) > 512 or parsed.scheme or parsed.netloc:
                raise RequestError(400, 'invalid_request')
            if (self.headers.get('Transfer-Encoding') or
                    self.headers.get('Content-Length', '0') != '0'):
                raise RequestError(400, 'invalid_request')
            if self.command == 'POST':
                origin = self.headers.get('Origin')
                if origin and urlsplit(origin).netloc != self.headers.get('Host'):
                    raise RequestError(403, 'origin_rejected')
                if parsed.query:
                    raise RequestError(400, 'invalid_request')
                if endpoint == '/api/open':
                    return self.reply(200, json.dumps(store.claim()).encode())
                gen = self.read_generation()
                if endpoint == '/api/resync':
                    return self.reply(200, json.dumps(store.resync(token, gen)).encode())
                if endpoint == '/api/close':
                    store.release(token, gen)
                    return self.reply(204)
                raise RequestError(404, 'unknown_endpoint')
            if endpoint in ('/', '/player.js', '/append.js', '/session.js', '/style.css'):
                if parsed.query:
                    raise RequestError(400, 'invalid_request')
                name, kind = {'/': ('index.html', 'text/html; charset=utf-8'),
                              '/player.js': ('player.js', 'text/javascript'),
                              '/append.js': ('append.js', 'text/javascript'),
                              '/session.js': ('session.js', 'text/javascript'),
                              '/style.css': ('style.css', 'text/css')}[endpoint]
                return self.reply(200, (STATIC/name).read_bytes(), kind)
            if endpoint == '/api/status' and not parsed.query:
                return self.reply(200, json.dumps(store.info()).encode())
            if endpoint not in ('/api/init', '/api/fragment'):
                raise RequestError(404, 'unknown_endpoint')
            gen = self.read_generation()
            if endpoint == '/api/init':
                if parsed.query:
                    raise RequestError(400, 'invalid_request')
                owner = store.reserve(token, gen, 'init')
            else:
                query = parse_qs(parsed.query, strict_parsing=True, max_num_fields=1)
                if set(query) != {'after'} or len(query['after']) != 1:
                    raise RequestError(400, 'invalid_request')
                raw = query['after'][0]
                if not raw.isascii() or not raw.isdecimal() or len(raw) > 12:
                    raise RequestError(400, 'invalid_request')
                cursor = int(raw)
                owner = store.reserve(token, gen, 'fragment', cursor)
            if owner is None:
                return self.reply(204, extra={'X-MSE-Generation': gen})
            return self.reply(200, owner.data, 'video/mp4', owner.headers)
        except (RequestError, ValueError, UnicodeError) as exc:
            error = exc if isinstance(exc, RequestError) else RequestError(400, 'invalid_request')
            try:
                self.reply(error.status, json.dumps(dict(error=store.diagnostic(error, endpoint, cursor))).encode())
            except OSError:
                pass
        except (OSError, TimeoutError):
            pass  # Transport failure does not surrender the viewer lease.
        finally:
            if owner is not None:
                store.finish(owner)

    def read_generation(self):
        raw = self.headers.get('X-MSE-Generation', '')
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 12:
            raise RequestError(400, 'invalid_request', 'Expected recovery generation')
        return int(raw)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 8

    def __init__(self, address, store):
        self.store = store
        self.slots = threading.BoundedSemaphore(8)
        self.connections = {}
        self.connections_lock = threading.Lock()
        super().__init__(address, Handler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(SOCKET_TIMEOUT)
        def expire():
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()
        timer = threading.Timer(CONNECTION_LIFETIME, expire)
        timer.daemon = True
        with self.connections_lock:
            self.connections[connection] = timer
        timer.start()
        return connection, address

    def shutdown_request(self, request):
        with self.connections_lock:
            timer = self.connections.pop(request, None)
        if timer:
            timer.cancel()
        super().shutdown_request(request)

    def server_close(self):
        super().server_close()
        with self.connections_lock:
            active = list(self.connections)
        for connection in active:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.shutdown_request(connection)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, *_):
        pass
