"""Finite, stdlib-only supervisor for the approved go2rtc QA experiment.

go2rtc serves media and static files without login for temporary trusted-LAN QA. This control endpoint
accepts only bounded measurement/start/finish messages, never proxies media.
"""
import argparse
import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import tarfile
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.request import build_opener, ProxyHandler

VERSION = '1.10.0'
COMMIT = 'e220416fd477324be6d4e85491b1b2903a8bf4ee'
ARCHIVE_SHA = '345d02a82ccd36028d98ef821cdc50cedabe919710c0d7506a86ed0e397d179b'
PLAYER_SHA = '3fc4141c0a1540f02b13c9d3a23619ca3886a6d3f021ac8d7454f118796e88fa'
URL = f'https://github.com/AlexxIT/go2rtc/releases/download/v{VERSION}/go2rtc_linux_amd64.tar.gz'
SOURCE = 'rtsp://bird-lab:8555/birdtest#media=video#backchannel=0'
MAX_BODY = 1024 * 1024
MAX_LOG = 2 * 1024 * 1024
MAX_SAMPLES = 220
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LAN_ADDRESS = '192.168.1.98'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value, limit=None):
    # Atomic replace is limited to this run's bounded current-state files.
    temp = path.with_suffix(path.suffix + '.tmp')
    data = json.dumps(value, indent=2 if limit is None else None, ensure_ascii=False, allow_nan=False) + '\n'
    if limit is not None and len(data.encode()) > limit:
        raise ValueError('stored evidence size limit')
    temp.write_text(data)
    os.replace(temp, path)


def command(args, timeout=8, check=True):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=check)


def systemctl(*args, check=True):
    return command(['systemctl', '--user', *args], check=check)


def free_port(port, address='127.0.0.1'):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((address, port))


def network_endpoints(api_port, control_port, client_api_port=None, client_control_port=None, mode='ssh'):
    """Explicit exposure/mapping; never trust request Origin/Host as config."""
    if mode not in ('ssh', 'lan'):
        raise ValueError('unknown delivery mode')
    if mode == 'lan' and (client_api_port is not None or client_control_port is not None):
        raise ValueError('client forwarding ports are SSH-only; direct LAN uses listener ports')
    client_api_port = api_port if client_api_port is None else client_api_port
    client_control_port = control_port if client_control_port is None else client_control_port
    if not all(isinstance(p, int) and 1024 <= p <= 65535 for p in
               (api_port, control_port, client_api_port, client_control_port)):
        raise ValueError('listener and client ports must be 1024–65535')
    if api_port == control_port or client_api_port == client_control_port:
        raise ValueError('API and control ports must differ on each host')
    address = LAN_ADDRESS if mode == 'lan' else '127.0.0.1'
    browser_origin = f'http://{address}:{client_api_port}'
    control_origin = f'http://{address}:{client_control_port}'
    ssh = ('ssh -N -o ExitOnForwardFailure=yes -o ControlMaster=no -o ControlPath=none '
           '-o ServerAliveInterval=15 -o ServerAliveCountMax=2 '
           f'-L 127.0.0.1:{client_api_port}:127.0.0.1:{api_port} '
           f'-L 127.0.0.1:{client_control_port}:127.0.0.1:{control_port} ian@bird-lab')
    return {'mode': mode, 'listen_address': address, 'server_api_port': api_port, 'server_control_port': control_port,
            'client_api_port': client_api_port, 'client_control_port': client_control_port,
            'browser_origin': browser_origin, 'browser_url': browser_origin + '/',
            'control_origin': control_origin,
            'websocket_url': f'ws://{address}:{client_api_port}/api/ws?src=qa_preview',
            'ssh_command': ssh if mode == 'ssh' else None}


def validate_client(mode, address):
    if mode == 'ssh':
        if address is not None:
            raise ValueError('--allowed-client is for direct LAN mode only')
        return None
    if address is None:
        raise ValueError('direct LAN requires --allowed-client WINDOWS_IPV4')
    try:
        ip = ipaddress.IPv4Address(address)
    except ipaddress.AddressValueError as error:
        raise ValueError('allowed client must be a literal IPv4 address') from error
    subnet = ipaddress.IPv4Network(LAN_ADDRESS + '/24', strict=False)
    if ip not in subnet or ip in (subnet.network_address, subnet.broadcast_address, ipaddress.IPv4Address(LAN_ADDRESS)):
        raise ValueError('allowed client must be a different unicast host on Bird-Lab LAN /24')
    return str(ip)


def preflight(api_port, control_port, address='127.0.0.1'):
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'AMD64') or os.getuid() == 0:
        raise RuntimeError('requires unprivileged native Linux AMD64')
    for program in ('systemctl', 'systemd-run', 'ss'):
        if not shutil.which(program):
            raise RuntimeError('missing prerequisite: ' + program)
    if api_port == control_port:
        raise RuntimeError('ports must differ')
    for port in (api_port, control_port):
        free_port(port, address)
    # A degraded manager can still support a transient unit; fail if bus absent.
    manager = systemctl('show-environment').returncode == 0
    publishers = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = (proc / 'cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        if any(b'inference-lab/worker.py' in arg for arg in args):
            raise RuntimeError('inference worker present; stop inference before evaluation')
        if args and Path(os.fsdecode(args[0])).name == 'ffmpeg' and b'/videos/birds-720p30-gop30-20min.mp4' in args:
            if b'-c:v' not in args or args[args.index(b'-c:v')+1] != b'copy':
                raise RuntimeError('publisher is not using approved stream copy')
            publishers.append(int(proc.name))
    if len(publishers) != 1:
        raise RuntimeError('expected exactly one existing approved source publisher; configuration was not changed')
    if digest(HERE / 'upstream/video-rtc.js') != PLAYER_SHA:
        raise RuntimeError('pinned upstream player digest mismatch')
    return {'unprivileged_uid': os.getuid(), 'user_manager_accessible': manager,
            'publisher_pids': publishers, 'publisher_configuration_changed': False,
            'source_conditions': 'existing camera-like 720p30/no-B/one-second-GOP source; actual MIME/dimensions checked in browser'}


def prepare_binary(cache, run):
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    cache.chmod(0o700)
    archive = cache / 'go2rtc_linux_amd64.tar.gz'
    prior = cache / 'archive.download'
    if not archive.exists() and prior.exists():
        if digest(prior) != ARCHIVE_SHA:
            raise RuntimeError('existing download digest mismatch; preserving failed artifact')
        prior.replace(archive)
    if not archive.exists():
        partial = cache / ('partial-' + secrets.token_hex(6))
        started = time.monotonic()
        with urlopen(URL, timeout=20) as response, partial.open('xb') as output:
            total = 0
            while chunk := response.read(128 * 1024):
                total += len(chunk)
                if total > 20 * 1024 * 1024 or time.monotonic() - started > 90:
                    raise RuntimeError('bounded binary download exceeded')
                output.write(chunk)
        if digest(partial) != ARCHIVE_SHA:
            raise RuntimeError('download SHA-256 mismatch; partial artifact preserved')
        partial.replace(archive)
    if digest(archive) != ARCHIVE_SHA:
        raise RuntimeError('cached archive SHA-256 mismatch')
    binary = run / 'go2rtc_linux_amd64'
    with tarfile.open(archive, 'r:gz') as source:
        members = source.getmembers()
        if len(members) != 1:
            raise RuntimeError('unexpected archive member count')
        member = members[0]
        if member.name != 'go2rtc_linux_amd64' or not member.isfile() or not 0 < member.size <= 32 * 1024 * 1024:
            raise RuntimeError('unsafe/unexpected archive member')
        with source.extractfile(member) as incoming, binary.open('xb') as output:
            shutil.copyfileobj(incoming, output)
    binary.chmod(0o700)
    header = binary.read_bytes()[:20]
    if header[:6] != b'\x7fELF\x02\x01' or struct.unpack('<H', header[18:20])[0] != 62:
        raise RuntimeError('not a native AMD64 ELF')
    version = command([str(binary), '--version'], timeout=5).stdout.strip()
    if '1.10.0' not in version or 'e220416' not in version:
        raise RuntimeError('unexpected binary version/commit')
    identity = {'release': VERSION, 'source_commit': COMMIT, 'url': URL,
                'archive_sha256': ARCHIVE_SHA, 'binary_sha256': digest(binary),
                'version_output': version, 'player_sha256': PLAYER_SHA,
                'provenance_limit': 'GitHub asset digest, not detached signature/reproducible-build proof'}
    write_json(run / 'binary-identity.json', identity)
    return binary


def configuration(public, port, address='127.0.0.1', restream_port=None):
    # Unauthenticated access is authorised only for this temporary trusted-LAN QA.
    config = {'app': {'modules': ['api', 'ws', 'rtsp', 'mp4']},
              'api': {'listen': f'{address}:{port}', 'static_dir': str(public), 'allow_paths': ['/', '/api/ws']},
              'rtsp': {'listen': ''}, 'streams': {'qa_preview': SOURCE}, 'log': {'level': 'warn'}}
    if restream_port is not None:
        config['rtsp']['listen'] = f'127.0.0.1:{restream_port}'
        config['preload'] = {'qa_preview': 'video'}
    return config


def process_identity(pid):
    return (Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()[19]


def process_sockets(pid):
    inodes = set()
    for fd in (Path('/proc') / str(pid) / 'fd').iterdir():
        try:
            link = os.readlink(fd)
        except OSError:
            continue
        if link.startswith('socket:['):
            inodes.add(link[8:-1])
    sockets = []
    for name in ('tcp', 'tcp6', 'udp', 'udp6'):
        for line in (Path('/proc/net') / name).read_text().splitlines()[1:]:
            parts = line.split()
            if parts[9] not in inodes:
                continue
            def address(value):
                raw, port = value.split(':')
                packed = bytes.fromhex(raw)
                packed = b''.join(packed[i:i+4][::-1] for i in range(0, len(packed), 4))
                return [socket.inet_ntop(socket.AF_INET6 if len(packed) == 16 else socket.AF_INET, packed), int(port, 16)]
            sockets.append({'transport': name, 'local': address(parts[1]), 'remote': address(parts[2]),
                            'state': parts[3], 'inode': parts[9]})
    return sockets


def sample_process(pid, expected_ticks, cgroup):
    if process_identity(pid) != expected_ticks:
        raise RuntimeError('process identity changed')
    proc = Path('/proc') / str(pid)
    status = dict(line.split(':', 1) for line in (proc / 'status').read_text().splitlines() if ':' in line)
    ticks = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
    memory = None
    try:
        memory = {line.split(':', 1)[0]: int(line.split()[1]) for line in
                  (proc / 'smaps_rollup').read_text().splitlines() if ':' in line and line.split()[1].isdigit()}
    except (OSError, ValueError):
        pass
    pids = [int(value) for value in (cgroup / 'cgroup.procs').read_text().split()]
    sockets = process_sockets(pid)
    if len(sockets) > 32 or len(pids) > 128:
        raise RuntimeError('unexpected process/socket admission exceeded')
    return {'pid': pid, 'uids': status['Uid'].split(), 'no_new_privs': status['NoNewPrivs'].strip(),
            'cpu_seconds': (int(ticks[11]) + int(ticks[12])) / os.sysconf('SC_CLK_TCK'),
            'rss_kib': int(status['VmRSS'].split()[0]),
            'pss_kib': memory.get('Pss') if memory else None,
            'uss_kib': sum(memory.get(k, 0) for k in ('Private_Clean', 'Private_Dirty', 'Private_Hugetlb')) if memory else None,
            'threads': int(status['Threads']), 'process_count': len(pids), 'process_pids': pids,
            'tasks_current': int((cgroup / 'pids.current').read_text()),
            'sockets': sockets, 'camera_connections': sum(s['remote'][1] == 8555 and s['state'] == '01' for s in sockets),
            'unexpected_subprocesses': [p for p in pids if p != pid]}


class Session:
    """One measurement owner; no streaming bytes or per-viewer queues."""
    def __init__(self, run, duration, setup=300, clock=time.monotonic):
        self.run, self.duration, self.clock = run, duration, clock
        self.ready_at = clock()
        self.setup = setup
        self.started = self.last_heartbeat = None
        self.completed = threading.Event()
        self.lock = threading.Lock()
        self.reason = None
        self.token = secrets.token_urlsafe(32)
        self.request_count = 0

    def receive(self, path, body):
        with self.lock:
            self.request_count += 1
            if self.request_count > 180:
                return 429, {'code': 'control_request_limit'}
            now = self.clock()
            if self.completed.is_set():
                return 409, {'code': 'session_finished'}
            if not isinstance(body, dict):
                return 400, {'code': 'object_required'}
            if path == '/start':
                if self.started is not None:
                    return 409, {'code': 'viewer_in_use'}
                self.started = self.last_heartbeat = now
                write_json(self.run / 'session-start.json', {'monotonic': now, 'utc_epoch': time.time(), 'duration': self.duration})
                return 200, {'duration': self.duration}
            if self.started is None:
                return 409, {'code': 'not_started'}
            if path == '/heartbeat':
                self.last_heartbeat = now
                write_json(self.run / 'browser-latest.json', body, limit=MAX_BODY)
                return 200, {'ok': True}
            if path == '/evidence':
                if not isinstance(body.get('samples'), list) or len(body['samples']) > 610 or len(body.get('events', [])) > 24:
                    return 400, {'code': 'evidence_bounds'}
                write_json(self.run / 'browser-final.json', body, limit=MAX_BODY)
                self.reason = str(body.get('reason', 'browser_finished'))[:80]
                self.completed.set()
                return 200, {'ok': True}
            if path == '/abandon':
                self.reason = 'page_closed'
                self.completed.set()
                return 200, {'ok': True}
            return 404, {'code': 'unknown_endpoint'}

    def expired(self):
        now = self.clock()
        if self.started is None:
            return 'setup_deadline' if now - self.ready_at > self.setup else None
        if now - self.started > self.duration + 15:
            return 'browser_evidence_deadline'
        if now - self.last_heartbeat > 30:
            return 'browser_heartbeat_expired'
        return None


class ControlServer(ThreadingHTTPServer):
    daemon_threads = False
    block_on_close = True
    request_queue_size = 4

    def __init__(self, address, session, origin, allowed_clients=None):
        self.session, self.origin = session, origin
        self.allowed_clients = frozenset(allowed_clients) if allowed_clients is not None else None
        self.slots = threading.BoundedSemaphore(4)
        super().__init__(address, ControlHandler)

    def verify_request(self, request, address):
        return self.allowed_clients is None or address[0] in self.allowed_clients

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class ControlHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *_args):
        pass  # never log tokens, headers, credentials or browser-controlled text

    def handle(self):
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            pass  # disconnected/slow peers do not produce unbounded traceback logs

    def reply(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Access-Control-Allow-Origin', self.server.origin)
        self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Methods', 'POST')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-QA-Session')
        self.end_headers()
        self.wfile.write(data)
        self.wfile.flush()

    def do_OPTIONS(self):
        self.reply(200 if self.headers.get('Origin') == self.server.origin else 403, {})

    def do_POST(self):
        token = self.headers.get('X-QA-Session', '')
        if self.headers.get('Origin') != self.server.origin or not token.isascii() or not hmac.compare_digest(token, self.server.session.token):
            self.reply(403, {'code': 'not_authorized'})
            return
        length = self.headers.get('Content-Length', '')
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1 or not length.isascii() or not length.isdecimal() or len(length) > 8 or not 0 < int(length) <= MAX_BODY:
            self.reply(413, {'code': 'body_limit'})
            return
        try:
            raw = self.rfile.read(int(length))
            if len(raw) != int(length):
                raise ValueError('partial body')
            body = json.loads(raw)
            code, value = self.server.session.receive(self.path, body)
        except TimeoutError:
            code, value = 408, {'code': 'request_timeout'}
        except (ValueError, TypeError, RecursionError):
            code, value = 400, {'code': 'malformed_request'}
        self.reply(code, value)


class Harness:
    def __init__(self, args):
        self.args = args
        self.mode = getattr(args, 'mode', 'ssh')
        self.bind_address = LAN_ADDRESS if self.mode == 'lan' else '127.0.0.1'
        self.run = Path(tempfile.mkdtemp(prefix='go2rtc-v1.10.0-', dir=REPO / '.runtime-lab'))
        self.unit = 'wamf-go2rtc-qa-' + secrets.token_hex(8)
        self.launcher = self.control = self.control_thread = self.log_thread = None
        self.pid = self.ticks = self.cgroup = None
        self.failure = None
        self.ready_at = None
        self.stopping = threading.Event()
        self.history = []

    def http(self, path):
        request = Request(f'http://{self.bind_address}:{self.args.api_port}{path}')
        try:
            # Local QA traffic must not be routed through an environment proxy.
            with build_opener(ProxyHandler({})).open(request, timeout=2) as response:
                return response.status, response.read(128 * 1024)
        except HTTPError as error:
            return error.code, error.read(1024)

    def wrong_ws_origin_status(self):
        # Real upgrade probe; never sends a media request or creates a consumer.
        connection = http.client.HTTPConnection(self.bind_address, self.args.api_port, timeout=2)
        headers = {'Origin': 'http://wrong-origin.invalid', 'Connection': 'Upgrade', 'Upgrade': 'websocket',
                   'Sec-WebSocket-Version': '13', 'Sec-WebSocket-Key': base64.b64encode(secrets.token_bytes(16)).decode()}
        try:
            connection.request('GET', '/api/ws?src=qa_preview', headers=headers)
            return connection.getresponse().status
        finally:
            connection.close()

    def media_configuration(self, public):
        return configuration(public, self.args.api_port, self.bind_address)

    def make_control(self, session, endpoints, allowed):
        return ControlServer((self.bind_address, self.args.control_port), session, endpoints['browser_origin'], allowed)

    def log_pump(self):
        count = 0
        with (self.run / 'go2rtc.log').open('xb') as output:
            while chunk := self.launcher.stdout.read(4096):
                if count < MAX_LOG:
                    output.write(chunk[:MAX_LOG-count])
                count += len(chunk)
        write_json(self.run / 'log-bounds.json', {'received_bytes': count, 'retained_bytes': min(count, MAX_LOG), 'truncated': count > MAX_LOG})

    def start(self):
        a = self.args
        endpoints = network_endpoints(a.api_port, a.control_port, a.client_api_port, a.client_control_port, self.mode)
        allowed_client = validate_client(self.mode, a.allowed_client)
        snapshot = self.run / 'harness-source'
        snapshot.mkdir(mode=0o700)
        for name in ('harness.py', 'observer.js', 'metrics.mjs', 'index.html'):
            shutil.copyfile(HERE / name, snapshot / name)
        for name in ('go2rtc_preview.py', 'go2rtc-preview.sh'):
            shutil.copyfile(HERE.parent / name, snapshot / name)
        write_json(self.run / 'preflight.json', preflight(a.api_port, a.control_port, self.bind_address))
        binary = prepare_binary(REPO / '.runtime-lab/go2rtc-cache/v1.10.0', self.run)
        public = self.run / 'public'
        public.mkdir(mode=0o700)
        for name in ('index.html', 'observer.js', 'metrics.mjs'):
            shutil.copyfile(HERE / name, public / name)
        for name in ('video-rtc.js', 'LICENSE'):
            shutil.copyfile(HERE / 'upstream' / name, public / name)
        write_json(self.run / 'go2rtc.yaml', self.media_configuration(public))
        self.session = Session(self.run, a.duration, a.setup_seconds)
        config = {'control': endpoints['control_origin'], 'browserOrigin': endpoints['browser_origin'],
                  'token': self.session.token,
                  'duration': a.duration, 'runID': self.run.name, 'playerSHA256': PLAYER_SHA,
                  'kind': 'local finite instrument-validation smoke' if a.smoke_seconds else
                          ('600-second Windows Wi-Fi direct LAN manual experiment' if self.mode == 'lan' else '600-second Windows Wi-Fi over SSH manual experiment'),
                  'transport': 'MSE/fMP4 over WebSocket; direct LAN HTTP (no SSH)' if self.mode == 'lan' else
                               'MSE/fMP4 over WebSocket; manual Wi-Fi run uses SSH (not the direct-HTTP baseline)'}
        (public / 'run-config.js').write_text('export const config=' + json.dumps(config) + ';\n')
        lifetime = a.setup_seconds + a.duration + 60
        write_json(self.run / 'supervision.json', {'unit': self.unit, 'runtime_limit_seconds': lifetime,
                   'setup_seconds': a.setup_seconds, 'measurement_seconds': a.duration,
                   'source': SOURCE, 'modules': ['api', 'ws', 'rtsp', 'mp4'], 'privileged_capture': False,
                   'endpoints': endpoints, 'allowed_client': allowed_client})
        self.launcher = subprocess.Popen(['systemd-run', '--user', '--unit=' + self.unit, '--wait', '--pipe', '--collect',
            '--property=RuntimeMaxSec=' + str(lifetime), '--property=TimeoutStopSec=5', '--property=KillMode=control-group',
            '--property=UMask=0077', '--property=NoNewPrivileges=yes', '--property=MemoryMax=512M', '--property=TasksMax=128',
            str(binary), '--config', str(self.run / 'go2rtc.yaml')], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.log_thread = threading.Thread(target=self.log_pump, daemon=True)
        self.log_thread.start()
        end = time.monotonic() + 15
        while time.monotonic() < end:
            if self.launcher.poll() is not None:
                raise RuntimeError('go2rtc startup failure; private log retained')
            try:
                if self.http('/index.html')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError('go2rtc readiness deadline')
        props = dict(line.split('=', 1) for line in systemctl('show', self.unit, '-p', 'MainPID', '-p', 'ControlGroup',
                     '-p', 'MemoryMax', '-p', 'TasksMax', '-p', 'NoNewPrivileges').stdout.splitlines())
        self.pid = int(props['MainPID'])
        if self.pid <= 1:
            raise RuntimeError('missing owned MainPID')
        self.ticks = process_identity(self.pid)
        self.cgroup = Path('/sys/fs/cgroup') / props['ControlGroup'].lstrip('/')
        limits = {'unit_properties': props, 'memory_max': (self.cgroup / 'memory.max').read_text().strip(),
                  'pids_max': (self.cgroup / 'pids.max').read_text().strip(), 'pid': self.pid, 'start_ticks': self.ticks}
        if limits['memory_max'] != str(512*1024*1024) or limits['pids_max'] != '128' or props['NoNewPrivileges'] != 'yes':
            raise RuntimeError('effective containment mismatch')
        initial = sample_process(self.pid, self.ticks, self.cgroup)
        if set(initial['uids']) != {str(os.getuid())} or initial['no_new_privs'] != '1':
            raise RuntimeError('effective privilege restriction mismatch')
        listeners = [s for s in initial['sockets'] if s['state'] == '0A']
        expected = {(self.bind_address, a.api_port)}
        if getattr(a, 'restream_port', None) is not None:
            expected.add(('127.0.0.1', a.restream_port))
        if {tuple(s['local']) for s in listeners} != expected or any(s['transport'].startswith('udp') for s in initial['sockets']):
            raise RuntimeError('effective listener restriction mismatch')
        checks = {'unauthenticated_static': self.http('/index.html')[0],
                  'wrong_websocket_origin': self.wrong_ws_origin_status(),
                  'disabled_routes': {path: self.http(path)[0] for path in
                                      ('/api/config', '/api/restart', '/api/exit', '/api/streams', '/api/webrtc', '/api/frame.jpeg')},
                  'player_hash_matches': hashlib.sha256(self.http('/video-rtc.js')[1]).hexdigest() == PLAYER_SHA}
        if checks['unauthenticated_static'] != 200 or checks['wrong_websocket_origin'] != 403 or not checks['player_hash_matches'] or any(v != 404 for v in checks['disabled_routes'].values()):
            raise RuntimeError('QA access/route restriction mismatch')
        write_json(self.run / 'containment.json', {'limits': limits, 'readiness_checks': checks, 'initial_process': initial,
                   'module_verification': 'restricted generated config, disabled route probes, listener and subprocess checks; no claim of module introspection API'})
        allowed = {allowed_client, self.bind_address} if self.mode == 'lan' else None
        self.control = self.make_control(self.session, endpoints, allowed)
        self.control_thread = threading.Thread(target=self.control.serve_forever, daemon=True)
        self.control_thread.start()
        write_json(self.run / 'exposure.json', {'mode': self.mode, 'listen_address': self.bind_address,
                   'api_port': a.api_port, 'control_port': a.control_port, 'allowed_origin': self.control.origin,
                   'control_allowed_clients': sorted(allowed) if allowed else None,
                   'control_listener': [s for s in process_sockets(os.getpid()) if s['state'] == '0A'],
                   'media_ip_allowlist': False, 'media_access': 'unauthenticated trusted-LAN QA only; upstream WS origin check; restricted modules/routes',
                   'firewall_changes': False, 'tls': False, 'lifetime_seconds': lifetime})
        self.ready_at = self.session.ready_at = time.monotonic()
        write_json(self.run / 'ready.json', {'browser_url': endpoints['browser_url'], 'endpoints': endpoints, 'pid': self.pid,
                   'unit': self.unit, 'api_port': a.api_port, 'control_port': a.control_port, 'monotonic': self.ready_at,
                   'setup_deadline_seconds': a.setup_seconds, 'duration_seconds': a.duration})
        self.announce(endpoints, allowed_client)

    def announce(self, endpoints, allowed_client):
        print('Private evidence: ' + str(self.run), flush=True)
        print(f"Browser: {endpoints['browser_url']}  | Temporary trusted-LAN QA, no login", flush=True)
        if endpoints['ssh_command']:
            print('SSH: ' + endpoints['ssh_command'], flush=True)
        else:
            print(f'Direct LAN: authorised control client {allowed_client}; unauthenticated QA media. HTTP is unencrypted. No SSH forward needed.', flush=True)
        print('Ready. Click Start within the bounded setup window. Ctrl+C stops all owned work.', flush=True)

    def watch(self):
        previous = None
        due = time.monotonic()
        with (self.run / 'resource-samples.jsonl').open('x') as output:
            while not self.stopping.is_set() and not self.session.completed.wait(.1):
                if self.launcher.poll() is not None:
                    raise RuntimeError('streaming process exited during measurement/setup')
                expired = self.session.expired()
                if expired:
                    self.session.reason = expired
                    break
                if time.monotonic() < due:
                    continue
                t = time.monotonic()
                row = sample_process(self.pid, self.ticks, self.cgroup)
                row['elapsed_since_ready_s'] = t-self.ready_at
                row['utc_epoch'] = time.time()
                row['cpu_percent_one_core_basis'] = None if previous is None else (row['cpu_seconds']-previous['cpu_seconds']) / (t-previous['t']) * 100
                previous = {'cpu_seconds': row['cpu_seconds'], 't': t}
                self.history.append(row)
                output.write(json.dumps(row) + '\n')
                output.flush()
                if row['unexpected_subprocesses'] or row['camera_connections'] > 1:
                    raise RuntimeError('unexpected subprocess or duplicate camera connection')
                if len(self.history) >= MAX_SAMPLES:
                    raise RuntimeError('resource evidence row bound')
                due = t + 2 if self.args.smoke_seconds else t + 5

    def cleanup(self):
        if self.control:
            self.control.shutdown()
            self.control.server_close()
            self.control_thread.join(4)
        if self.launcher:
            try:
                systemctl('stop', self.unit, check=False)
            except (OSError, subprocess.TimeoutExpired):
                systemctl('kill', '--kill-who=all', '--signal=KILL', self.unit, check=False)
            try:
                self.launcher.wait(8)
            except subprocess.TimeoutExpired:
                self.launcher.kill()
                self.launcher.wait(3)
            self.log_thread.join(3)
        identity_absent = True
        if self.pid is not None:
            try:
                identity_absent = process_identity(self.pid) != self.ticks
            except OSError:
                pass
        cgroup_empty = self.cgroup is None or not self.cgroup.exists() or not (self.cgroup / 'cgroup.procs').read_text().strip()
        ports = {}
        endpoints = [(self.bind_address, self.args.api_port), (self.bind_address, self.args.control_port)]
        if getattr(self.args, 'restream_port', None) is not None:
            endpoints.append(('127.0.0.1', self.args.restream_port))
        owned_ports = [port for address, port in endpoints]
        for address, port in endpoints:
            with socket.socket() as sock:
                sock.settimeout(.5)
                ports[str(port)] = sock.connect_ex((address, port)) != 0
        show = systemctl('show', self.unit, '-p', 'ActiveState', '-p', 'MainPID', check=False)
        active = 'ActiveState=active' in show.stdout or 'ActiveState=activating' in show.stdout
        raw = command(['ss', '-Hltunp'], check=False)
        # Preserve only owned ports/PID, not unrelated service inventories.
        related = [line for line in raw.stdout.splitlines() if any(':'+str(p)+' ' in line for p in
                   owned_ports) or self.pid is not None and 'pid='+str(self.pid)+',' in line]
        established = command(['ss', '-Htnp', 'state', 'established'], check=False)
        camera_locals = {tuple(s['local']) for row in self.history for s in row['sockets'] if s['remote'][1] == 8555}
        remaining = [line for line in established.stdout.splitlines() if
                     any(':'+str(p)+' ' in line for p in owned_ports) or
                     self.pid is not None and 'pid='+str(self.pid)+',' in line or
                     any(f'{ip}:{port} ' in line for ip, port in camera_locals)]
        verification = {'utc_epoch': time.time(), 'owned_process_identity_absent': identity_absent,
                        'cgroup_absent_or_empty': cgroup_empty, 'listen_address': self.bind_address,
                        'endpoint_connections_refused': ports,
                        'loopback_connections_refused': ports if self.mode == 'ssh' else None,
                        'unit_not_active': not active, 'unit_inspection': show.stdout.strip(),
                        'ss_returncode': raw.returncode, 'related_listeners_after_stop': related,
                        'established_socket_inspection_returncode': established.returncode,
                        'remaining_owned_established_connections': remaining,
                        'owned_connections_closed': identity_absent and cgroup_empty and established.returncode == 0 and not remaining,
                        'publisher_not_managed_or_stopped': True}
        verification['passed'] = identity_absent and cgroup_empty and all(ports.values()) and not active and raw.returncode == 0 and not related and verification['owned_connections_closed']
        write_json(self.run / 'cleanup.json', verification)
        return verification['passed']

    def execute(self):
        def stop(_signum, _frame):
            self.stopping.set()
        previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
        clean = False
        try:
            self.start()
            if not self.stopping.is_set():
                self.watch()
        except Exception as error:
            self.failure = type(error).__name__ + ': ' + str(error)
            print('Experiment failed; evidence preserved: ' + self.failure, flush=True)
        finally:
            try:
                clean = self.cleanup()
            except Exception as error:
                self.failure = (self.failure or '') + '; cleanup verification: ' + str(error)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            reason = getattr(getattr(self, 'session', None), 'reason', None)
            write_json(self.run / 'result.json', {'failure': self.failure, 'reason': reason,
                       'operator_signal': self.stopping.is_set(), 'cleanup_verified': clean,
                       'resource_samples': len(self.history), 'kind': 'smoke' if self.args.smoke_seconds else
                           ('manual Wi-Fi direct LAN' if self.mode == 'lan' else 'manual Wi-Fi over SSH')})
            files = {str(p.relative_to(self.run)): {'sha256': digest(p), 'bytes': p.stat().st_size}
                     for p in self.run.rglob('*') if p.is_file() and p.name not in ('manifest.json', 'go2rtc.yaml', 'run-config.js')}
            write_json(self.run / 'manifest.json', {'files': files, 'private_exclusions': ['go2rtc.yaml', 'public/run-config.js'],
                       'warning': 'Private run directory; share a reviewed subset, not the whole tree.'})
            print('Stopped; cleanup ' + ('verified' if clean else 'FAILED') + '. Evidence: ' + str(self.run), flush=True)
        return 1 if self.failure or not clean or reason in ('setup_deadline', 'browser_evidence_deadline', 'browser_heartbeat_expired') else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('ssh', 'lan'), default='ssh', help='SSH loopback (default) or temporary direct LAN')
    parser.add_argument('--allowed-client', help='authorised Windows IPv4; required in LAN mode, control endpoint IP ACL')
    parser.add_argument('--api-port', type=int, default=11984, help='Bird-Lab API port; bind address selected by mode')
    parser.add_argument('--control-port', type=int, default=11985, help='Bird-Lab control port; bind address selected by mode')
    parser.add_argument('--client-api-port', type=int, help='Windows loopback API forward; default: --api-port')
    parser.add_argument('--client-control-port', type=int, help='Windows loopback control forward; default: --control-port')
    parser.add_argument('--setup-seconds', type=int, default=300)
    parser.add_argument('--smoke-seconds', type=int, help='explicit local instrument validation only, 5–30 seconds')
    args = parser.parse_args(argv)
    try:
        network_endpoints(args.api_port, args.control_port, args.client_api_port, args.client_control_port, args.mode)
        validate_client(args.mode, args.allowed_client)
    except ValueError as error:
        parser.error(str(error))
    if not all(1024 <= p <= 65535 for p in (args.api_port, args.control_port)) or not 15 <= args.setup_seconds <= 300:
        parser.error('unprivileged ports and 15–300 second setup required')
    if args.smoke_seconds is not None and not 5 <= args.smoke_seconds <= 30:
        parser.error('smoke must be 5–30 seconds; ordinary manual measurement is always 600 seconds')
    args.duration = args.smoke_seconds if args.smoke_seconds else 600
    os.umask(0o077)
    return Harness(args).execute()
