"""Owned, finite-request CUDA worker using the existing newline JSON protocol."""
import argparse
import ctypes
import json
import os
import resource
import signal
import sys
import traceback


def main():
    p=argparse.ArgumentParser();p.add_argument('--parent',type=int,required=True);a=p.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    if os.getppid()!=a.parent or ctypes.CDLL(None).prctl(1,signal.SIGKILL,0,0,0)!=0 or os.getppid()!=a.parent:
        raise RuntimeError('Worker parent disappeared')
    from lab.cuda import CudaDetector, MODEL_ID
    model=None
    print(json.dumps({'id':0,'ready':True,'uid':os.getuid(),'pid':os.getpid()}),flush=True)
    for line in sys.stdin:
        request={}
        try:
            request=json.loads(line);action=request['action']
            if action in ('load','detect'):
                if request.get('model')!=MODEL_ID:raise ValueError('Unknown CUDA model')
                if model is None:model=CudaDetector()
                result=model.identity if action=='load' else model.detect(request['path'],request['prepared'],request['threshold'])
            elif action=='diagnostics':
                result=model.diagnostics() if model else {'loaded':False,'pid':os.getpid()}
            elif action=='shutdown':
                print(json.dumps({'id':request['id'],'ok':True,'result':{'loaded':False}}),flush=True)
                break
            else:raise ValueError('Unsupported CUDA worker action')
            response={'id':request['id'],'ok':True,'result':result}
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            response={'id':request.get('id'),'ok':False,'error':{'code':'cuda_error','message':str(error)}}
        print(json.dumps(response,allow_nan=False),flush=True)
    # Process exit destroys the CUDA context and releases all GPU allocations.


if __name__=='__main__':main()
