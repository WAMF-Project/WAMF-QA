"""Small local configuration and immutable verified model identities."""

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".runtime-lab"
STATE = LOCAL / "inference-lab"
MODEL_ID = "mobiledet-coco"
FILES = {
    "cpu": (
        "cpu_model.tflite",
        "90bb33a634e041914cc1819aa5df99818e6c396c4d2db952c0fd7a9cffc4724f",
    ),
    "coral": (
        "edgetpu_model.tflite",
        "4a2be2bbb614e576d56dcb914fa52752bf0f13411512710d355d97faa1b35641",
    ),
    "labels": (
        "labelmap.txt",
        "6884be1f4f35344c499f944a1c168a34d837f7f7578f203fba95b3ede42fac09",
    ),
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def settings():
    native = ROOT / "inference-lab/reports/s3d2b2-native.json"
    delegate = (
        ROOT / json.loads(native.read_text())["library"]
        if native.exists()
        else LOCAL / "native/missing/libedgetpu.so.1.0"
    )
    default = dict(
        cpu_python=str(LOCAL / "venvs/coral-e1-py314/bin/python"),
        coral_python=str(LOCAL / "venvs/coral-e1-py314/bin/python"),
        delegate=str(delegate),
        device="pci:0",
        threads=4,
        timeout_s=30,
        models_dir=str(LOCAL / "detection-models"),
    )
    override = Path(
        os.environ.get("INFERENCE_LAB_CONFIG", str(STATE / "settings.json"))
    )
    if override.exists():
        values = json.loads(override.read_text())
        if not set(values).issubset(default):
            raise ValueError("Unknown local setting")
        default.update(values)
    return default


def fixtures():
    result = {}
    for f in json.loads((ROOT / "inference-lab/fixtures.json").read_text())["fixtures"]:
        path = LOCAL / "fixtures" / (f["id"] + ".png")
        if path.exists():
            result[f["id"]] = dict(
                id=f["id"],
                label=f["id"],
                path=str(path),
                sha256=digest(path),
                provenance="Frozen synthetic CPU fixture",
            )
    for f in [
        f
        for manifest in ["corpus-s3d2a2.json", "corpus-detection.json", "corpus-external.json"]
        for f in json.loads((ROOT / "inference-lab" / manifest).read_text())["fixtures"]
    ]:
        path = ROOT / f["file"]
        if path.exists():
            if digest(path) != f["sha256"]:
                raise ValueError("Frozen corpus changed: " + f["id"])
            result[f["id"]] = dict(
                id=f["id"],
                label=f["id"],
                path=str(path),
                sha256=f["sha256"],
                provenance={k: v for k, v in f.items() if k != "file"},
            )
    return result
