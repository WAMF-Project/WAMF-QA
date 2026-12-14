"""Ordinary regression tests: no Coral access required."""

import io
from pathlib import Path
import sys
import unittest
import tempfile
import threading
import time
from unittest.mock import patch

import numpy as np
from PIL import Image

from lab.engine import postprocess, LabError, Detector, output_roles
from lab.controller import WorkerClient, WorkerError, Laboratory
from lab.config import MODEL_ID, LOCAL
from lab.web import create_app


class Interpretation(unittest.TestCase):
    def raw(self):
        return dict(
            boxes=np.array(
                [[[0.1, 0.2, 0.7, 0.8], [-0.1, -0.2, 1.1, 1.2]]], dtype=np.float32
            ),
            scores=np.array([[0.5, 0.49]], dtype=np.float32),
            classes=np.array([[15, 0]], dtype=np.float32),
            count=np.array([2.0], dtype=np.float32),
        )

    def test_coordinates_and_boundary(self):
        result = postprocess(self.raw(), {15: "bird", 0: "person"}, 1000, 500, 0.5)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["label"], "bird")
        self.assertAlmostEqual(result[0]["box_pixels"]["x"], 200, places=4)
        self.assertAlmostEqual(result[0]["box_pixels"]["y"], 50, places=4)
        self.assertAlmostEqual(result[0]["box_pixels"]["width"], 600, places=4)
        self.assertAlmostEqual(result[0]["box_pixels"]["height"], 300, places=4)

    def test_clip_keeps_raw_box(self):
        result = postprocess(self.raw(), {15: "bird", 0: "person"}, 1000, 500, 0.1)
        self.assertLess(result[1]["box_yxyx"][0], 0)
        self.assertEqual(
            result[1]["box_pixels"], dict(x=0, y=0, width=1000, height=500)
        )

    def test_invalid_outputs(self):
        for field, value in [
            ("count", np.array([11.0])),
            ("count", np.array([1.5])),
            ("scores", np.array([[np.nan, 1.0]])),
            ("classes", np.array([[15.5, 0]])),
        ]:
            raw = self.raw()
            raw[field] = value
            with (
                self.subTest(field=field, value=str(value)),
                self.assertRaises(LabError),
            ):
                postprocess(raw, {15: "bird", 0: "person"}, 100, 100, 0.5)
        with self.assertRaises(LabError):
            postprocess(self.raw(), {0: "person"}, 100, 100, 0.5)

    def test_invalid_thresholds(self):
        for threshold in [True, None, -0.1, 1.1, float("nan")]:
            with self.subTest(threshold=threshold), self.assertRaises(LabError):
                postprocess(self.raw(), {15: "bird", 0: "person"}, 100, 100, threshold)

    def test_output_order_is_by_name(self):
        names = [
            "TFLite_Detection_PostProcess" + suffix for suffix in ["", ":1", ":2", ":3"]
        ]
        details = [
            dict(name=name, index=i, dtype=np.float32) for i, name in enumerate(names)
        ]
        self.assertEqual(output_roles(list(reversed(details)))["boxes"]["index"], 0)
        with self.assertRaises(LabError):
            output_roles(details[:3])

    def test_backend_selection(self):
        with self.assertRaises(LabError):
            Detector("cuda", MODEL_ID, {})
        with self.assertRaises(LabError):
            Detector("cpu", "unknown", {})
        with self.assertRaises(WorkerError):
            Laboratory().detect("cuda", "ignored", 0.5, MODEL_ID)


class FakeClient(WorkerClient):
    def command(self):
        return [
            sys.executable,
            "-B",
            "-u",
            str(Path(__file__).with_name("fake_worker.py")),
        ]


class Protocol(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient("cpu")

    def tearDown(self):
        self.client.close()

    def test_persistent_worker_and_shutdown(self):
        first = self.client.request("echo")
        second = self.client.request("echo")
        self.assertEqual(first["pid"], second["pid"])
        process = self.client.process
        self.client.close()
        self.assertIsNotNone(process.poll())
        self.assertIsNone(self.client.process)

    def test_partial_line_timeout_and_restart(self):
        self.client.request("echo")
        process = self.client.process
        with self.assertRaises(WorkerError) as caught:
            self.client.request("sleep", timeout=0.05)
        self.assertEqual(caught.exception.code, "worker_timeout")
        self.assertIsNotNone(process.poll())
        self.assertNotEqual(self.client.request("echo")["pid"], process.pid)

    def test_malformed_and_mismatched_responses(self):
        for action in ["bad_json", "bad_id"]:
            with self.subTest(action=action), self.assertRaises(WorkerError) as caught:
                self.client.request(action)
            self.assertEqual(caught.exception.code, "worker_protocol")
            self.assertIsNone(self.client.process)

    def test_worker_survives_request_thread_exit(self):
        result = []
        thread = threading.Thread(
            target=lambda: result.append(self.client.request("echo"))
        )
        thread.start()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(result), 1)
        time.sleep(0.1)
        self.assertIsNone(self.client.process.poll())
        self.assertEqual(self.client.request("echo")["pid"], result[0]["pid"])

    def test_worker_failure_reports_exit(self):
        with self.assertRaises(WorkerError) as caught:
            self.client.request("exit")
        self.assertEqual(caught.exception.details["exitcode"], 23)
        self.assertIsNone(self.client.process)


class Web(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=LOCAL / "tmp")
        self.state_patch = patch("lab.web.STATE", Path(self.temp.name))
        self.state_patch.start()
        self.lab = Laboratory()
        self.app = create_app(self.lab)
        self.app.testing = True
        self.client = self.app.test_client()

    def tearDown(self):
        self.lab.close()
        self.state_patch.stop()
        self.temp.cleanup()

    def test_catalogue_and_static_assets(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        response = self.client.get("/static/lab.js")
        self.assertEqual(response.status_code, 200)
        response.close()
        self.assertTrue({"blue-tit-full", "multiple-magpies-full"}.issubset({row["id"] for row in self.client.get("/api/catalog").json["images"]}))
        self.assertEqual(self.client.get("/images/../config.py").status_code, 404)

    def test_invalid_requests_and_origin(self):
        for body in [
            dict(image_id="../secret"),
            dict(image_id="blue-tit-full", threshold=True),
            dict(image_id="blue-tit-full", threshold=2),
            dict(image_id="blue-tit-full", backend="cuda"),
        ]:
            with self.subTest(body=body):
                self.assertEqual(
                    self.client.post("/api/detect", json=body).status_code, 400
                )
        self.assertEqual(
            self.client.post(
                "/api/release", headers={"Origin": "http://untrusted.invalid"}
            ).status_code,
            403,
        )

    def test_upload_validation(self):
        self.assertEqual(
            self.client.post(
                "/api/upload", data={"image": (io.BytesIO(b"not an image"), "bad.png")}
            ).status_code,
            400,
        )
        data = io.BytesIO()
        Image.new("RGB", (32, 24), "red").save(data, format="PNG")
        data.seek(0)
        response = self.client.post(
            "/api/upload", data={"image": (data, "../../ignored.png")}
        )
        self.assertEqual(response.status_code, 200)
        image = response.json["image"]
        self.assertTrue(image["id"].startswith("upload-"))
        self.assertNotIn("path", image)
        self.assertEqual(self.client.get("/images/" + image["id"]).status_code, 200)

    def test_oversized_upload(self):
        self.assertEqual(
            self.client.post(
                "/api/upload",
                data=b"x" * (12 * 1024 * 1024 + 1),
                content_type="application/octet-stream",
            ).status_code,
            413,
        )

    def test_request_dispatch_and_partial_comparison(self):
        with patch.object(
            self.lab, "detect", return_value=dict(detection_count=1)
        ) as detect:
            response = self.client.post(
                "/api/detect",
                json=dict(image_id="blue-tit-full", backend="cpu", threshold=0.6),
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json["results"]["cpu"]["detection_count"], 1)
            self.assertEqual(detect.call_args.args[0], "cpu")
            self.assertEqual(detect.call_args.args[2], 0.6)

        def result(name, *args):
            if name == "coral":
                raise WorkerError("device_access", "Test device unavailable")
            return dict(detection_count=1)

        with patch.object(self.lab, "detect", side_effect=result):
            data = self.client.post(
                "/api/compare", json=dict(image_id="blue-tit-full")
            ).json
            self.assertIn("cpu", data["results"])
            self.assertNotIn("coral", data["results"])
            self.assertEqual(data["errors"]["coral"]["code"], "device_access")


if __name__ == "__main__":
    unittest.main()
