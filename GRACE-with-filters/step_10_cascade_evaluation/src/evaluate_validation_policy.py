"""Evaluate the frozen reliability routing policy on outer validation only.

This is a pre-verifier validation step.  It does not call an LLM, does not
write test predictions, and does not pretend that a review route is resolved.
Because the current policy has direct_flip=false, the final label in this
report remains the original GRACE label; the report measures route coverage and
error concentration before implementing a verifier.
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
from sklearn.metrics import accuracy_score, f1_score, matthews_corrcoef, precision_score, recall_score


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reliability-run", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--allow-exploratory", action="store_true", help="Allow a post-hoc/exploratory Step 09 run.")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{number}") from exc
    return rows


def classification(y: list[int], prediction: list[int]) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(y, prediction)),
        "precision": float(precision_score(y, prediction, zero_division=0)),
        "recall": float(recall_score(y, prediction, zero_division=0)),
        "f1": float(f1_score(y, prediction, zero_division=0)),
        "mcc": float(matthews_corrcoef(y, prediction)),
    }


def route_report(rows: list[dict[str, Any]], route: str) -> dict[str, Any]:
    selected = [row for row in rows if row["route"] == route]
    if not selected:
        return {"count": 0, "coverage": 0.0, "grace_accuracy": None, "error_rate": None}
    y = [int(row["target"]) for row in selected]
    prediction = [int(row["grace_prediction"]) for row in selected]
    return {
        "count": len(selected),
        "coverage": len(selected) / len(rows),
        "grace_accuracy": float(np.mean([int(a == b) for a, b in zip(y, prediction)])),
        "error_rate": float(np.mean([int(a != b) for a, b in zip(y, prediction)])),
        "metrics": classification(y, prediction),
    }


def main() -> int:
    args = parse_args()
    run = args.reliability_run.resolve()
    manifest_path = run / "run_manifest.json"
    policy_path = run / "routing_policy.json"
    predictions_path = run / "validation_predictions.jsonl"
    if any(not path.is_file() for path in (manifest_path, policy_path, predictions_path)):
        raise FileNotFoundError("reliability-run must contain run_manifest.json, routing_policy.json and validation_predictions.jsonl")
    run_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if run_manifest.get("exploratory_only") and not args.allow_exploratory:
        raise ValueError("Step 09 is exploratory/post-hoc; pass --allow-exploratory explicitly.")
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    rows = load_jsonl(predictions_path)
    if not rows:
        raise ValueError("Validation predictions are empty.")
    required = {"record_id", "code_hash", "target", "grace_prediction", "grace_correct", "reliability_probability", "route"}
    missing = sorted(required - set(rows[0]))
    if missing:
        raise ValueError(f"Validation predictions are missing fields: {missing}")
    if any(row.get("target") is None for row in rows):
        raise ValueError("Validation target is missing.")
    if any(row.get("route") not in {"keep_grace", "uncertain_review", "low_confidence_review"} for row in rows):
        raise ValueError("Unknown routing value in validation predictions.")
    input_hashes = {"run_manifest": sha256(manifest_path), "policy": sha256(policy_path), "predictions": sha256(predictions_path)}
    output = args.output_dir.resolve()
    report_path = output / "validation_cascade_report.json"
    if output.exists():
        if not args.resume or not report_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose a new directory or use --resume.")
        old = json.loads(report_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes:
            raise ValueError("Resume refused: Step 09 inputs changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old.get("rows")}, indent=2))
        return 0
    y = [int(row["target"]) for row in rows]
    grace = [int(row["grace_prediction"]) for row in rows]
    probability = np.asarray([float(row["reliability_probability"]) for row in rows])
    correct = np.asarray([int(row["grace_correct"]) for row in rows])
    report = {
        "artifact_version": "validation_cascade_report_v1",
        "input_sha256": input_hashes,
        "provenance_status": run_manifest.get("provenance_status"),
        "exploratory_only": bool(run_manifest.get("exploratory_only")),
        "test_used": False,
        "rows": len(rows),
        "policy": {key: policy.get(key) for key in ("policy_version", "selected_model", "tau_keep", "tau_review", "direct_flip")},
        "reliability_brier": float(np.mean((probability - correct) ** 2)),
        "grace_metrics": classification(y, grace),
        "routes": {route: route_report(rows, route) for route in ("keep_grace", "uncertain_review", "low_confidence_review")},
        "interpretation": "No verifier is implemented; review routes are unresolved and final labels remain GRACE labels.",
    }
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(report_path, report)
    print(json.dumps({"resumed": False, "output_dir": str(output), "rows": len(rows), "routes": report["routes"], "test_used": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
