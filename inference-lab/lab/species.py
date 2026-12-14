"""WAMF's bundled species contract, isolated from either detector runtime."""
import hashlib
import importlib.metadata
import os
from pathlib import Path
import sys
import time
import zipfile

from lab.config import ROOT
from lab.controller import WorkerClient

MODEL = ROOT / '.runtime-lab/models/bundled-1.tflite'
MODEL_SHA = '95f59df4cff9053355abcd0b6e5e7e740f6eae19ed8cded32e2c3e8068195093'


class SpeciesClient(WorkerClient):
    def __init__(self):
        super().__init__('cpu')
        self.backend = 'species'

    def command(self):
        return [str(ROOT / '.runtime-lab/venvs/coral-e1-py314/bin/python'), '-B', '-u',
                str(ROOT / 'inference-lab/species_worker.py'), '--parent', str(os.getpid())]


class SpeciesClassifier:
    """Mirrors speciesid.py classify(): stable top five >= .05, uint8 probabilities."""
    def __init__(self):
        import numpy as np
        from ai_edge_litert.interpreter import Interpreter
        if sys.version_info[:2] != (3, 14):
            raise RuntimeError('Species classification requires Python 3.14')
        if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_SHA:
            raise RuntimeError('WAMF bundled classifier hash differs')
        self.interpreter = Interpreter(model_path=str(MODEL), num_threads=4)
        self.interpreter.allocate_tensors()
        inputs, outputs = self.interpreter.get_input_details(), self.interpreter.get_output_details()
        if len(inputs) != 1 or len(outputs) != 1:
            raise ValueError('Unexpected classifier tensors')
        self.input, self.output = inputs[0], outputs[0]
        for d, shape, quant in ((self.input, (1,224,224,3), (.0078125,128)),
                                (self.output, (1,965), (.00390625,0))):
            if d['dtype'] != np.uint8 or tuple(d['shape']) != shape or tuple(d['quantization']) != quant:
                raise ValueError('Unexpected bundled classifier contract')
        with zipfile.ZipFile(MODEL) as archive:
            self.display, self.categories = [archive.read(n).decode().splitlines() for n in
                ('probability-labels-en.txt', 'probability-labels.txt')]
        if len(self.display) != 965 or len(self.categories) != 965 or self.display[964] != 'None' or self.categories[964] != '__background__':
            raise ValueError('Unexpected bundled classifier labels')
        self.identity = {'python':sys.version.split()[0], 'litert':importlib.metadata.version('ai-edge-litert'),
            'numpy':np.__version__, 'pillow':importlib.metadata.version('Pillow'), 'model_sha256':MODEL_SHA,
            'labels':965, 'background_index':964, 'runtime':'LiteRT CPU', 'pid':os.getpid()}

    def classify(self, path, threshold):
        import numpy as np
        start = time.perf_counter()
        raw = Path(path).read_bytes()
        if len(raw) != 224*224*3:
            raise ValueError('Expected raw uint8 RGB 224x224 crop')
        tensor = np.frombuffer(raw, dtype=np.uint8).reshape(1,224,224,3).copy()
        self.interpreter.set_tensor(self.input['index'], tensor)
        self.interpreter.invoke()
        output = self.interpreter.get_tensor(self.output['index']).reshape(-1)
        scale, zero = self.output['quantization']
        scores = (output.astype(np.float32) - zero) * scale
        ranked = np.argsort(-scores, kind='stable')
        top = [{'index':int(i), 'confidence':float(scores[i]), 'species':self.display[i],
                'category_name':self.categories[i]} for i in ranked if scores[i] >= .05][:5]
        best = top[0] if top else None
        reason = ('no_usable_classification' if best is None else 'background' if best['index'] == 964
                  else 'below_threshold' if best['confidence'] <= threshold else None)
        return {'species':best['species'] if best else 'Unknown',
                'confidence':best['confidence'] if best else None, 'accepted':reason is None,
                'reason':reason, 'threshold':threshold, 'top_categories':top,
                'tensor_sha256':hashlib.sha256(raw).hexdigest(),
                'execution_ms':(time.perf_counter()-start)*1000, 'identity':self.identity}
