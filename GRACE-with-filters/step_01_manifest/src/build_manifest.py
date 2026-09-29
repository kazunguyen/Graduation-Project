"""Build a leakage-resistant Devign manifest with an approximate 8:1:1 split.

The split is deterministic for a fixed input file, normalizer version, seed, and
fold selectors. It is intentionally independent from historical V1/V2 test splits.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import sklearn
from sklearn.model_selection import StratifiedGroupKFold


NORMALIZER_VERSION = "c_cpp_comment_preserving_v1"
DEFAULT_SEED = 42
OUTER_FOLDS = 10
INNER_FOLDS = 9


def normalize_code(code: str) -> str:
    """Remove comments without corrupting quoted strings, then collapse whitespace."""
    out: list[str] = []
    index = 0
    state = "normal"

    while index < len(code):
        char = code[index]
        next_char = code[index + 1] if index + 1 < len(code) else ""

        if state == "normal":
            if char == "/" and next_char == "/":
                state = "line_comment"
                index += 2
                continue
            if char == "/" and next_char == "*":
                state = "block_comment"
                index += 2
                continue
            out.append(char)
            if char == '"':
                state = "string"
            elif char == "'":
                state = "character"
        elif state == "line_comment":
            if char in "\r\n":
                out.append(" ")
                state = "normal"
        elif state == "block_comment":
            if char == "*" and next_char == "/":
                out.append(" ")
                index += 1
                state = "normal"
        elif state in {"string", "character"}:
            out.append(char)
            if char == "\\" and index + 1 < len(code):
                index += 1
                out.append(code[index])
            elif (state == "string" and char == '"') or (
                state == "character" and char == "'"
            ):
                state = "normal"
        index += 1

    return re.sub(r"\s+", " ", "".join(out)).strip()


def stable_code_hash(code: str) -> tuple[str, int]:
    normalized = normalize_code(code)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return digest, len(normalized)


def atomic_write_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temporary, path)


def parse_args() -> argparse.Namespace:
    step_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=step_root / "input" / "devign" / "function.json",
    )
    parser.add_argument("--output-dir", type=Path, default=step_root / "output")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--test-fold", type=int, default=0)
    parser.add_argument("--validation-fold", type=int, default=0)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def validate_records(records: list[dict[str, Any]]) -> None:
    required = {"project", "commit_id", "target", "func"}
    if not records:
        raise ValueError("Input dataset is empty.")
    for index, record in enumerate(records):
        missing = required.difference(record)
        if missing:
            raise ValueError(f"Record {index} is missing fields: {sorted(missing)}")
        if record["target"] not in (0, 1):
            raise ValueError(f"Record {index} has non-binary target: {record['target']!r}")
        if not isinstance(record["func"], str) or not record["func"].strip():
            raise ValueError(f"Record {index} has an empty function body.")


def split_indices(
    labels: list[int], groups: list[str], seed: int, test_fold: int, validation_fold: int
) -> tuple[set[int], set[int], set[int]]:
    if not 0 <= test_fold < OUTER_FOLDS:
        raise ValueError(f"test-fold must be in [0, {OUTER_FOLDS - 1}].")
    if not 0 <= validation_fold < INNER_FOLDS:
        raise ValueError(f"validation-fold must be in [0, {INNER_FOLDS - 1}].")

    row_indices = np.arange(len(labels))
    y = np.asarray(labels)
    group_array = np.asarray(groups)
    outer = StratifiedGroupKFold(n_splits=OUTER_FOLDS, shuffle=True, random_state=seed)
    outer_splits = list(outer.split(row_indices, y, group_array))
    outer_train, outer_test = outer_splits[test_fold]

    inner = StratifiedGroupKFold(n_splits=INNER_FOLDS, shuffle=True, random_state=seed)
    inner_splits = list(
        inner.split(
            row_indices[outer_train],
            y[outer_train],
            group_array[outer_train],
        )
    )
    inner_train_relative, inner_validation_relative = inner_splits[validation_fold]
    train_indices = set(outer_train[inner_train_relative].tolist())
    validation_indices = set(outer_train[inner_validation_relative].tolist())
    test_indices = set(outer_test.tolist())

    if train_indices & validation_indices or train_indices & test_indices or validation_indices & test_indices:
        raise AssertionError("Split index sets overlap.")
    return train_indices, validation_indices, test_indices


def main() -> int:
    args = parse_args()
    input_path = args.input.resolve()
    output_dir = args.output_dir.resolve()
    expected_outputs = [
        output_dir / "manifest.jsonl",
        output_dir / "fold_assignments.csv",
        output_dir / "split_summary.json",
        output_dir / "conflicting_label_groups.jsonl",
        output_dir / "normalization_spec.json",
    ]
    if any(path.exists() for path in expected_outputs) and not args.overwrite:
        raise FileExistsError("Output already exists. Re-run with --overwrite to replace Step 01 outputs.")
    if not input_path.is_file():
        raise FileNotFoundError(f"Input dataset not found: {input_path}")

    records = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("Input JSON must be a list of records.")
    validate_records(records)

    hashed_records: list[dict[str, Any]] = []
    groups: dict[str, list[int]] = defaultdict(list)
    for original_index, record in enumerate(records):
        code_hash, normalized_length = stable_code_hash(record["func"])
        hashed_records.append(
            {
                "record_id": f"devign:{original_index}",
                "original_index": original_index,
                "project": record["project"],
                "commit_id": record["commit_id"],
                "target": int(record["target"]),
                "code_hash": code_hash,
                "normalized_code_length": normalized_length,
            }
        )
        groups[code_hash].append(original_index)

    conflicting_groups: list[dict[str, Any]] = []
    usable_indices: list[int] = []
    for code_hash, member_indices in groups.items():
        labels = sorted({hashed_records[index]["target"] for index in member_indices})
        if len(labels) != 1:
            conflicting_groups.append(
                {
                    "code_hash": code_hash,
                    "group_size": len(member_indices),
                    "labels": labels,
                    "record_ids": [hashed_records[index]["record_id"] for index in member_indices],
                }
            )
        else:
            usable_indices.extend(member_indices)

    usable_indices.sort()
    labels = [hashed_records[index]["target"] for index in usable_indices]
    group_ids = [hashed_records[index]["code_hash"] for index in usable_indices]
    train_rows, validation_rows, test_rows = split_indices(
        labels, group_ids, args.seed, args.test_fold, args.validation_fold
    )
    split_for_usable_row = {
        **{row: "train" for row in train_rows},
        **{row: "validation" for row in validation_rows},
        **{row: "test" for row in test_rows},
    }

    manifest: list[dict[str, Any]] = []
    group_splits: dict[str, str] = {}
    for usable_row, original_index in enumerate(usable_indices):
        row = dict(hashed_records[original_index])
        row["split"] = split_for_usable_row[usable_row]
        code_hash = row["code_hash"]
        previous_split = group_splits.setdefault(code_hash, row["split"])
        if previous_split != row["split"]:
            raise AssertionError(f"Leakage: group {code_hash} crosses splits.")
        manifest.append(row)

    group_rows = []
    for code_hash, member_indices in sorted(groups.items()):
        if code_hash not in group_splits:
            continue
        group_rows.append(
            {
                "code_hash": code_hash,
                "split": group_splits[code_hash],
                "target": hashed_records[member_indices[0]]["target"],
                "group_size": len(member_indices),
                "record_ids": "|".join(hashed_records[index]["record_id"] for index in member_indices),
            }
        )

    summary: dict[str, Any] = {
        "dataset": "devign",
        "input": str(input_path),
        "input_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
        "input_records": len(records),
        "unique_code_groups": len(groups),
        "conflicting_label_groups": len(conflicting_groups),
        "excluded_conflicting_records": sum(group["group_size"] for group in conflicting_groups),
        "seed": args.seed,
        "outer_folds": OUTER_FOLDS,
        "inner_folds": INNER_FOLDS,
        "test_fold": args.test_fold,
        "validation_fold": args.validation_fold,
        "splits": {},
    }
    for split_name in ("train", "validation", "test"):
        rows = [row for row in manifest if row["split"] == split_name]
        summary["splits"][split_name] = {
            "records": len(rows),
            "groups": len({row["code_hash"] for row in rows}),
            "label_0": sum(row["target"] == 0 for row in rows),
            "label_1": sum(row["target"] == 1 for row in rows),
            "record_ratio": round(len(rows) / len(manifest), 8),
        }

    output_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(output_dir / "manifest.jsonl", manifest)
    write_jsonl(output_dir / "conflicting_label_groups.jsonl", conflicting_groups)
    with (output_dir / "fold_assignments.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["code_hash", "split", "target", "group_size", "record_ids"])
        writer.writeheader()
        writer.writerows(group_rows)
    atomic_write_text(output_dir / "split_summary.json", json.dumps(summary, indent=2, sort_keys=True) + "\n")
    normalization_spec = {
        "normalizer_version": NORMALIZER_VERSION,
        "hash": "sha256(normalized UTF-8 code)",
        "normalization": "remove line/block comments outside literals; collapse all whitespace",
        "splitter": "StratifiedGroupKFold outer=10, inner=9",
        "scikit_learn_version": sklearn.__version__,
    }
    atomic_write_text(
        output_dir / "normalization_spec.json",
        json.dumps(normalization_spec, indent=2, sort_keys=True) + "\n",
    )

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Step 01 failed: {error}", file=sys.stderr)
        raise
