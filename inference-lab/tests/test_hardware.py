"""Explicit opt-in hardware checks; both Frigate versions must be stopped."""

import gc
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lab.config import LOCAL, MODEL_ID, fixtures, settings
from lab.controller import Laboratory, WorkerClient, WorkerError
from lab.engine import Detector, LabError, device_state
from lab.web import create_app


@unittest.skipUnless(
    os.environ.get("INFERENCE_LAB_HARDWARE_TESTS") == "1",
    "Opt-in Coral hardware checks",
)
class Hardware(unittest.TestCase):
    def tearDown(self):
        gc.collect()
        self.assertFalse(device_state()["owned"], "Coral was not released")

    def test_compiled_model_without_delegate_cannot_run(self):
        code = (
            "import resource;resource.setrlimit(resource.RLIMIT_CORE,(0,0));from ai_edge_litert.interpreter import Interpreter;i=Interpreter(model_path="
            + repr(str(LOCAL / "detection-models/edgetpu_model.tflite"))
            + ",num_threads=4);i.allocate_tensors()"
        )
        p = subprocess.run(
            [sys.executable, "-B", "-c", code],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("edgetpu-custom-op", p.stderr)

    def test_cpu_and_coral_contract_and_hardware(self):
        lab = Laboratory()
        try:
            results = lab.compare(fixtures()["blue-tit-crop"]["path"], 0.5, MODEL_ID)
            self.assertEqual(
                results["cpu"]["image"]["input_tensor_sha256"],
                results["coral"]["image"]["input_tensor_sha256"],
            )
            self.assertTrue(results["coral"]["hardware"]["own_device_fds"])
            self.assertTrue(results["coral"]["hardware"]["device"]["owned"])
            self.assertIn("bird", [d["label"] for d in results["coral"]["detections"]])
            competitor = WorkerClient("coral")
            try:
                with self.assertRaises(WorkerError) as caught:
                    competitor.request("load", model=MODEL_ID)
                self.assertEqual(caught.exception.code, "device_busy")
            finally:
                competitor.close()
            for name in ["cpu", "coral"]:
                identity = lab.workers[name].request("load", model=MODEL_ID)
                self.assertEqual(identity["input"]["shape"], [1, 320, 320, 3])
                self.assertEqual(identity["outputs"]["boxes"]["shape"], [1, 10, 4])
                self.assertEqual(lab.workers[name].uid, 1000)
        finally:
            lab.close()

    def test_missing_delegate_and_unavailable_device(self):
        for change, expected in [
            ({"delegate": "/missing/libedgetpu.so"}, "delegate_missing"),
            ({"device": "pci:99"}, "delegate_initialization"),
        ]:
            client = WorkerClient("coral", dict(settings(), **change))
            try:
                with (
                    self.subTest(change=change),
                    self.assertRaises(WorkerError) as caught,
                ):
                    client.request("load", model=MODEL_ID)
                self.assertEqual(caught.exception.code, expected)
            finally:
                client.close()

    def test_invalid_model_and_backend_mismatch(self):
        with tempfile.TemporaryDirectory(dir=LOCAL / "tmp") as folder:
            path = Path(folder) / "invalid.tflite"
            path.write_bytes(b"invalid model")
            with self.assertRaises(LabError) as caught:
                Detector("coral", MODEL_ID, settings(), model_override=path)
            self.assertEqual(caught.exception.code, "model_identity")
        with self.assertRaises(LabError) as caught:
            Detector(
                "cpu",
                MODEL_ID,
                settings(),
                model_override=LOCAL / "detection-models/edgetpu_model.tflite",
            )
        self.assertEqual(caught.exception.code, "model_backend_mismatch")

    def test_inference_failure_and_invalid_image(self):
        detector = Detector("cpu", MODEL_ID, settings())
        try:
            with self.assertRaises(LabError) as caught:
                detector.detect("/missing/image.png", 0.5)
            self.assertEqual(caught.exception.code, "image")

            class Broken:
                def set_tensor(self, *args):
                    pass

                def invoke(self):
                    raise RuntimeError("Injected invocation failure")

            original = detector.interpreter
            detector.interpreter = Broken()
            with self.assertRaises(LabError) as caught:
                detector.detect(fixtures()["blue-tit-crop"]["path"], 0.5)
            self.assertEqual(caught.exception.code, "inference")
            detector.interpreter = original
        finally:
            detector.close()

    def test_timeout_release_and_worker_restart(self):
        client = WorkerClient("coral")
        try:
            client.request("load", model=MODEL_ID)
            first = client.process
            with self.assertRaises(WorkerError) as caught:
                client.request("diagnostics", timeout=0)
            self.assertEqual(caught.exception.code, "worker_timeout")
            self.assertIsNotNone(first.poll())
            self.assertFalse(device_state()["owned"])
            client.request("load", model=MODEL_ID)
            self.assertNotEqual(client.process.pid, first.pid)
            self.assertTrue(
                client.request(
                    "detect",
                    path=fixtures()["robin-crop"]["path"],
                    threshold=0.5,
                    model=MODEL_ID,
                )["hardware"]["own_device_fds"]
            )
        finally:
            client.close()

    def test_real_ui_comparison_and_release(self):
        lab = Laboratory()
        app = create_app(lab)
        try:
            with app.test_client() as client:
                response = client.post(
                    "/api/compare",
                    json=dict(image_id="blue-tit-crop", threshold=0.5, model=MODEL_ID),
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.json["errors"])
                self.assertTrue(
                    response.json["results"]["coral"]["hardware"]["own_device_fds"]
                )
                self.assertEqual(client.post("/api/release").status_code, 200)
                self.assertFalse(device_state()["owned"])
        finally:
            lab.close()


if __name__ == "__main__":
    unittest.main()
