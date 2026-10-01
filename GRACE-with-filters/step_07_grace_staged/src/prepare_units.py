"""Stage 01: turn the complete immutable manifest into leakage-safe GRACE units."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--function-json", type=Path, required=True)
    parser.add_argument("--manifest-order", type=Path, required=True, help="Step 03 manifest_order.jsonl, defining BGE vector positions.")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    manifest = read_jsonl(options.manifest)
    functions = json.loads(options.function_json.read_text(encoding="utf-8"))
    vector_index = {row["record_id"]: index for index, row in enumerate(read_jsonl(options.manifest_order))}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in manifest:
        grouped[row["code_hash"]].append(row)
    units = []
    for code_hash, rows in grouped.items():
        split = rows[0]["split"]; target = int(rows[0]["target"])
        if any(row["split"] != split or int(row["target"]) != target for row in rows):
            raise ValueError(f"Conflicting split/target inside code hash {code_hash}")
        representative = min(rows, key=lambda row: row["record_id"])
        original_index = int(representative["original_index"])
        units.append({"execution_unit_id": f"grace:{code_hash}", "code_hash": code_hash, "record_id": representative["record_id"], "member_record_ids": sorted(row["record_id"] for row in rows), "original_index": original_index, "vector_index": vector_index[representative["record_id"]], "split": split, "target": target, "code": str(functions[original_index]["func"])})
    train = sorted((row for row in units if row["split"] == "train"), key=lambda row: row["code_hash"])
    y = np.asarray([row["target"] for row in train]); groups = np.asarray([row["code_hash"] for row in train]); folds = np.empty(len(train), dtype=np.int8)
    for fold_id, (_, held_out) in enumerate(StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42).split(np.zeros(len(train)), y, groups)):
        folds[held_out] = fold_id
    fold_by_hash = {row["code_hash"]: int(fold) for row, fold in zip(train, folds)}
    for row in units:
        if row["split"] == "train":
            row["oof_fold"] = fold_by_hash[row["code_hash"]]
            row["retrieval_pool_rule"] = "outer_train_excluding_oof_fold"
        else:
            row["oof_fold"] = None
            row["retrieval_pool_rule"] = "outer_train_all"
    write_jsonl(options.output, sorted(units, key=lambda row: (row["split"], row["code_hash"])))
    print(json.dumps({"raw_records": len(manifest), "unique_execution_units": len(units), "output": str(options.output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
