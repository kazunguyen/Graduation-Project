"""Evaluate a deterministic retrieval-consensus verifier on validation only.

This is a no-API verifier baseline for the uncertain/low-confidence routes.
It uses signed retrieval-score evidence, not demo-label counts/ratios, and leaves high-confidence GRACE
predictions unchanged.  It must beat or match GRACE on validation before any
LLM-based verifier is considered.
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


REVIEW_ROUTES = {"uncertain_review", "low_confidence_review"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table-dir", type=Path, required=True)
    parser.add_argument("--step10-report", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True, help="Step 09 validation_predictions.jsonl used by Step 10.")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--margin-threshold", type=float, default=0.0, help="Signed vulnerable-minus-nonvulnerable retrieval score margin.")
    parser.add_argument("--allow-exploratory", action="store_true")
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
        for number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{number}") from exc
    return rows


def metrics(target: list[int], prediction: list[int]) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(target, prediction)),
        "precision": float(precision_score(target, prediction, zero_division=0)),
        "recall": float(recall_score(target, prediction, zero_division=0)),
        "f1": float(f1_score(target, prediction, zero_division=0)),
        "mcc": float(matthews_corrcoef(target, prediction)),
    }


def main() -> int:
    args = parse_args()
    if args.margin_threshold < 0:
        raise ValueError("margin-threshold must be non-negative.")
    table = args.table_dir.resolve()
    validation_path = table / "outer_validation.jsonl"
    manifest_path = table / "artifact_manifest.json"
    step10 = args.step10_report.resolve()
    if not validation_path.is_file() or not manifest_path.is_file() or not step10.is_file():
        raise FileNotFoundError("Missing reliability table or Step 10 report.")
    step10_report = json.loads(step10.read_text(encoding="utf-8"))
    if step10_report.get("test_used"):
        raise ValueError("Refusing a Step 10 report that used test data.")
    table_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    posthoc = bool(table_manifest.get("posthoc_attested")) and not bool(table_manifest.get("provenance_verified"))
    if (table_manifest.get("exploratory_only") or posthoc) and not args.allow_exploratory:
        raise ValueError("Inputs are exploratory/post-hoc; pass --allow-exploratory explicitly.")
    prediction_path = args.predictions.resolve()
    if not prediction_path.is_file():
        raise FileNotFoundError(f"Missing predictions file: {prediction_path}")
    predictions = {row["record_id"]: row for row in load_jsonl(prediction_path)}
    validation = load_jsonl(validation_path)
    if len(predictions) != len(validation):
        raise ValueError("Step 09 predictions and validation table have different row counts.")
    input_hashes = {"table_manifest": sha256(manifest_path), "validation": sha256(validation_path), "step10_report": sha256(step10), "predictions": sha256(prediction_path)}
    options = {"margin_threshold": args.margin_threshold}
    output = args.output_dir.resolve()
    report_path = output / "verifier_validation_report.json"
    if output.exists():
        if not args.resume or not report_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose a new directory or use --resume.")
        old = json.loads(report_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes or old.get("options") != options:
            raise ValueError("Resume refused: inputs or verifier options changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old.get("rows")}, indent=2))
        return 0
    joined = []
    for row in validation:
        prediction = predictions.get(row["record_id"])
        if prediction is None:
            raise ValueError(f"Missing Step 09 prediction for {row['record_id']}")
        route = prediction["route"]
        grace = int(row["grace_prediction"])
        margin = row.get("retrieval_label_score_margin")
        verifier_label = grace
        reason = "not_review_route"
        if route in REVIEW_ROUTES and margin is not None:
            margin = float(margin)
            if margin > args.margin_threshold:
                verifier_label, reason = 1, "retrieval_score_margin_vulnerable"
            elif margin < -args.margin_threshold:
                verifier_label, reason = 0, "retrieval_score_margin_safe"
            else:
                reason = "retrieval_score_margin_ambiguous_keep_grace"
        joined.append({"record_id": row["record_id"], "code_hash": row["code_hash"], "target": int(row["target"]), "grace_prediction": grace, "reliability_probability": prediction["reliability_probability"], "route": route, "retrieval_label_score_margin": margin, "verified_prediction": verifier_label, "reason_code": reason, "verifier_version": "retrieval_score_margin_v1"})
    target = [row["target"] for row in joined]
    grace = [row["grace_prediction"] for row in joined]
    verified = [row["verified_prediction"] for row in joined]
    changed = [row for row in joined if row["verified_prediction"] != row["grace_prediction"]]
    report = {
        "artifact_version": "verifier_validation_report_v1",
        "input_sha256": input_hashes,
        "options": options,
        "verifier_version": "retrieval_score_margin_v1",
        "provenance_status": "posthoc_attested" if posthoc else "verified",
        "exploratory_only": bool(table_manifest.get("exploratory_only")) or posthoc,
        "test_used": False,
        "rows": len(joined),
        "changed_predictions": len(changed),
        "grace_metrics": metrics(target, grace),
        "verified_metrics": metrics(target, verified),
        "improvement": {"accuracy": float(accuracy_score(target, verified) - accuracy_score(target, grace)), "f1": float(f1_score(target, verified, zero_division=0) - f1_score(target, grace, zero_division=0)), "mcc": float(matthews_corrcoef(target, verified) - matthews_corrcoef(target, grace))},
        "reason_counts": {reason: sum(row["reason_code"] == reason for row in joined) for reason in sorted({row["reason_code"] for row in joined})},
        "interpretation": "This is a fixed no-API baseline. Do not deploy it unless validation improvement is positive and the rule is frozen independently of test.",
    }
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(report_path, report)
    print(json.dumps({"resumed": False, "output_dir": str(output), "rows": len(joined), "changed_predictions": len(changed), "grace_metrics": report["grace_metrics"], "verified_metrics": report["verified_metrics"], "improvement": report["improvement"], "test_used": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
