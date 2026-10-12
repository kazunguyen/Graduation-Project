"""Select a direct-flip reliability threshold on outer validation only.

Policy:
    c < tau_flip  -> final_label = 1 - grace_prediction
    otherwise     -> final_label = grace_prediction

The threshold is selected on validation by an explicit objective and compared
with the no-flip baseline.  This command is mathematical only: no GRACE, LLM,
Vertex, GPU, or verifier call is made.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, matthews_corrcoef, precision_score, recall_score


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True, help="Step 09 validation_predictions.jsonl")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--objective", choices=("mcc", "f1", "balanced_accuracy", "accuracy", "recall"), default="f1")
    parser.add_argument("--min-improvement", type=float, default=0.0, help="Require this absolute objective improvement over no-flip before enabling flips.")
    parser.add_argument("--min-recall", type=float, help="Optional safety constraint for candidate thresholds.")
    parser.add_argument("--grid-step", type=float, default=0.01)
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def metric_values(target: np.ndarray, prediction: np.ndarray) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(target, prediction)),
        "balanced_accuracy": float(balanced_accuracy_score(target, prediction)),
        "precision": float(precision_score(target, prediction, zero_division=0)),
        "recall": float(recall_score(target, prediction, zero_division=0)),
        "f1": float(f1_score(target, prediction, zero_division=0)),
        "mcc": float(matthews_corrcoef(target, prediction)),
    }


def main() -> int:
    options = parse_args()
    if not options.predictions.is_file():
        raise FileNotFoundError(options.predictions)
    if not 0 < options.grid_step <= 1 or options.min_improvement < 0 or (options.min_recall is not None and not 0 <= options.min_recall <= 1):
        raise ValueError("Invalid grid-step, min-improvement or min-recall.")
    rows = read_jsonl(options.predictions)
    required = {"record_id", "target", "grace_prediction", "reliability_probability"}
    if not rows or required - set(rows[0]):
        raise ValueError(f"Predictions must contain {sorted(required)}")
    target = np.asarray([int(row["target"]) for row in rows], dtype=int)
    grace = np.asarray([int(row["grace_prediction"]) for row in rows], dtype=int)
    probability = np.asarray([float(row["reliability_probability"]) for row in rows], dtype=float)
    if np.any((probability < 0) | (probability > 1)):
        raise ValueError("Reliability probabilities must be in [0,1].")
    output = options.output_dir.resolve()
    report_path = output / "direct_flip_selection.json"
    input_hash = sha256(options.predictions)
    config = {"objective": options.objective, "min_improvement": options.min_improvement, "min_recall": options.min_recall, "grid_step": options.grid_step}
    if output.exists():
        if not options.resume or not report_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(report_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hash or old.get("config") != config:
            raise ValueError("Resume refused: input hash or selection config changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "tau_flip": old["selected_policy"]["tau_flip"]}, indent=2))
        return 0
    baseline = metric_values(target, grace)
    candidates = sorted(set([round(i * options.grid_step, 10) for i in range(int(round(1 / options.grid_step)) + 1)] + [0.0, 1.0]))
    sweep = []
    for threshold in candidates:
        flipped = probability < threshold
        final = np.where(flipped, 1 - grace, grace)
        metrics = metric_values(target, final)
        metrics.update({"tau_flip": threshold, "flipped_count": int(np.sum(flipped)), "flip_rate": float(np.mean(flipped))})
        sweep.append(metrics)
    objective = options.objective
    eligible = [item for item in sweep if options.min_recall is None or item["recall"] >= options.min_recall]
    if not eligible:
        raise ValueError("No threshold satisfies min-recall.")
    best = max(eligible, key=lambda item: (item[objective], item["f1"], item["mcc"], -item["flip_rate"], -item["tau_flip"]))
    improvement = float(best[objective] - baseline[objective])
    enabled = improvement >= options.min_improvement and improvement > 0
    selected = {"tau_flip": float(best["tau_flip"] if enabled else 0.0), "direct_flip": bool(enabled), "objective": objective, "objective_improvement": improvement if enabled else 0.0, "flipped_count": int(best["flipped_count"] if enabled else 0), "flip_rate": float(best["flip_rate"] if enabled else 0.0)}
    final = np.where((probability < selected["tau_flip"]) & selected["direct_flip"], 1 - grace, grace)
    output_rows = [{**row, "final_prediction": int(prediction), "direct_flip_applied": bool(int(prediction) != int(row["grace_prediction"]))} for row, prediction in zip(rows, final)]
    report = {"artifact_version": "direct_flip_policy_selection_v1", "input_sha256": input_hash, "config": config, "rows": len(rows), "test_used": False, "provenance_status": "validation_only", "exploratory_only": True, "baseline_no_flip": baseline, "selected_policy": selected, "selected_metrics": metric_values(target, final), "best_candidate_before_safety_gate": best, "eligible_candidates": len(eligible), "sweep": sweep}
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(report_path, report)
    atomic_json(output / "direct_flip_policy.json", {"policy_version": "direct_flip_policy_v1", **selected, "note": "Threshold selected on outer validation; freeze before any test run."})
    atomic_jsonl(output / "validation_final_predictions.jsonl", output_rows)
    print(json.dumps({"resumed": False, "output_dir": str(output), "tau_flip": selected["tau_flip"], "direct_flip": selected["direct_flip"], "flipped_count": selected["flipped_count"], "baseline": baseline, "selected_metrics": report["selected_metrics"], "test_used": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
