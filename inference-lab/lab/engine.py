"""Interpreter-only CPU/Coral detection. Each worker owns one reusable model."""

import gc
import hashlib
import importlib.metadata
import math
import os
from pathlib import Path
import resource
import time

import numpy as np
from PIL import Image, ImageOps
from ai_edge_litert.interpreter import Interpreter, load_delegate

from lab.config import FILES, MODEL_ID, digest

Image.MAX_IMAGE_PIXELS = 20_000_000


class LabError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def device_state():
    result = dict(
        node="/dev/apex_0",
        exists=Path("/dev/apex_0").exists(),
        readable_writable=os.access("/dev/apex_0", os.R_OK | os.W_OK),
        owned=None,
        temperature_c=None,
    )
    for file, key, convert in [
        ("is_device_owned", "owned", lambda s: s.strip() == "1"),
        ("temp", "temperature_c", lambda s: int(s) / 1000),
    ]:
        try:
            result[key] = convert(Path("/sys/class/apex/apex_0", file).read_text())
        except (OSError, ValueError):
            pass
    return result


def memory():
    status = Path("/proc/self/status").read_text().splitlines()
    return dict(
        rss_kib=int(next(l.split()[1] for l in status if l.startswith("VmRSS:"))),
        peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        cpu_seconds=resource.getrusage(resource.RUSAGE_SELF).ru_utime
        + resource.getrusage(resource.RUSAGE_SELF).ru_stime,
        threads=len(list(Path("/proc/self/task").iterdir())),
        fds=len(list(Path("/proc/self/fd").iterdir())),
    )


def device_fds():
    found = []
    for path in Path("/proc/self/fd").iterdir():
        try:
            if os.readlink(path) == "/dev/apex_0":
                found.append(int(path.name))
        except OSError:
            pass
    return found


def tensor_detail(d):
    q = d["quantization_parameters"]
    return dict(
        index=int(d["index"]),
        name=d["name"],
        shape=d["shape"].tolist(),
        dtype=np.dtype(d["dtype"]).name,
        quantization=list(d["quantization"]),
        scales=q["scales"].tolist(),
        zero_points=q["zero_points"].tolist(),
    )


def output_roles(details):
    names = {d["name"]: d for d in details}
    base = "TFLite_Detection_PostProcess"
    expected = dict(
        boxes=base, classes=base + ":1", scores=base + ":2", count=base + ":3"
    )
    if len(details) != 4 or any(name not in names for name in expected.values()):
        raise LabError(
            "output_contract", "Expected four named SSD Detection_PostProcess outputs"
        )
    if any(names[name]["dtype"] != np.float32 for name in expected.values()):
        raise LabError("output_contract", "Detection outputs must be float32")
    return {role: names[name] for role, name in expected.items()}


def postprocess(raw, labels, width, height, threshold):
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (float, int))
        or not math.isfinite(threshold)
        or not 0 <= threshold <= 1
    ):
        raise LabError("threshold", "Confidence threshold must be between zero and one")
    boxes = np.asarray(raw["boxes"])
    classes = np.asarray(raw["classes"]).reshape(-1)
    scores = np.asarray(raw["scores"]).reshape(-1)
    count_values = np.asarray(raw["count"]).reshape(-1)
    if (
        boxes.ndim != 3
        or boxes.shape[0] != 1
        or boxes.shape[2] != 4
        or count_values.size != 1
    ):
        raise LabError("output_contract", "Invalid SSD output dimensions")
    count = float(count_values[0])
    if (
        not math.isfinite(count)
        or not count.is_integer()
        or not 0 <= count <= min(boxes.shape[1], len(classes), len(scores))
    ):
        raise LabError("output_contract", "Invalid detection count")
    detections = []
    for index in range(int(count)):
        score, class_value = float(scores[index]), float(classes[index])
        box = [float(v) for v in boxes[0, index]]
        if (
            not all(math.isfinite(v) for v in [score, class_value, *box])
            or not 0 <= score <= 1
            or not class_value.is_integer()
        ):
            raise LabError("output_contract", "Nonfinite/invalid detection values")
        class_id = int(class_value)
        if class_id not in labels:
            raise LabError("label_contract", f"Unknown class index {class_id}")
        ymin, xmin, ymax, xmax = box
        if ymin > ymax or xmin > xmax:
            raise LabError("output_contract", "Inverted bounding box")
        if score < threshold:
            continue
        x0, y0, x1, y1 = [max(0.0, min(1.0, v)) for v in [xmin, ymin, xmax, ymax]]
        detections.append(
            dict(
                index=index,
                class_id=class_id,
                label=labels[class_id],
                confidence=score,
                box_yxyx=box,
                box_pixels=dict(
                    x=x0 * width,
                    y=y0 * height,
                    width=(x1 - x0) * width,
                    height=(y1 - y0) * height,
                ),
            )
        )
    return detections


class Detector:
    def __init__(self, backend, model_id, config, *, model_override=None):
        started = time.perf_counter_ns()
        self.interpreter = None
        self.delegate = None
        self.backend = backend
        self.invocations = 0
        if backend not in ("cpu", "coral"):
            raise LabError("backend", "Backend must be CPU or Coral")
        if model_id != MODEL_ID:
            raise LabError("model", "Unknown model family")
        self.model_id = model_id
        self.config = config
        filename, expected = FILES[backend]
        self.model_path = (
            Path(model_override)
            if model_override
            else Path(config["models_dir"]) / filename
        )
        if not self.model_path.is_file():
            raise LabError("model_missing", "Model file is missing")
        actual = digest(self.model_path)
        if actual != expected:
            other = FILES["coral" if backend == "cpu" else "cpu"][1]
            raise LabError(
                "model_backend_mismatch" if actual == other else "model_identity",
                "Model identity does not match selected backend",
            )
        self.model_sha = actual
        label_path = Path(config["models_dir"]) / FILES["labels"][0]
        if digest(label_path) != FILES["labels"][1]:
            raise LabError(
                "label_identity", "Label map identity differs from verified artifact"
            )
        self.labels = {
            int(line.split(maxsplit=1)[0]): line.split(maxsplit=1)[1].strip()
            for line in label_path.read_text().splitlines()
            if line.strip()
        }
        delegate_ms = 0.0
        delegates = None
        if backend == "coral":
            library = Path(config["delegate"])
            if not library.is_file():
                raise LabError(
                    "delegate_missing", "Native delegate is missing: " + str(library)
                )
            state = device_state()
            if not state["exists"] or not state["readable_writable"]:
                raise LabError(
                    "device_access",
                    "Coral node is missing or not readable/writable by this worker",
                )
            if state["owned"]:
                raise LabError(
                    "device_busy",
                    "Coral is already owned by another process; release its owner first",
                )
            begin = time.perf_counter_ns()
            try:
                self.delegate = load_delegate(
                    str(library), {"device": config["device"]}
                )
            except Exception as exc:
                raise LabError(
                    "delegate_initialization", f"{type(exc).__name__}: {exc}"
                ) from exc
            delegate_ms = (time.perf_counter_ns() - begin) / 1e6
            delegates = [self.delegate]
        begin = time.perf_counter_ns()
        try:
            self.interpreter = Interpreter(
                model_path=str(self.model_path),
                num_threads=config["threads"],
                experimental_delegates=delegates,
            )
            constructed = time.perf_counter_ns()
            self.interpreter.allocate_tensors()
            allocated = time.perf_counter_ns()
        except Exception as exc:
            self.close()
            raise LabError(
                "model_initialization", f"{type(exc).__name__}: {exc}"
            ) from exc
        inputs = self.interpreter.get_input_details()
        if (
            len(inputs) != 1
            or inputs[0]["dtype"] != np.uint8
            or list(inputs[0]["shape"]) != [1, 320, 320, 3]
        ):
            self.close()
            raise LabError("input_contract", "Expected uint8 [1,320,320,3] input")
        self.input = inputs[0]
        if tuple(self.input["quantization"]) != (0.0078125, 128):
            self.close()
            raise LabError(
                "input_contract",
                "Unexpected input quantization; raw RGB byte policy is model-specific",
            )
        self.outputs = output_roles(self.interpreter.get_output_details())
        operations = [r["op_name"] for r in self.interpreter._get_ops_details()]
        if backend == "coral" and (
            not device_fds() or "edgetpu-custom-op" not in operations
        ):
            self.close()
            raise LabError(
                "hardware_evidence",
                "Compiled operation/device ownership evidence absent; refusing CPU fallback",
            )
        self.cold = dict(
            model_loading_ms=(allocated - started) / 1e6,
            delegate_initialization_ms=delegate_ms,
            interpreter_construction_ms=(constructed - begin) / 1e6,
            tensor_allocation_ms=(allocated - constructed) / 1e6,
        )
        self.identity = dict(
            backend=backend,
            model_id=model_id,
            model_sha256=actual,
            labels_sha256=FILES["labels"][1],
            input=tensor_detail(self.input),
            outputs={k: tensor_detail(v) for k, v in self.outputs.items()},
            delegate_sha256=digest(config["delegate"]) if backend == "coral" else None,
            delegate_path=config["delegate"] if backend == "coral" else None,
            threads=config["threads"],
            operation_names=operations,
            cold=self.cold,
        )

    def close(self):
        self.interpreter = None
        gc.collect()
        self.delegate = None
        gc.collect()
        return dict(device=device_state(), own_device_fds=device_fds(), memory=memory())

    def detect(self, path, threshold, raw_size=None, region=None, prepared=None):
        started = time.perf_counter_ns()
        cpu_before = time.process_time_ns()
        image_path = Path(path)
        transfer_ms = 0.0
        if prepared is not None:
            from lab.geometry import region_pixels
            width, height = prepared['width'], prepared['height']
            crop_box = tuple(prepared['crop_box'])
            if crop_box != region_pixels(region, width, height):
                raise LabError('image', 'Prepared tensor crop does not match region')
            tensor = np.frombuffer(image_path.read_bytes(), dtype=np.uint8)
            if tensor.size != 320*320*3:
                raise LabError('image', 'Prepared tensor must contain 320×320×3 uint8 RGB')
            tensor = tensor.reshape((1,320,320,3))
            transfer_ms = (time.perf_counter_ns()-started)/1e6
        else:
            try:
                with (
                    (Image.frombytes("RGB", tuple(raw_size), image_path.read_bytes())
                     if raw_size else Image.open(image_path)) as source,
                    ImageOps.exif_transpose(source) as oriented,
                    oriented.convert("RGB") as rgb,
                ):
                    width, height = rgb.size
                    from lab.geometry import region_pixels
                    crop_box = region_pixels(region, width, height)
                    with rgb.crop(crop_box) as crop, crop.resize((320, 320)) as resized:
                        tensor = np.ascontiguousarray(
                            np.asarray(resized, dtype=np.uint8)[None, ...]
                        )
            except Exception as exc:
                raise LabError(
                    "image", f"Invalid image: {type(exc).__name__}: {exc}"
                ) from exc
        preprocessed = time.perf_counter_ns()
        self.interpreter.set_tensor(self.input["index"], tensor)
        invocation_start = time.perf_counter_ns()
        try:
            self.interpreter.invoke()
            invocation_end = time.perf_counter_ns()
            values = {
                role: self.interpreter.get_tensor(detail["index"])
                for role, detail in self.outputs.items()
            }
        except Exception as exc:
            raise LabError("inference", f"{type(exc).__name__}: {exc}") from exc
        detections = postprocess(values, self.labels, crop_box[2]-crop_box[0], crop_box[3]-crop_box[1], threshold)
        from lab.geometry import remap
        detections = remap(detections, crop_box)
        finished = time.perf_counter_ns()
        cpu_ms = (time.process_time_ns() - cpu_before) / 1e6
        total_ms = (finished - started) / 1e6
        self.invocations += 1
        return dict(
            backend=self.backend,
            model_id=self.model_id,
            model_sha256=self.model_sha,
            image=dict(
                width=width,
                height=height,
                sha256=None if raw_size or prepared else digest(image_path),
                input_tensor_sha256=hashlib.sha256(tensor.tobytes()).hexdigest(),
            ),
            region_pixels=list(crop_box),
            region_dimensions=dict(width=crop_box[2]-crop_box[0], height=crop_box[3]-crop_box[1]),
            threshold=threshold,
            raw_detection_count=int(values["count"].reshape(-1)[0]),
            detection_count=len(detections),
            detections=detections,
            raw_outputs={k: v.tolist() for k, v in values.items()},
            output_sha256={
                k: hashlib.sha256(v.tobytes()).hexdigest() for k, v in values.items()
            },
            timing=dict(
                preprocessing_ms=(preprocessed - started) / 1e6,
                tensor_read_ms=transfer_ms,
                tensor_assignment_ms=(invocation_start - preprocessed) / 1e6,
                invoke_ms=(invocation_end - invocation_start) / 1e6,
                postprocessing_ms=(finished - invocation_end) / 1e6,
                total_ms=total_ms,
            ),
            resources=dict(
                **memory(),
                cpu_time_ms=cpu_ms,
                cpu_percent_one_core=cpu_ms / total_ms * 100,
            ),
            invocation_number=self.invocations,
            first_invocation=self.invocations == 1,
            hardware=dict(own_device_fds=device_fds(), device=device_state())
            if self.backend == "coral"
            else None,
            runtime=dict(
                python=__import__("sys").version.split()[0],
                numpy=np.__version__,
                litert=importlib.metadata.version("ai-edge-litert"),
            ),
        )
