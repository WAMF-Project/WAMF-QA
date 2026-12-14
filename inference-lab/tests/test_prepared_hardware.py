"""Opt-in byte-exact tensor and model-output regression for new video path."""
import os,tempfile,unittest
from pathlib import Path
from PIL import Image
from lab.config import fixtures,MODEL_ID,STATE
from lab.controller import Laboratory
from lab.preprocess import prepare_rgb

@unittest.skipUnless(os.environ.get('INFERENCE_LAB_HARDWARE_TESTS')=='1','Opt-in hardware')
class PreparedHardware(unittest.TestCase):
 def test_tensors_outputs_and_mapping(self):
  lab=Laboratory()
  try:
   for image_id in ['blue-tit-full','great-tit-full','robin-full']:
    with Image.open(fixtures()[image_id]['path']) as image:rgb=image.convert('RGB');w,h=rgb.size;data=rgb.tobytes()
    with tempfile.TemporaryDirectory(dir=STATE) as folder:
     raw=Path(folder)/'source.rgb';raw.write_bytes(data)
     for region in [None,[.25,.2,.75,.85]]:
      tensor,crop,timing=prepare_rgb(data,w,h,region,as_array=True);path=Path(folder)/'tensor.rgb';path.write_bytes(tensor.tobytes())
      for backend in ['cpu','coral']:
       worker=lab.workers[backend]
       before=worker.request('detect',path=str(raw),raw_size=[w,h],threshold=.3,region=region,model=MODEL_ID)
       after=worker.request('detect',path=str(path),prepared=dict(width=w,height=h,crop_box=crop),threshold=.3,region=region,model=MODEL_ID)
       self.assertEqual(before['image']['input_tensor_sha256'],after['image']['input_tensor_sha256'])
       self.assertEqual(before['output_sha256'],after['output_sha256'])
       self.assertEqual(before['detections'],after['detections'])
  finally:lab.close()
if __name__=='__main__':unittest.main()
