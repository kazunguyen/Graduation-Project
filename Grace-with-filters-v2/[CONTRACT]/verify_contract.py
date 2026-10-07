"""Verify local dataset snapshots and the strict prompt parser contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import pyarrow.parquet as pq
import yaml


ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent.parent
STANDARD_CONTRACT = PROJECT_ROOT / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml"
MANIFEST = ROOT / "datasets" / "dataset_manifest.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    contract = yaml.safe_load(STANDARD_CONTRACT.read_text(encoding="utf-8"))
    assert contract["contract_version"] == "evaluation_contract_v2"
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    checked = 0
    for entry in manifest["files"]:
        path = ROOT / "datasets" / entry["path"]
        if not path.is_file():
            raise FileNotFoundError(path)
        if path.stat().st_size != entry["bytes"]:
            raise ValueError(f"size mismatch: {path}")
        if sha256(path) != entry["sha256"]:
            raise ValueError(f"sha256 mismatch: {path}")
        table = pq.read_table(path, columns=[entry["source_label_column"]])
        if table.num_rows != entry["rows"]:
            raise ValueError(f"row count mismatch: {path}")
        labels = [int(value) for value in table.column(0).to_pylist()]
        actual_counts = {"0": labels.count(0), "1": labels.count(1)}
        if actual_counts != entry["label_counts"]:
            raise ValueError(f"label count mismatch: {path}")
        checked += 1

    parser_path = ROOT / "parser" / "parse_prediction.py"
    sys.path.insert(0, str(parser_path.parent))
    from parse_prediction import parse_prediction  # noqa: PLC0415

    assert parse_prediction("1").prediction == 1
    assert parse_prediction("reasoning\n0").prediction == 0
    assert parse_prediction("Non-vulnerable").prediction is None
    assert parse_prediction("1\n0").prediction == 0
    assert parse_prediction("reasoning only").prediction is None
    print(f"OK: verified {checked} parquet snapshots and strict parser")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
