"""Evaluate frozen direct-flip test predictions against test labels once."""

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
    parser.add_argument("--predictions", type=Path, required=True, help="Output test_final_predictions.jsonl")
    parser.add_argument("--units", type=Path, required=True, help="Stage 07 units.jsonl, used only here for test labels")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{number}") from exc
    return rows


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def metrics(target: np.ndarray, prediction: np.ndarray) -> dict[str, float]:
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
    if not options.predictions.is_file() or not options.units.is_file():
        raise FileNotFoundError("Predictions or units file is missing.")
    predictions = read_jsonl(options.predictions)
    units = read_jsonl(options.units)
    if not predictions:
        raise ValueError("Predictions are empty.")
    labels = {
        row["record_id"]: int(row["target"])
        for row in units
        if row.get("split") == "test" and "record_id" in row and "target" in row
    }
    if len(labels) != sum(1 for row in units if row.get("split") == "test"):
        raise ValueError("Test units must have unique record_id and target fields.")
    if any(row.get("record_id") not in labels for row in predictions):
        raise ValueError("Some prediction record_ids are missing test labels.")
    if len(predictions) != len(labels) or len({row["record_id"] for row in predictions}) != len(predictions):
        raise ValueError("Prediction/test-label coverage is not one-to-one.")

    input_hashes = {"predictions": sha256(options.predictions), "units": sha256(options.units)}
    output = options.output_dir.resolve()
    report_path = output / "test_evaluation_report.json"
    if output.exists():
        if not options.resume or not report_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(report_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes:
            raise ValueError("Resume refused: input hashes changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0

    target = np.asarray([labels[row["record_id"]] for row in predictions], dtype=int)
    grace = np.asarray([int(row["grace_prediction"]) for row in predictions], dtype=int)
    final = np.asarray([int(row["final_prediction"]) for row in predictions], dtype=int)
    report = {
        "artifact_version": "direct_flip_test_evaluation_v1",
        "input_sha256": input_hashes,
        "rows": len(predictions),
        "test_used": True,
        "grace_metrics": metrics(target, grace),
        "final_metrics": metrics(target, final),
        "flipped_count": int(np.sum(final != grace)),
        "flip_rate": float(np.mean(final != grace)),
    }
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(report_path, report)
    print(json.dumps({"resumed": False, "output_dir": str(output), **report}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
