"""Offline E1/E2 provisioning from previously publisher-verified CPU wheel locks."""

import argparse
import json
import subprocess

from prepare import ROOT, LOCAL, digest
from install import environment, run


def prepare(name):
    control = {"e1": "d", "e2": "c"}[name]
    venv = LOCAL / f"venvs/coral-{name}-py314"
    assert not venv.exists(), "Preserve existing environments"
    evidence = LOCAL / f"evidence/s3d2b2/{name}"
    evidence.mkdir(exist_ok=False)
    python = LOCAL / "python/cpython-3.14.11-linux-x86_64-gnu/bin/python3.14"
    records = json.loads(
        (ROOT / f"runtime-lab/reports/candidate-{control}-wheels.json").read_text()
    )
    wheels = LOCAL / f"downloads/wheels-candidate-{control}-py314"
    assert all(digest(wheels / r["filename"]) == r["sha256"] for r in records)
    subprocess.run(
        [str(python), "-B", "-m", "venv", str(venv)], env=environment(), check=True
    )
    target = venv / "bin/python"
    pip_record = json.loads(
        (ROOT / "runtime-lab/reports/bootstrap-wheel.json").read_text()
    )
    wheel = LOCAL / "downloads" / pip_record["filename"]
    assert digest(wheel) == pip_record["sha256"]
    pip = [target, "-m", "pip", "--isolated", "--disable-pip-version-check"]
    run(
        [
            *pip,
            "install",
            "--no-index",
            "--no-deps",
            "--no-cache-dir",
            "--upgrade",
            wheel,
        ],
        evidence / "bootstrap.log",
    )
    lock = ROOT / f"runtime-lab/manifests/coral-{name}-linux-x86_64-cp314.lock.txt"
    assert not lock.exists()
    lock.write_text(
        (
            ROOT
            / f"runtime-lab/manifests/candidate-{control}-linux-x86_64-cp314.lock.txt"
        ).read_text()
    )
    run(
        [
            *pip,
            "install",
            "--no-index",
            "--find-links",
            wheels,
            "--only-binary=:all:",
            "--require-hashes",
            "--no-cache-dir",
            "-r",
            lock,
        ],
        evidence / "install.log",
    )
    run([*pip, "check"], evidence / "pip-check.txt")
    inventory = subprocess.run(
        [str(target), "-B", str(ROOT / "runtime-lab/inventory.py")],
        env=environment(),
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    result = json.loads(inventory.stdout)
    assert (
        result["installed"]
        == json.loads(
            (
                ROOT / f"runtime-lab/reports/candidate-{control}-inventory.json"
            ).read_text()
        )["installed"]
    )
    (ROOT / f"runtime-lab/reports/coral-{name}-inventory.json").write_text(
        inventory.stdout
    )
    (evidence / "imports.stderr").write_text(inventory.stderr)
    print(
        name,
        "installed offline, inventory matches",
        control,
        "pip check/native imports passed",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("environment", choices=["e1", "e2"])
    prepare(parser.parse_args().environment)
