"""Small repeatable persistent-worker CPU/Coral benchmark; requires exclusive Coral."""

import argparse
import json
import math
import statistics
import time

from lab.config import ROOT, LOCAL, MODEL_ID, fixtures
from lab.controller import Laboratory

METRICS = ["preprocessing_ms", "invoke_ms", "postprocessing_ms", "total_ms"]


def percentile(values, fraction=0.95):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


def iou(a, b):
    ay0, ax0, ay1, ax1 = a
    by0, bx0, by1, bx1 = b
    overlap = max(0, min(ax1, bx1) - max(ax0, bx0)) * max(
        0, min(ay1, by1) - max(ay0, by0)
    )
    total = (
        max(0, ax1 - ax0) * max(0, ay1 - ay0)
        + max(0, bx1 - bx0) * max(0, by1 - by0)
        - overlap
    )
    return overlap / total if total else 0.0


def differences(cpu, coral):
    unmatched = list(coral["detections"])
    matches = []
    missing = []
    for detection in cpu["detections"]:
        same = [d for d in unmatched if d["class_id"] == detection["class_id"]]
        best = (
            max(same, key=lambda d: iou(d["box_yxyx"], detection["box_yxyx"]))
            if same
            else None
        )
        if best is None or iou(best["box_yxyx"], detection["box_yxyx"]) == 0:
            missing.append(detection)
            continue
        unmatched.remove(best)
        matches.append(
            dict(
                label=detection["label"],
                class_id=detection["class_id"],
                cpu_score=detection["confidence"],
                coral_score=best["confidence"],
                confidence_delta=best["confidence"] - detection["confidence"],
                iou=iou(detection["box_yxyx"], best["box_yxyx"]),
                box_coordinate_delta=[
                    b - a for a, b in zip(detection["box_yxyx"], best["box_yxyx"])
                ],
            )
        )
    raw = max(
        abs(a - b)
        for a, b in zip(
            cpu["raw_outputs"]["scores"][0], coral["raw_outputs"]["scores"][0]
        )
    )
    return dict(
        cpu_count=cpu["detection_count"],
        coral_count=coral["detection_count"],
        input_equal=cpu["image"]["input_tensor_sha256"]
        == coral["image"]["input_tensor_sha256"],
        matches=matches,
        cpu_only=missing,
        coral_only=unmatched,
        slotwise_raw_score_max_delta=raw,
        raw_output_exact=cpu["raw_outputs"] == coral["raw_outputs"],
    )


def run(sustained, run_id="initial"):
    directory = LOCAL / (
        "evidence/s3d2b2/benchmark"
        if run_id == "initial"
        else "evidence/s3d2b2/benchmark-" + run_id
    )
    directory.mkdir(exist_ok=False)
    target = ROOT / (
        "inference-lab/reports/s3d2b2-benchmark.json"
        if run_id == "initial"
        else "inference-lab/reports/s3d2b2-benchmark-" + run_id + ".json"
    )
    assert not target.exists()
    available = fixtures()
    frozen = json.loads(
        (ROOT / "inference-lab/benchmark-detection-corpus.json").read_text()
    )["fixtures"]
    corpus = {row["id"]: available[row["id"]] for row in frozen}
    assert all(corpus[row["id"]]["sha256"] == row["sha256"] for row in frozen)
    assert len(corpus) == 18
    all_samples = {b: [] for b in ["cpu", "coral"]}
    references = {}
    cold = []
    determinism = {}
    runs = []
    loads = []
    for iteration in range(3):
        lab = Laboratory()
        order = ["cpu", "coral"] if iteration % 2 == 0 else ["coral", "cpu"]
        run_rows = []
        try:
            for backend in order:
                identity = lab.workers[backend].request("load", model=MODEL_ID)
                cold.append(
                    dict(
                        run=iteration,
                        backend=backend,
                        worker_startup_ms=lab.workers[backend].startup_ms,
                        identity=identity,
                    )
                )
                measured = []
                for name, row in corpus.items():
                    expected = None
                    stable = True
                    for index in range(19):
                        result = lab.detect(backend, row["path"], 0.5, MODEL_ID)
                        hashes = result["output_sha256"]
                        if expected is None:
                            expected = hashes
                        stable = stable and hashes == expected
                        key = backend + ":" + name
                        if key not in references:
                            references[key] = result
                        stable = stable and hashes == references[key]["output_sha256"]
                        if index >= 4:
                            sample = dict(
                                fixture=name,
                                timing=result["timing"],
                                resources=result["resources"],
                            )
                            all_samples[backend].append(sample)
                            measured.append(sample)
                        if index == 0:
                            run_rows.append(
                                dict(fixture=name, backend=backend, result=result)
                            )
                    determinism[f"{iteration}:{backend}:{name}"] = stable
                runs.append(
                    dict(
                        run=iteration,
                        backend=backend,
                        metrics={
                            m: statistics.median(s["timing"][m] for s in measured)
                            for m in METRICS
                        },
                    )
                )
                loads.append(list(__import__("os").getloadavg()))
                print("Paired benchmark", iteration, backend, "completed", flush=True)
            (directory / f"run-{iteration}.json").write_text(
                json.dumps(run_rows, indent=2) + "\n"
            )
        finally:
            lab.close()
    sustained_results = {}
    for backend in ["cpu", "coral"]:
        lab = Laboratory()
        try:
            lab.workers[backend].request("load", model=MODEL_ID)
            # Warm every image once, then measure a fixed sustained workload.
            for row in corpus.values():
                lab.detect(backend, row["path"], 0.5, MODEL_ID)
            before = lab.workers[backend].request("diagnostics")
            start = time.perf_counter()
            checkpoints = []
            latencies = []
            stable = True
            rows = list(corpus.items())
            for index in range(sustained):
                name, row = rows[index % len(rows)]
                result = lab.detect(backend, row["path"], 0.5, MODEL_ID)
                stable = (
                    stable
                    and result["output_sha256"]
                    == references[backend + ":" + name]["output_sha256"]
                )
                latencies.append(result["timing"]["invoke_ms"])
                if (index + 1) % 200 == 0:
                    checkpoints.append(
                        dict(
                            count=index + 1,
                            elapsed_s=time.perf_counter() - start,
                            resources=result["resources"],
                            hardware=result["hardware"],
                        )
                    )
            duration = time.perf_counter() - start
            after = lab.workers[backend].request("diagnostics")
            sustained_results[backend] = dict(
                invocations=sustained,
                duration_s=duration,
                inferences_per_s=sustained / duration,
                cpu_seconds=after["memory"]["cpu_seconds"]
                - before["memory"]["cpu_seconds"],
                cpu_percent_one_core=(
                    after["memory"]["cpu_seconds"] - before["memory"]["cpu_seconds"]
                )
                / duration
                * 100,
                invoke_median_ms=statistics.median(latencies),
                invoke_p95_ms=percentile(latencies),
                deterministic=stable,
                before=before,
                after=after,
                checkpoints=checkpoints,
            )
            print("Sustained", backend, sustained, "completed", flush=True)
        finally:
            lab.close()
    summary = {
        backend: dict(
            metrics={
                m: dict(
                    median=statistics.median(s["timing"][m] for s in samples),
                    p95=percentile([s["timing"][m] for s in samples]),
                )
                for m in METRICS
            },
            measured_count=len(samples),
            rss_kib=dict(
                median=statistics.median(s["resources"]["rss_kib"] for s in samples),
                maximum=max(s["resources"]["rss_kib"] for s in samples),
            ),
            peak_rss_kib=max(s["resources"]["peak_rss_kib"] for s in samples),
        )
        for backend, samples in all_samples.items()
    }
    result = dict(
        runtime="E1: CPython 3.14.11 / NumPy 2.5.5 / LiteRT 2.4.1 / feranick 16.0TF2.19.1-1",
        threshold=0.5,
        warmup_per_fixture=4,
        measured_per_fixture=15,
        independent_runs=3,
        summary=summary,
        cold=cold,
        per_run=runs,
        load_samples=loads,
        determinism=determinism,
        comparisons={
            name: differences(references["cpu:" + name], references["coral:" + name])
            for name in corpus
        },
        reference_results=references,
        sustained=sustained_results,
        limitations=[
            "Greedy same-class geometric matching is diagnostic, not an accuracy metric",
            "No cross-hardware equality assumption",
            "Total timing is decode-to-postprocess; worker IPC is outside that boundary",
            "CPU percent uses measured process CPU time, one core = 100%",
        ],
    )
    (directory / "all-timing-samples.json").write_text(json.dumps(all_samples) + "\n")
    target.write_text(json.dumps(result, indent=2) + "\n")
    assert all(determinism.values()) and all(
        s["deterministic"] for s in sustained_results.values()
    ), "Preserve evidence and investigate nondeterminism"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sustained", type=int, default=2000)
    parser.add_argument("--run-id", default="initial")
    args = parser.parse_args()
    import re

    if not re.fullmatch(r"[a-z0-9-]{1,48}", args.run_id):
        parser.error("Use a simple lowercase run ID")
    if not 200 <= args.sustained <= 10000:
        parser.error("Use a bounded 200..10000 sustained invocations")
    run(args.sustained, args.run_id)
