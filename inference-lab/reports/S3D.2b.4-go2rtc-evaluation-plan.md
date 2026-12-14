# S3D.2b.4 — Proposed isolated go2rtc comparison

**Approval proposal only. None of the installation, startup, browser, sampling or
cleanup commands below has been executed. No harness has been implemented.**
The only completed work is baseline preservation and source/documentation review.

## Proposed initial experiment

Use unmodified go2rtc **v1.10.0**, pinned to release metadata and source commit
`e220416fd477324be6d4e85491b1b2903a8bf4ee`, as a supervised, unprivileged native Linux
process. The actual upstream MSE transport is fMP4 over WebSocket. Force MSE and
video-only operation; do not allow the default player to select WebRTC or MJPEG.

```text
Existing MediaMTX simulated camera, unchanged 720p30 one-second-GOP footage
  -> direct RTSP/TCP -> go2rtc native H.264 copy/remux
  -> loopback HTTP/WebSocket -> dedicated authenticated SSH port forward
  -> the same Windows Wi-Fi laptop -> upstream native-video MSE player
```

One visible Chrome tab, one viewer, inference stopped, 600-second browser
measurement, no deliberate interruptions and no transcoding. No preload in this
first comparison: the browser is the sole consumer. No local RTSP output listener,
WebRTC listener, FFmpeg source, recording, snapshot or detector is enabled.

**Why SSH initially:** it avoids exposing the management-capable WebSocket/source
resolution API to the LAN and uses an existing authenticated path, without a new
proxy implementation or certificate installation. It still exercises domestic
Wi-Fi. Its SSH encryption/transport overhead means total wire bandwidth and CPU
are not directly equivalent to the preserved direct-HTTP MSE baseline. Report that
limitation, not a falsely transport-matched ranking. An optional later rerun of the
unchanged custom MSE through the same tunnel can provide a matched transport
control. No such rerun is performed or assumed approved here.

If a direct-LAN transport comparison is required instead, approve a narrowly
allowlisted authenticated media proxy/TLS boundary first. Do not silently bind the
raw API to all interfaces, disable authentication or enable CORS `*` to make the
experiment easier. If Windows OpenSSH/SSH access or user-systemd resource controls
are unavailable, stop and revise the plan rather than installing dependencies or
omitting containment without review.

## 1. After approval: preflight and isolated artifact verification

On Bird-Lab, inspect prerequisites and ports; these commands do not change the
publisher or start inference:

```sh
cd ~/WAMF-QA/WAMF-QA
command -v curl sha256sum tar file timeout systemd-run ss pidstat tcpdump ssh
systemctl --user is-system-running
ss -ltn '( sport = :11984 )'
```

Port 11984 must be unused. A degraded user manager requires inspecting whether the
needed transient-unit/cgroup controls work, not assuming it is unusable or safe.
Confirm the existing publisher is already serving the same
`birds-720p30-gop30-20min.mp4` in stream-copy mode. Do not start, switch or reconfigure
it as part of this experiment; arrange unavailable prerequisites separately.

Create a new private run directory; never reuse/overwrite historical evidence:

```sh
set -eu
umask 077
GO2RTC_QA_RUN=$(mktemp -d "$PWD/.runtime-lab/go2rtc-eval-v1.10.0.XXXXXXXX")
export GO2RTC_QA_RUN
mkdir "$GO2RTC_QA_RUN/bin"
printf '%s\n' "$GO2RTC_QA_RUN"
curl --fail --location --proto '=https' --tlsv1.2 \
  'https://github.com/AlexxIT/go2rtc/releases/download/v1.10.0/go2rtc_linux_amd64.tar.gz' \
  --output "$GO2RTC_QA_RUN/download.tar.gz"
printf '%s  %s\n' \
  '345d02a82ccd36028d98ef821cdc50cedabe919710c0d7506a86ed0e397d179b' \
  "$GO2RTC_QA_RUN/download.tar.gz" > "$GO2RTC_QA_RUN/download.sha256"
sha256sum --check "$GO2RTC_QA_RUN/download.sha256"
```

**Stop on a digest mismatch.** Do not retrieve a different "latest" binary or
replace the expected digest to make it pass. The digest was obtained from GitHub
release-asset metadata; it is not a detached signature/build attestation.

Inspect archive members, then extract only the expected member:

```sh
tar --list --gzip --file "$GO2RTC_QA_RUN/download.tar.gz"
tar --extract --gzip --file "$GO2RTC_QA_RUN/download.tar.gz" \
  --directory "$GO2RTC_QA_RUN/bin" --no-same-owner -- go2rtc_linux_amd64
chmod 700 "$GO2RTC_QA_RUN/bin/go2rtc_linux_amd64"
file "$GO2RTC_QA_RUN/bin/go2rtc_linux_amd64"
cp .runtime-lab/evidence/go2rtc-investigation-v1.10.0-20261213/source/LICENSE \
  "$GO2RTC_QA_RUN/LICENSE"
timeout 5s "$GO2RTC_QA_RUN/bin/go2rtc_linux_amd64" --version \
  > "$GO2RTC_QA_RUN/version.txt"
cat "$GO2RTC_QA_RUN/version.txt"
```

Verify Linux/AMD64 and version 1.10.0. Archive members differing from the inspected
Makefile require review before extraction. ELF inspection/version output does not
prove binary source reproducibility. For future ARM64 testing, use the ARM64 archive
and separately recorded digest; do not run the AMD64 recipe unchanged.

Go is not in the inspected host PATH, so no `go version -m`/govulncheck execution is
assumed available. Binary build-info/SBOM verification remains a separate gate
before production or redistribution; do not install audit tools in this step.

## 2. After approval: private minimal configuration

This proposed command uses the existing QA Python environment and stdlib only:

```sh
.runtime-lab/venvs/coral-e1-py314/bin/python -B - <<'PY'
import json, os, secrets
from pathlib import Path
root=Path(os.environ['GO2RTC_QA_RUN'])
password=secrets.token_urlsafe(24)
config={
 'app':{'modules':['api','ws','rtsp','mp4']},
 'api':{'listen':'127.0.0.1:11984','username':'qa','password':password,
        'local_auth':True,'allow_paths':['/','/api/ws']},
 'rtsp':{'listen':''},
 'streams':{'qa_preview':'rtsp://bird-lab:8555/birdtest#media=video#backchannel=0'},
 'log':{'level':'warn'}
}
# JSON is accepted by the YAML configuration reader; file path remains explicit.
for name,text in [('go2rtc.yaml',json.dumps(config,indent=2)),
                  ('api-password.txt',password+'\n'),
                  ('netrc','machine 127.0.0.1 login qa password '+password+'\n')]:
 with (root/name).open('x') as output:output.write(text)
 (root/name).chmod(0o600)
PY
```

`api.allow_paths` is a route-registration filter, not a source/query ACL. `/api/ws`
can still resolve raw RTSP sources; this configuration therefore remains
loopback-only, authenticated and accessible only through the dedicated SSH session
of the trusted test operator. Configuration/restart/exit/log/streams APIs are not
registered. No request should supply a source other than `qa_preview`.

Do not put this directory under `api.static_dir`: it contains secrets. Keep trace
logging disabled. The generated API password is a test UI credential, not a camera
credential. Read it privately to enter Chrome's Basic-auth prompt; do not paste it
into evidence, a browser URL or shared command history. Config-file permissions
and process/cgroup isolation are part of the experiment, not production auth.

## 3. After approval: finite supervised startup

In a foreground Bird-Lab terminal with the variables above still set:

```sh
GO2RTC_QA_UNIT="wamf-go2rtc-qa-$(date -u +%Y%m%dT%H%M%S)"
printf '%s\n' "$GO2RTC_QA_UNIT" > "$GO2RTC_QA_RUN/unit-name"
trap 'systemctl --user stop "$GO2RTC_QA_UNIT" 2>/dev/null || true' INT TERM EXIT
systemd-run --user --unit="$GO2RTC_QA_UNIT" --wait --pipe --collect \
  --property=RuntimeMaxSec=660s --property=TimeoutStopSec=5s \
  --property=KillMode=control-group --property=UMask=0077 \
  --property=NoNewPrivileges=yes --property=MemoryMax=512M --property=TasksMax=128 \
  "$GO2RTC_QA_RUN/bin/go2rtc_linux_amd64" \
  --config "$GO2RTC_QA_RUN/go2rtc.yaml" > "$GO2RTC_QA_RUN/go2rtc.log" 2>&1
trap - INT TERM EXIT
```

The 512 MiB/128-task values are proposed **containment guards**, not Raven memory
acceptance thresholds or performance claims. OOM/task-limit termination is a failed
experiment to investigate, not an instruction to silently raise them. No CPU quota
or forced GC limit is imposed to bias performance. No hardware devices or Docker
socket are deliberately supplied, and executable-source modules are disabled.
This user unit is not a filesystem/network sandbox: it retains the operator
account's existing permissions. The five-second stop limit
bounds shutdown even if upstream cleanup stalls. Do not use `--daemon`.

In a second terminal, set the printed run path and recorded unit name explicitly:

```sh
GO2RTC_QA_RUN='/absolute/private/run/path/from-terminal-one'
GO2RTC_QA_UNIT=$(cat "$GO2RTC_QA_RUN/unit-name")
systemctl --user show "$GO2RTC_QA_UNIT" \
  -p MainPID -p ActiveState -p ControlGroup -p MemoryCurrent -p MemoryMax \
  -p TasksCurrent -p TasksMax > "$GO2RTC_QA_RUN/unit-start.txt"
GO2RTC_QA_PID=$(systemctl --user show "$GO2RTC_QA_UNIT" -p MainPID --value)
printf '%s\n' "$GO2RTC_QA_PID" > "$GO2RTC_QA_RUN/main.pid"
systemctl --user show "$GO2RTC_QA_UNIT" -p ControlGroup --value \
  > "$GO2RTC_QA_RUN/cgroup-path"
.runtime-lab/venvs/coral-e1-py314/bin/python -B - "$GO2RTC_QA_PID" "$GO2RTC_QA_RUN" <<'PY'
import sys
from pathlib import Path
pid, root=sys.argv[1:]
stat=(Path('/proc')/pid/'stat').read_text().rsplit(')',1)[1].split()
# Field 22, counting from state (field 3) after the final command-name parenthesis.
(Path(root)/'main.start-ticks').write_text(stat[19]+'\n')
PY
curl --netrc-file "$GO2RTC_QA_RUN/netrc" --fail --max-time 2 \
  --output /dev/null 'http://127.0.0.1:11984/stream.html'
curl --netrc-file "$GO2RTC_QA_RUN/netrc" --max-time 2 \
  --output /dev/null --write-out '%{http_code}\n' \
  'http://127.0.0.1:11984/api/config'
ss -ltnp '( sport = :11984 )'
```

Expect static page success, management endpoint unavailable (normally 404), and
loopback-only listening. Verify no new 8554/8555 listeners owned by this process.
Do not print full process argv or use a media/stream-probe endpoint as a health
check: that could create an extra consumer. Begin the prepared browser test within
about 45 seconds of startup so 600 seconds plus close margin fits 660 seconds;
otherwise stop and create a fresh run, not an unattended extension.

## 4. After approval: Windows access and browser observation

Use the same laptop/Chrome/Wi-Fi and one visible tab. In a dedicated visible
Windows PowerShell terminal, first confirm existing OpenSSH, then forward only
this loopback API. Do not install OpenSSH or change firewall/sshd settings without
review if it is unavailable:

```powershell
ssh -V
ssh -N -o ExitOnForwardFailure=yes -o ControlMaster=no -o ControlPath=none `
  -o ServerAliveInterval=15 -o ServerAliveCountMax=2 `
  -L 127.0.0.1:11984:127.0.0.1:11984 ian@bird-lab
```

Navigate the single Chrome tab to **`http://127.0.0.1:11984/stream.html` without
`src`**. Authenticate as `qa` with the private generated password. The empty page
creates no source consumer. Prepare the observer before starting a stream.

The following is a proposed DevTools Snippet, **not an installed harness**. It
imports the exact upstream player served by the binary, subclasses it for
observation, never changes upstream MSE code and starts one 600-second session.
It needs a short instrument-validation preflight after approval before accepting
its numbers. Do not paste it twice or open another preview tab.

```javascript
const {VideoRTC} = await import('/video-rtc.js');
if (customElements.get('qa-go2rtc-observed')) throw Error('Reload before another run');
const T0=performance.now(), events=[], samples=[];
const D={startUTC:new Date().toISOString(),connections:0,opens:0,closes:0,
  callbacks:0,presented:0,dropped:0,mediaBytes:0,initBytes:0,codec:null,
  firstFrameMs:null,maxGapMs:0,lastFrame:null,waiting:null,stalls:0,stallMs:0,
  recovery:null,recoveryOutcomes:[],blackoutMs:0};
let frameID=null, previousPresented=0, previousDrops=0, lastNativeSrc=null;
const event=(type,extra={})=>{events.push({type,ms:performance.now()-T0,...extra});if(events.length>12)events.shift();};
function quality(video){
  const q=video.getVideoPlaybackQuality?.();if(!q)return;
  D.dropped+=q.droppedVideoFrames>=previousDrops?q.droppedVideoFrames-previousDrops:q.droppedVideoFrames;
  previousDrops=q.droppedVideoFrames;
}
function frames(player){
  frameID=player.video.requestVideoFrameCallback((now,m)=>{
    D.callbacks++;D.presented+=m.presentedFrames>=previousPresented?m.presentedFrames-previousPresented:m.presentedFrames;
    previousPresented=m.presentedFrames;quality(player.video);
    if(D.firstFrameMs===null)D.firstFrameMs=now-T0;
    if(D.lastFrame!==null)D.maxGapMs=Math.max(D.maxGapMs,now-D.lastFrame);
    if(D.recovery?.replacementAt!==undefined){
      const outcome={closeToPresentationMs:now-D.recovery.closedAt,
        replacementToPresentationMs:now-D.recovery.replacementAt,
        presentationGapMs:D.recovery.lastBeforeReplacement===null?null:now-D.recovery.lastBeforeReplacement};
      D.blackoutMs+=outcome.replacementToPresentationMs;
      D.recoveryOutcomes.push(outcome);if(D.recoveryOutcomes.length>12)D.recoveryOutcomes.shift();
      event('recovered',outcome);D.recovery=null;
    }
    D.lastFrame=now;frames(player);
  });
}
class Observed extends VideoRTC {
  oninit(){super.oninit();this.video.muted=true;
    if(!this.video.requestVideoFrameCallback)throw Error('Presentation callbacks required for this comparison');
    this.video.addEventListener('waiting',()=>{
      if(D.firstFrameMs!==null&&!this.video.paused&&D.waiting===null){D.stalls++;D.waiting=performance.now();}
    });
    this.video.addEventListener('playing',()=>{
      if(D.waiting!==null){D.stallMs+=performance.now()-D.waiting;D.waiting=null;}
    });
    this.video.addEventListener('error',()=>event('native_error',{code:this.video.error?.code}));
  }
  onconnect(){const started=super.onconnect();if(started){
    D.connections++;event('connect_attempt',{generation:D.connections});
    let firstBinary=true;const ws=this.ws;
    ws.addEventListener('open',()=>{D.opens++;event('ws_open');});
    ws.addEventListener('message',e=>{
      if(typeof e.data==='string'){
        const m=JSON.parse(e.data);if(m.type==='mse')D.codec=m.value;
        if(m.type==='error')event('upstream_error');
      }else if(firstBinary){D.initBytes+=e.data.byteLength;firstBinary=false;}
      else D.mediaBytes+=e.data.byteLength;
    });
  }return started;}
  onopen(){
    quality(this.video);if(frameID!==null)this.video.cancelVideoFrameCallback(frameID);
    if(D.recovery){D.recovery.replacementAt=performance.now();D.recovery.lastBeforeReplacement=D.lastFrame;}
    const result=super.onopen();previousPresented=0;previousDrops=0;
    lastNativeSrc=this.video.currentSrc;frames(this);return result;
  }
  onclose(){D.closes++;D.recovery??={closedAt:performance.now()};event('ws_close');return super.onclose();}
}
customElements.define('qa-go2rtc-observed',Observed);
const player=document.createElement('qa-go2rtc-observed');
player.mode='mse';player.media='video';player.background=false;
player.style.width='100%';player.src=new URL('/api/ws?src=qa_preview',location.origin);
document.body.appendChild(player);
let previousBytes=0,previousCallbacks=0,previousSample=performance.now();
const timer=setInterval(()=>{
  quality(player.video);const now=performance.now(),v=player.video;
  let buffered=0,edge=null;for(let i=0;i<v.buffered.length;i++){buffered+=v.buffered.end(i)-v.buffered.start(i);edge=v.buffered.end(i);}
  const dt=(now-previousSample)/1000;
  const row={ms:now-T0,callbacks:D.callbacks,presented:D.presented,dropped:D.dropped,
    callbackFPS:(D.callbacks-previousCallbacks)/dt,mediaBytes:D.mediaBytes,
    mediaMbps:(D.mediaBytes-previousBytes)*8/dt/1e6,currentTime:v.currentTime,
    bufferedSeconds:buffered,edgeDistance:edge===null?null:edge-v.currentTime,
    playbackRate:v.playbackRate,readyState:v.readyState,connections:D.connections,
    maxGapMs:D.maxGapMs,stalls:D.stalls,stallMs:D.stallMs+(D.waiting===null?0:now-D.waiting)};
  samples.push(row);if(samples.length>600)samples.shift();
  previousBytes=D.mediaBytes;previousCallbacks=D.callbacks;previousSample=now;
},1000);
setTimeout(()=>{
  clearInterval(timer);quality(player.video);if(frameID!==null)player.video.cancelVideoFrameCallback(frameID);
  if(D.waiting!==null){D.stallMs+=performance.now()-D.waiting;D.waiting=null;}
  const endMs=performance.now()-T0;event('completed_deadline');
  player.ondisconnect();player.remove();
  const result={provenance:'proposed observer; validate before acceptance',endMs,
    ...D,events,samples,transport:'MSE over WebSocket over SSH',pendingRecovery:D.recovery!==null};
  window.qaGo2rtcResult=result;console.log(result);
  const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
  const link=document.createElement('a');link.href=url;link.download='go2rtc-qa-'+Date.now()+'.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
},600000);
```

This observer must be checked for initial init-message identification and native
counter resets during the short preflight. It does not expose VideoMSE's private
pending append queue; **do not report that queue as zero**. Browser `buffered`
ranges are available, private queue bytes are not established through the public
player API. Under reconnect, a connection outage can still play buffered frames;
therefore `closeToPresentationMs` is not automatically a blackout. The replacement
interval and actual callback gap are recorded separately. Their definitions differ
slightly from the custom player's recovery-command-start blackout; retain raw
chronology and do not force equality.

The code stores at most 600 one-second samples and 12 recent events/outcomes,
without per-frame images/history. It observes native video, not a canvas rendering
loop. An initial preflight must ensure one consumer, mode MSE, correct codec and
no FFmpeg/exec process, then stop before the recorded 600-second run. A failure
requires retaining its evidence and reviewing it, not patching upstream silently.

## 5. After approval: server resources and connections

In a separate visible terminal, use the same recorded run/PID. The existing host
has `pidstat`; this records CPU, RSS and per-thread observations for a finite
660-second envelope including setup/cleanup:

```sh
pidstat -h -u -r -t -p "$GO2RTC_QA_PID" 5 132 > "$GO2RTC_QA_RUN/pidstat.txt"
```

For PSS/USS and socket ownership, the proposed bounded stdlib sampler is:

```sh
export GO2RTC_QA_PID GO2RTC_QA_RUN
.runtime-lab/venvs/coral-e1-py314/bin/python -B - <<'PY'
import os,time,json,subprocess
from pathlib import Path
pid=int(os.environ['GO2RTC_QA_PID']);root=Path(os.environ['GO2RTC_QA_RUN'])
expected_ticks=(root/'main.start-ticks').read_text().strip()
cgroup=Path('/sys/fs/cgroup')/(root/'cgroup-path').read_text().strip().lstrip('/')
start=time.monotonic()
with (root/'process-samples.jsonl').open('x') as output:
 for index in range(132):
  due=start+index*5;time.sleep(max(0,due-time.monotonic()))
  proc=Path('/proc')/str(pid)
  if not proc.exists():break
  try:
   ticks=(proc/'stat').read_text().rsplit(')',1)[1].split()[19]
   if ticks!=expected_ticks:
    output.write(json.dumps({'elapsed_s':time.monotonic()-start,'stopped':'PID identity changed'})+'\n');break
   status={line.split(':',1)[0]:line.split(':',1)[1].strip() for line in (proc/'status').read_text().splitlines() if ':' in line}
   mem={line.split(':',1)[0]:int(line.split()[1]) for line in (proc/'smaps_rollup').read_text().splitlines() if ':' in line and line.split()[1].isdigit()}
   sockets=subprocess.run(['ss','-Htnp'],capture_output=True,text=True,check=True,timeout=2).stdout
   owned=[line for line in sockets.splitlines() if ('pid='+str(pid)+',') in line]
   process_pids=[int(value) for value in (cgroup/'cgroup.procs').read_text().split()]
   row={'elapsed_s':time.monotonic()-start,'pid':pid,'rss_kib':mem.get('Rss'),
    'pss_kib':mem.get('Pss'),'uss_kib':sum(mem.get(k,0) for k in ('Private_Clean','Private_Dirty','Private_Hugetlb')),
    'threads':status.get('Threads'),'fds':len(list((proc/'fd').iterdir())),
    'process_pids':process_pids,'process_count':len(process_pids),'owned_tcp_sockets':owned,
    'smaps_available':True}
  except (OSError,ValueError) as error:
   row={'elapsed_s':time.monotonic()-start,'error_type':type(error).__name__}
  output.write(json.dumps(row)+'\n');output.flush()
PY
```

Use PSS/USS only when readable, not zero-filled missing measurements. The initial
named source should produce one upstream RTSP TCP connection owned by go2rtc;
match its destination to the simulated camera endpoint. A pending browser, health
check or inspection probe must not create another consumer. `/api/streams` is
intentionally disabled; OS socket counts measure connections, not an internal
producer/consumer graph or total camera sessions on another host. Record that
limitation. The cgroup should contain just the recorded go2rtc PID for this native
RTSP-copy/MSE-only case. A process-count change requires investigation.

No CPU/RSS/PSS/USS baseline exists for the preserved successful MSE run. New
measurements describe go2rtc; claiming a resource improvement requires a separately
approved, matched new control run. Browser Task Manager/Windows Task Manager can
record Chrome renderer/GPU/total resource use without enabling remote debugging
or changing its normal GPU settings. Record browser version and hardware-decoder
observations if available; do not infer hardware decoding from low CPU alone.

## 6. After approval: network bandwidth

Separate three quantities:

1. fMP4 binary payload from the observer, initialization counted separately.
2. WebSocket/TCP transport overhead, which differs from custom HTTP fragment pulls.
3. Captured Ethernet/IP/TCP/SSH traffic including TCP retransmissions. This includes
   tunnel overhead and cannot be called the same transport as the old baseline.

Optional packet capture requires approval for privileged capture and enough private
storage. On Bird-Lab identify the Ethernet interface, laptop IP and the *dedicated*
SSH peer port from `ss -tn`; do not assume all port-22 traffic belongs to the test.
Use the exact five-tuple, with no SSH multiplexing and no other traffic in that
connection. Proposed finite capture, run in a visible terminal:

```sh
# Set these from inspected interface/socket state, not guessed addresses.
GO2RTC_QA_LAN_IF='ETHERNET_INTERFACE'
GO2RTC_QA_WINDOWS_IP='WINDOWS_WIFI_IPV4'
GO2RTC_QA_SSH_PEER_PORT='DEDICATED_SSH_CLIENT_PORT'
sudo timeout --signal=INT --kill-after=5s 660s tcpdump \
  -Z "$(id -un)" \
  -i "$GO2RTC_QA_LAN_IF" -nn -s 128 \
  -w "$GO2RTC_QA_RUN/network.pcap" \
  "host $GO2RTC_QA_WINDOWS_IP and tcp port 22 and tcp port $GO2RTC_QA_SSH_PEER_PORT"
```

Use pcap original packet lengths, not captured 128-byte lengths, for byte totals.
For a classic pcap written by this command, a proposed stdlib total is:

```sh
.runtime-lab/venvs/coral-e1-py314/bin/python -B - <<'PY'
import os,struct,json
from pathlib import Path
p=Path(os.environ['GO2RTC_QA_RUN'])/'network.pcap'
with p.open('rb') as source:
 header=source.read(24);magic=header[:4]
 if magic not in (b'\xd4\xc3\xb2\xa1',b'\xa1\xb2\xc3\xd4'):raise SystemExit('Unexpected pcap format; review parser')
 endian='<' if magic==b'\xd4\xc3\xb2\xa1' else '>'
 first=last=None;total=packets=0
 while block:=source.read(16):
  if len(block)!=16:raise SystemExit('Truncated pcap header')
  sec,usec,captured,original=struct.unpack(endian+'IIII',block)
  if len(source.read(captured))!=captured:raise SystemExit('Truncated pcap data')
  timestamp=sec+usec/1e6;first=timestamp if first is None else first;last=timestamp
  total+=original;packets+=1
 print(json.dumps({'packets':packets,'original_packet_bytes':total,'first_packet_utc_epoch':first,
  'last_packet_utc_epoch':last,'scope':'captured five-tuple; includes SSH/TCP retransmissions; not Wi-Fi airtime'}))
PY
```

This totals the capture interval, not automatically the exact 600-second browser
interval. Align/filter using recorded browser start/end and measured clock offset,
or report the longer capture interval separately. Do not divide 660-second traffic
by 600 seconds. The Ethernet capture cannot count Wi-Fi link-layer retries/airtime.
Do not export unredacted HAR files containing Basic credentials. Record capture
loss counters; an incomplete capture is not a total-network-bandwidth result.

## 7. After approval: cleanup and independent verification

At the 600-second observer deadline the player disconnects/removes its element and
saves a JSON result. Save the browser result before navigating the tab to
`about:blank` to release its document/MediaSource/listener context. Stop the SSH
forward with Ctrl+C. Do not leave it running in a hidden terminal.

On Bird-Lab, stop only the recorded unit (or let its 660-second deadline fire):

```sh
systemctl --user stop "$GO2RTC_QA_UNIT"
systemctl --user show "$GO2RTC_QA_UNIT" -p ActiveState -p MainPID -p ControlGroup
ps -p "$GO2RTC_QA_PID" -o pid,ppid,comm
ss -ltn '( sport = :11984 )'
ss -Htnp '( dport = :8555 )'
curl --max-time 2 --output /dev/null 'http://127.0.0.1:11984/stream.html'
```

An automatically collected unit may be absent rather than inactive. Verify the
recorded PID/process tree is absent, its cgroup has no tasks, 11984 is no longer
listening, and no simulated-camera connection belongs to go2rtc. Preserve raw
checks with timestamps. If a PID has been reused, use recorded start identity and
unit/cgroup ownership rather than killing it by number. Never use `pkill go2rtc`,
`killall ffmpeg` or cleanup of other workloads. Stop finite samplers/capture if
still active; they have their own deadlines. Leave publisher configuration/state
unchanged.

Preserve artifacts in the new private run directory, with checksums. Keep the API
password/netrc private and exclude them from shared evidence. Removing or rotating
those private test credentials after review must not delete evidence accidentally.
No production service, system-wide binary path, scheduled job or unattended daemon
is created by this plan.

## Comparison rules and subsequent stages

The first comparison can assess startup, visible motion continuity, callback cadence,
native drops/stalls, payload rate, buffered duration/edge distance, recovery event
chronology and go2rtc resource behaviour. It cannot retroactively fill missing MSE
CPU/memory/cleanup/wire telemetry. Preserve the 472 MSE dropped-frame observation
without attributing its cause or treating a new counter as the same measurement
until definitions and reset handling are verified.

Do not interpret go2rtc 1.1× catch-up FPS as a faster source, or a longer buffer as
better latency. Its reconnect interval and history policies differ from the custom
player. Physical screen timing and true source-to-screen latency need an external
reference. Do not invent pass/fail thresholds: review results against the preserved
baseline and approve quantitative criteria separately.

After this initial run is reviewed, separately approve stages for original 60 FPS
B-frame footage; multiple viewers; bandwidth/jitter/loss and interruption recovery;
concurrent Coral; concurrent CUDA; actual low/high camera streams; stream-copy
recordings/snapshots; and timestamped overlay alignment. Include slow-consumer queue
drops, camera connection counts, process failure and recording pre-roll tests.
Do not run any of these stages under the initial single-viewer approval.

**Decision requested:** approve or revise this contained, MSE-only evaluation and
its proposed instrumentation/SSH transport. No installation or implementation has
been performed, and no final Raven architecture or bundling choice is proposed.
