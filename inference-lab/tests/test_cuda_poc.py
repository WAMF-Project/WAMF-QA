"""CUDA configuration/coordinates/ownership contracts without loading torch."""
import unittest
from unittest.mock import patch

from lab.config import settings
from lab.cuda import MODEL_ID, CudaWorkerClient, cuda_options, mapped_detections, prepare_frame
from go2rtc_eval.coral_poc import CoralExperiment
from go2rtc_eval.cuda_poc import CudaExperiment, gpu_sample


class CudaPOCTests(unittest.TestCase):
    def test_backend_settings_preserve_coral_and_five_fps(self):
        self.assertEqual(CoralExperiment.backend,'coral')
        self.assertEqual(CoralExperiment.model_id,'mobiledet-coco')
        self.assertEqual(CudaExperiment.backend,'cuda')
        cfg=cuda_options({'source':'rtsp://127.0.0.1:18554/qa_preview','backend':'cuda'},settings())
        self.assertEqual(cfg['model'],MODEL_ID);self.assertEqual(cfg['fps'],5);self.assertEqual(cfg['threshold'],.5)
        with self.assertRaises(ValueError):cuda_options(dict(cfg,region=[0,0,1,1]),settings())
        with self.assertRaises(ValueError):cuda_options(dict(cfg,backend='cpu'),settings())

    def test_full_rgb_transfer_and_native_box_coordinates(self):
        rgb=bytes(32*16*3)
        raw,crop,timing=prepare_frame(rgb,32,16,None)
        self.assertIs(raw,rgb);self.assertEqual(crop,[0,0,32,16])
        with self.assertRaises(ValueError):prepare_frame(rgb[:-1],32,16,None)
        result=mapped_detections([[320,72,960,648],[-4,0,4,4]],[16,1],[.9,.4],['unused']*16+['bird'],1280,720,.5)
        self.assertEqual(len(result),1);self.assertEqual(result[0]['label'],'bird');self.assertEqual(result[0]['class_id'],16)
        self.assertEqual(result[0]['box_pixels'],{'x':320,'y':72,'width':640,'height':576})
        self.assertEqual(result[0]['box_yxyx'],[.1,.25,.9,.75])

    def test_worker_is_separate_python314_owned_process(self):
        worker=CudaWorkerClient(settings());cmd=worker.command()
        self.assertIn('cuda-py314/bin/python',cmd[0]);self.assertTrue(cmd[3].endswith('cuda_worker.py'))
        self.assertIn('--parent',cmd);self.assertEqual(worker.backend,'cuda')

    def test_gpu_sampler_accounts_for_worker_pid(self):
        from types import SimpleNamespace
        with patch('go2rtc_eval.cuda_poc.command',side_effect=[
            SimpleNamespace(stdout='Quadro P2000, GPU-test, 580.196.07, 21, 165, 5120\n'),
            SimpleNamespace(stdout='123, 160\n')]):
            row=gpu_sample()
        self.assertEqual(row['gpu_utilization_percent'],21)
        self.assertEqual(row['compute_processes'],[{'pid':123,'memory_mib':160}])


if __name__=='__main__':unittest.main()
