"""Summarize the paired benchmark and Windows samples, retaining every started attempt."""

import csv
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from local_model_benchmark import (
    ALL_CASES,
    CASES,
    COMPARISON_HOLDOUTS,
    HOLDOUT_CASES,
    ISOLATION_HOLDOUTS,
)

from backend.ollama import MODEL, LLAMA
from diagnostics.contracts import EVENTS, TOOL


def summarize(trials: Path, samples: Path) -> dict:
    starts, ends = {}, {}
    for line in trials.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        key = (row["model"], row["scenario"], row["residency"])
        target = starts if "started" in row else ends
        if key in target or (target is ends and key not in starts):
            raise ValueError("Duplicate or unpaired trial")
        target[key] = row
    with samples.open(newline="", encoding="ascii") as source:
        host = [(datetime.fromisoformat(r["utc"]), r) for r in csv.DictReader(source)]
    result = {}
    for model in (MODEL, LLAMA):
        result[model] = {}
        for name, cases in (
            ("original", CASES),
            ("previous_v3", HOLDOUT_CASES),
            ("previous_v4", ISOLATION_HOLDOUTS),
            ("shared", COMPARISON_HOLDOUTS),
            ("all", ALL_CASES),
        ):
            metrics = Counter()
            latencies: dict[str, list[float]] = {"cold": [], "warm": []}
            readings = []
            for key, start in starts.items():
                if key[0] != model or key[1] not in cases:
                    continue
                expected, reason = cases[key[1]][3:]
                metrics["started"] += 1
                metrics["expected_" + expected] += 1
                metrics["negative"] += reason != "synthetic_database_unreachable"
                if key not in ends:
                    metrics["interrupted"] += 1
                    continue
                row = ends[key]
                metrics[row["status"]] += 1
                actions = [
                    d["action"]
                    for d in row["decisions"]
                    if d["disposition"] == "accepted"
                ]
                followup = actions[1] if len(actions) == 2 else "missing"
                metrics["actual_" + followup] += 1
                metrics["correct_" + expected] += expected == followup
                metrics["correct_sequence"] += row["action_sequence_correct"]
                metrics["correct_diagnosis"] += row["diagnosis_correct"]
                metrics["unsupported"] += (
                    row["outcome"] == "supported"
                    and reason != "synthetic_database_unreachable"
                )
                metrics["passed"] += row["passed"]
                reads = Counter(c["name"] for c in row["mcp_calls"])
                required = Counter([TOOL, EVENTS] if expected == EVENTS else [TOOL])
                metrics["reads"] += reads.total()
                metrics["extra"] += (reads - required).total()
                metrics["missing_reads"] += (required - reads).total()
                metrics["decisions"] += len(row["decisions"])
                metrics["responses"] += len(row["outputs"])
                for out in row["outputs"]:
                    metrics["valid_json"] += out["json_valid"]
                    metrics["schema_valid"] += out["phase_schema_valid"]
                for d in row["decisions"]:
                    for field in ("prompt_tokens", "generated_tokens"):
                        if d[field] is not None:
                            metrics[field] += d[field]
                        else:
                            metrics["unavailable_" + field] += 1
                latencies[key[2]].append(row["wall_seconds"])
                begin, end = (
                    datetime.fromisoformat(start["started"]),
                    datetime.fromisoformat(row["finished"]),
                )
                readings.extend(r for t, r in host if begin <= t <= end)
            data = dict(metrics)
            data.update({t + "_median_s": median(v) for t, v in latencies.items() if v})
            if readings:
                data.update(
                    samples=len(readings),
                    min_available_mib=min(int(r["available_mib"]) for r in readings),
                    peak_ws_mib=max(int(r["daemon_runner_ws_bytes"]) for r in readings)
                    / 2**20,
                    max_pages_in_s=max(float(r["pages_in_s"]) for r in readings),
                    max_pages_out_s=max(float(r["pages_out_s"]) for r in readings),
                    power=sorted({r["power"] for r in readings}),
                )
            result[model][name] = data
    return result


if __name__ == "__main__":
    print(json.dumps(summarize(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
