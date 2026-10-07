"""Step 14.11: evaluate the frozen external cascade exactly once."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import accuracy_score, average_precision_score, balanced_accuracy_score, f1_score, matthews_corrcoef, precision_score, recall_score, roc_auc_score


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--sealed-labels", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--report-filename", default="step_14_13_external_evaluation_report.json")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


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
    if not options.predictions.is_file() or not options.sealed_labels.is_file():
        raise FileNotFoundError("Predictions or sealed labels are missing.")
    output = options.output_dir.resolve()
    report_path = output / options.report_filename
    hashes = {"predictions": sha256(options.predictions), "sealed_labels": sha256(options.sealed_labels)}
    if output.exists():
        if not options.resume or not report_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(report_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != hashes:
            raise ValueError("Resume refused: inputs changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0
    predictions = read(options.predictions)
    labels = {row["record_id"]: int(row["target"]) for row in read(options.sealed_labels)}
    if len(labels) != len(predictions) or set(labels) != {row["record_id"] for row in predictions}:
        raise ValueError("Prediction and external test-label coverage must be one-to-one.")
    target = np.asarray([labels[row["record_id"]] for row in predictions], dtype=int)
    final = np.asarray([int(row["final_prediction"]) for row in predictions], dtype=int)
    p = np.asarray([float(row["p_vulnerable"]) for row in predictions], dtype=float)
    routes = {}
    for route in sorted({str(row["route"]) for row in predictions}):
        mask = np.asarray([row["route"] == route for row in predictions])
        routes[route] = {"count": int(mask.sum()), "target_vulnerable": int(target[mask].sum()), "metrics": metrics(target[mask], final[mask]) if len(set(target[mask])) == 2 else None}
    report = {"artifact_version": "step_14_13_external_cascade_evaluation_v1", "input_sha256": hashes, "rows": len(predictions), "test_used": True, "final_metrics": metrics(target, final), "prefilter_score_metrics": {"roc_auc": float(roc_auc_score(target, p)), "average_precision": float(average_precision_score(target, p))}, "routes": routes, "note": "Evaluation is performed once after all frozen artifacts are prepared."}
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(report_path, report)
    print(json.dumps({"resumed": False, "output_dir": str(output), **report}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
