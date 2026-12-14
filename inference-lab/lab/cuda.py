"""Isolated SSDLite CUDA worker adapter. Torch is imported only by its worker."""
import hashlib
import os
from pathlib import Path
import sys
import sysconfig
import time

from lab.config import ROOT
from lab.controller import WorkerClient
from lab.live import options

MODEL_ID = 'ssdlite320-mobilenet-v3-coco'
MODEL_NAME = 'ssdlite320_mobilenet_v3_large_coco-a79551df.pth'
MODEL_SHA = 'a79551df90c79834bcd3bb3845ef9d966b5449a3a9b2833ae8404778ca5d65d2'
MODEL_URL = 'https://download.pytorch.org/models/' + MODEL_NAME


def cuda_options(data, config):
    if data.get('backend') != 'cuda' or data.get('model', MODEL_ID) != MODEL_ID or data.get('region') is not None:
        raise ValueError('CUDA POC requires SSDLite and a full frame')
    validated = options(dict(data, backend='cpu', model='mobiledet-coco'), config)
    return dict(validated, backend='cuda', model=MODEL_ID)


def prepare_frame(rgb, width, height, region):
    if region is not None or len(rgb) != width*height*3:
        raise ValueError('Expected complete native-resolution RGB frame')
    # The model performs its own GPU float conversion/normalisation and resize.
    return rgb, [0, 0, width, height], {'video_preprocessing_ms':0}


def mapped_detections(boxes, classes, scores, categories, width, height, threshold):
    detections = []
    for index, (box, cls, score) in enumerate(zip(boxes, classes, scores)):
        if score < threshold:
            continue
        x0, y0, x1, y1 = box
        x0, x1 = max(0., min(width, x0)), max(0., min(width, x1))
        y0, y1 = max(0., min(height, y0)), max(0., min(height, y1))
        if x1 <= x0 or y1 <= y0:
            continue
        detections.append({'index':index,'class_id':cls,'label':categories[cls], 'confidence':score,
            'box_pixels':{'x':x0,'y':y0,'width':x1-x0,'height':y1-y0},
            'box_yxyx':[y0/height,x0/width,y1/height,x1/width]})
    return detections


class CudaWorkerClient(WorkerClient):
    def __init__(self, config):
        super().__init__('cpu', config)
        self.backend = 'cuda'

    def command(self):
        return [str(ROOT/'.runtime-lab/venvs/cuda-py314/bin/python'), '-B', '-u',
                str(ROOT/'inference-lab/cuda_worker.py'), '--parent', str(os.getpid())]


class CudaDetector:
    def __init__(self):
        import torch
        import torchvision
        from torchvision.models.detection import ssdlite320_mobilenet_v3_large, SSDLite320_MobileNet_V3_Large_Weights
        if sys.version_info[:2] != (3,14) or sysconfig.get_config_var('Py_GIL_DISABLED') != 0:
            raise RuntimeError('Python 3.14 standard GIL required')
        if (torch.__version__ != '2.10.0+cu126' or torchvision.__version__ != '0.25.0+cu126'
                or torch.version.cuda != '12.6' or torch.backends.cudnn.version() != 91002):
            raise RuntimeError('Pinned CUDA stack identity differs')
        if not torch.cuda.is_available() or torch.cuda.get_device_capability(0) != (6,1):
            raise RuntimeError('P2000 CUDA unavailable; no CPU fallback')
        if torch.cuda.get_device_name(0) != 'Quadro P2000' or 'sm_60' not in torch.cuda.get_arch_list():
            raise RuntimeError('Unexpected GPU/architecture coverage')
        path = ROOT/'.runtime-lab/cuda-models'/MODEL_NAME
        if hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA:
            raise RuntimeError('SSDLite model checksum differs; no automatic download')
        torch.set_num_threads(4)
        self.torch = torch
        self.model = ssdlite320_mobilenet_v3_large(weights=None, weights_backbone=None).eval().to('cuda:0')
        self.model.load_state_dict(torch.load(path, map_location='cpu', weights_only=True))
        if not all(p.is_cuda for p in self.model.parameters()):
            raise RuntimeError('Model has CPU parameters')
        self.categories = SSDLite320_MobileNet_V3_Large_Weights.COCO_V1.meta['categories']
        self.invocations = 0
        self.identity = {'backend':'cuda','model_id':MODEL_ID,'model_sha256':MODEL_SHA,'model_url':MODEL_URL,
            'torch':torch.__version__,'torchvision':torchvision.__version__,'python':sys.version.split()[0],
            'cuda_runtime':torch.version.cuda,'cudnn':torch.backends.cudnn.version(),
            'compiled_architectures':torch.cuda.get_arch_list(),'gpu':torch.cuda.get_device_name(0),
            'compute_capability':list(torch.cuda.get_device_capability(0)),'device':'cuda:0',
            'parameters_all_cuda':True,'input':'native RGB -> CUDA float [0,1] -> torchvision 320x320 transform',
            'output':'torchvision maps boxes back to native input dimensions; no extra scale factor'}

    def diagnostics(self):
        t = self.torch
        return {'pid':os.getpid(),'uid':os.getuid(),'loaded':True,'identity':self.identity,
                'cuda_memory_allocated':t.cuda.memory_allocated(),'cuda_memory_reserved':t.cuda.memory_reserved()}

    def detect(self, path, prepared, threshold):
        import numpy as np
        t = self.torch
        begin = time.perf_counter()
        width, height = prepared['width'], prepared['height']
        if not (8 <= width and 8 <= height and width*height <= 8_294_400) or prepared['crop_box'] != [0,0,width,height]:
            raise ValueError('CUDA POC accepts full-frame RGB only')
        raw = Path(path).read_bytes()
        if len(raw) != width*height*3:
            raise ValueError('RGB transfer size mismatch')
        array = np.frombuffer(raw, dtype=np.uint8).reshape(height,width,3).copy()
        with t.inference_mode():
            image = t.from_numpy(array).permute(2,0,1).to(device='cuda:0', dtype=t.float32).div_(255.)
            t.cuda.synchronize()
            ready = time.perf_counter()
            output = self.model([image])[0]
            t.cuda.synchronize()
            inferred = time.perf_counter()
            if not image.is_cuda or not all(v.is_cuda for v in output.values()):
                raise RuntimeError('CUDA device invariant failed; CPU fallback forbidden')
            boxes, classes, scores = (output[k].cpu().tolist() for k in ('boxes','labels','scores'))
        detections = mapped_detections(boxes, classes, scores, self.categories, width, height, threshold)
        done = time.perf_counter()
        self.invocations += 1
        return {'backend':'cuda','model_id':MODEL_ID,'image':{'width':width,'height':height},
            'detections':detections,'detection_count':len(detections),'invocation_number':self.invocations,
            'timing':{'preprocessing_ms':(ready-begin)*1000,'invoke_ms':(inferred-ready)*1000,
                      'postprocessing_ms':(done-inferred)*1000,'total_ms':(done-begin)*1000},
            'hardware':{'device':'cuda:0','input_cuda':True,'outputs_cuda':True,'model_parameters_cuda':True,
                        'cuda_memory_allocated':t.cuda.memory_allocated(),'cuda_memory_reserved':t.cuda.memory_reserved()}}
