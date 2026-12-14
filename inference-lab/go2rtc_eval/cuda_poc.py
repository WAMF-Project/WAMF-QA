"""Python 3.14 CUDA POC: reuse the Coral supervisor, RTSP decoder and bird cards."""
import argparse
import csv
import io
import os
from pathlib import Path

from lab.config import ROOT
from lab.cuda import CudaWorkerClient, MODEL_ID, cuda_options, prepare_frame
from lab.live import LiveSession
from .coral_poc import CoralExperiment, add_species_arguments, validate_species_arguments
from .harness import command, validate_client, write_json


def gpu_sample():
    def rows(fields, kind='gpu'):
        text=command(['nvidia-smi',f'--query-{kind}='+fields,'--format=csv,noheader,nounits']).stdout
        return list(csv.reader(io.StringIO(text),skipinitialspace=True))
    g=rows('name,uuid,driver_version,utilization.gpu,memory.used,memory.total')[0]
    processes=rows('pid,used_gpu_memory','compute-apps')
    return {'name':g[0],'uuid':g[1],'driver':g[2],'gpu_utilization_percent':int(g[3]),
            'memory_used_mib':int(g[4]),'memory_total_mib':int(g[5]),
            'compute_processes':[{'pid':int(r[0]),'memory_mib':int(r[1])} for r in processes if r]}


class CudaExperiment(CoralExperiment):
    backend='cuda'
    model_id=MODEL_ID

    def make_live(self):
        self.lab.workers['cuda']=CudaWorkerClient(self.lab.config)
        return LiveSession(self.lab,jpeg_preview=False,on_result=self.cards.record,
                           settings_parser=cuda_options,frame_preparer=prepare_frame)

    def device_status(self):
        gpu=gpu_sample()
        return {'exists':gpu['name']=='Quadro P2000','readable_writable':True,
                'owned':bool(gpu['compute_processes']),'gpu':gpu}

    def start(self):
        super().start()
        for source in ('go2rtc_eval/cuda_poc.py','lab/cuda.py','cuda_worker.py','raven_cuda.py','raven-cuda.sh'):
            (self.run/('source-'+Path(source).name)).write_bytes((ROOT/'inference-lab'/source).read_bytes())

    def extra_sample(self, row):
        row['gpu']=gpu_sample()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    add_species_arguments(p)
    p.add_argument('--seconds',type=int,default=600)
    p.add_argument('--allowed-client',default='192.168.1.58')
    p.add_argument('--restream-port',type=int,default=18554)
    a=p.parse_args(argv)
    validate_species_arguments(p,a)
    if not 20<=a.seconds<=900 or not 1024<=a.restream_port<=65535 or a.restream_port in (11984,11985,8555):
        p.error('Use 20–900 seconds and a distinct unprivileged loopback restream port')
    try:validate_client('lan',a.allowed_client)
    except ValueError as e:p.error(str(e))
    a.mode='lan';a.api_port=11984;a.control_port=11985;a.client_api_port=None;a.client_control_port=None
    a.duration=a.seconds;a.setup_seconds=30;a.smoke_seconds=None
    os.umask(0o077)
    return CudaExperiment(a).execute()
