"""Prepare a label-free Devign outer-test holdout for the Step 14 pipeline.

This step does not fit a model and does not expose test targets to any
inference artifact.  It reuses the already materialized, leakage-safe Devign
retrieval artifact and the validation-frozen prefilter policy, while creating a
separate set of versioned Step 15 inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=Path, required=True)
    parser.add_argument("--prefilter-predictions", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--retrieval", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def read(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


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


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def main() -> int:
    options = args()
    files = (options.units, options.prefilter_predictions, options.retrieval, options.policy)
    if any(not path.is_file() for path in files):
        raise FileNotFoundError("Devign units, prefilter predictions or retrieval artifact is missing.")
    output = options.output_dir.resolve()
    manifest_path = output / "step_15_00_holdout_manifest.json"
    hashes = {path.name: sha256(path) for path in files}
    if output.exists():
        if not options.resume or not manifest_path.is_file():
            raise FileExistsError(f"Output exists: {output}; use --resume or a new versioned directory.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != hashes:
            raise ValueError("Resume refused: input hashes changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0

    all_units = read(options.units)
    units = [row for row in all_units if row.get("split") == "test"]
    if not units:
        raise ValueError("No Devign split=test units found.")
    if len({row["record_id"] for row in units}) != len(units):
        raise ValueError("Devign test units contain duplicate record_id values.")
    unit_by_id = {row["execution_unit_id"]: row for row in units}
    records = {row["record_id"]: row for row in units}
    all_record_units = {row["record_id"]: row for row in all_units}
    policy = json.loads(options.policy.read_text(encoding="utf-8"))
    if policy.get("selected_on") != "validation_only":
        raise ValueError("Prefilter policy must be selected on validation only.")
    if policy.get("source_predictions_sha256") != sha256(options.prefilter_predictions):
        raise ValueError("Prefilter policy does not match the supplied frozen predictions.")
    tau = float(policy["tau_skip"])
    prefilter_all = {row["record_id"]: row for row in read(options.prefilter_predictions) if row.get("split") == "test"}
    if set(prefilter_all) != set(records):
        raise ValueError("Prefilter test predictions do not cover exactly the Devign test records.")
    retrieval_all = {row["execution_unit_id"]: row for row in read(options.retrieval)}
    if not set(unit_by_id).issubset(retrieval_all):
        raise ValueError("Retrieval artifact does not cover every Devign test unit.")

    prefilter = []
    inputs = []
    labels = []
    routed_units = []
    routed_retrieval = []
    for unit in units:
        record_id = unit["record_id"]
        prediction = prefilter_all[record_id]
        if prediction["code_hash"] != unit["code_hash"]:
            raise ValueError(f"Prefilter code_hash mismatch for {record_id}")
        inputs.append({"record_id": record_id, "code_hash": unit["code_hash"], "code": unit["code"], "split": "devign_holdout_test"})
        labels.append({"record_id": record_id, "code_hash": unit["code_hash"], "target": int(unit["target"]), "split": "devign_holdout_test"})
        p_vulnerable = float(prediction["p_vulnerable"])
        route_to_grace = p_vulnerable > tau
        prefilter.append({"record_id": record_id, "code_hash": unit["code_hash"], "split": "devign_holdout_test", "p_vulnerable": p_vulnerable, "route_to_grace": route_to_grace, "prefilter_tau_skip": tau})
        if route_to_grace:
            routed_units.append({"execution_unit_id": unit["execution_unit_id"], "record_id": record_id, "member_record_ids": [record_id], "code_hash": unit["code_hash"], "split": "devign_holdout_test", "oof_fold": None, "retrieval_pool_rule": "devign_outer_train_all", "code": unit["code"]})
            item = retrieval_all[unit["execution_unit_id"]]
            if len(item.get("demos", [])) != 4:
                raise ValueError(f"Expected four retrieval demos for {record_id}")
            for demo in item.get("demos", []):
                demo_unit = all_record_units.get(demo.get("record_id"))
                if demo_unit is None or demo_unit.get("split") != "train":
                    raise ValueError(f"Non-train demo in retrieval for {record_id}: {demo.get('record_id')}")
                if demo_unit.get("code_hash") == unit["code_hash"]:
                    raise ValueError(f"Self-demo in retrieval for {record_id}")
            routed_retrieval.append(item)

    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output / "step_15_00_devign_holdout_inputs.jsonl", inputs)
    labels_path = output / "step_15_00_devign_holdout_labels.sealed.jsonl"
    atomic_jsonl(labels_path, labels)
    atomic_jsonl(output / "step_15_02_prefilter_predictions.jsonl", prefilter)
    atomic_jsonl(output / "step_15_03_grace_units.jsonl", routed_units)
    atomic_jsonl(output / "step_15_04_retrieval_candidates.jsonl", routed_retrieval)
    manifest = {
        "artifact_version": "step_15_00_devign_holdout_preparation_v1",
        "input_sha256": hashes,
        "rows": len(inputs),
        "routed_to_grace": len(routed_units),
        "skipped_by_prefilter": len(inputs) - len(routed_units),
        "tau_skip": tau,
        "test_labels_written": False,
        "test_labels_embargoed": True,
        "labels_path": labels_path.name,
        "labels_sha256": sha256(labels_path),
    }
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
