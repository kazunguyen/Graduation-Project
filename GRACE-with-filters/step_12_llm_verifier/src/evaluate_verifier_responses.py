"""Evaluate completed LLM verifier responses on validation only."""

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
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--responses", type=Path, required=True, help="Response JSONL or directory of response JSONL files.")
    parser.add_argument("--validation", type=Path, required=True, help="Step 08 outer_validation.jsonl")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--allow-exploratory", action="store_true")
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


def response_rows(path: Path) -> list[dict[str, Any]]:
    files = [path] if path.is_file() else sorted(path.glob("*.jsonl"))
    return [row for file in files for row in read_jsonl(file)]


def metrics(target: list[int], prediction: list[int]) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(target, prediction)),
        "precision": float(precision_score(target, prediction, zero_division=0)),
        "recall": float(recall_score(target, prediction, zero_division=0)),
        "f1": float(f1_score(target, prediction, zero_division=0)),
        "mcc": float(matthews_corrcoef(target, prediction)),
    }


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


def main() -> int:
    options = parse_args()
    if not options.requests.is_file() or not options.validation.is_file():
        raise FileNotFoundError("Requests and validation files must exist.")
    requests = read_jsonl(options.requests)
    validation = {row["record_id"]: row for row in read_jsonl(options.validation)}
    if not requests:
        raise ValueError("No verifier requests found.")
    responses = {row["request_id"]: row for row in response_rows(options.responses)}
    missing = [row["request_id"] for row in requests if row["request_id"] not in responses]
    invalid = [row["request_id"] for row in requests if row["request_id"] in responses and (responses[row["request_id"]].get("status") != "ok" or responses[row["request_id"]].get("prediction") not in (0, 1))]
    if missing or invalid:
        raise ValueError(f"Verifier responses incomplete: missing={len(missing)}, invalid={len(invalid)}. Resume the LLM runner first.")
    output = options.output_dir.resolve()
    report_path = output / "verifier_report.json"
    input_hashes = {"requests": sha256(options.requests), "validation": sha256(options.validation)}
    if options.responses.is_file():
        input_hashes["responses"] = sha256(options.responses)
    if output.exists():
        if not options.resume or not report_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another path or use --resume.")
        old = json.loads(report_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes:
            raise ValueError("Resume refused: verifier inputs changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old.get("rows")}, indent=2))
        return 0
    joined = []
    for request in requests:
        target_row = validation.get(request["record_id"])
        if target_row is None:
            raise ValueError(f"Missing validation target for {request['record_id']}")
        response = responses[request["request_id"]]
        joined.append({"record_id": request["record_id"], "code_hash": request["code_hash"], "route": request["route"], "target": int(target_row["target"]), "grace_prediction": int(request["grace_prediction"]), "verifier_prediction": int(response["prediction"]), "verifier_status": response["status"], "verifier_version": request["verifier_version"], "response_sha256": response.get("response_sha256")})
    target = [row["target"] for row in joined]
    grace = [row["grace_prediction"] for row in joined]
    verified = [row["verifier_prediction"] for row in joined]
    report = {"artifact_version": "llm_verifier_validation_report_v1", "input_sha256": input_hashes, "rows": len(joined), "test_used": False, "grace_metrics": metrics(target, grace), "verifier_metrics": metrics(target, verified), "changed_predictions": sum(a != b for a, b in zip(grace, verified)), "provenance_status": "validation_only", "interpretation": "Validation-only verifier result; freeze policy and provenance before any test run."}
    output.mkdir(parents=True, exist_ok=False)
    atomic_json(report_path, report)
    atomic_jsonl(output / "verifier_predictions.jsonl", joined)
    print(json.dumps({"resumed": False, "output_dir": str(output), "rows": len(joined), "changed_predictions": report["changed_predictions"], "grace_metrics": report["grace_metrics"], "verifier_metrics": report["verifier_metrics"], "test_used": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
