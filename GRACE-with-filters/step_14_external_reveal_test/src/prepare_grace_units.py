"""Step 14.03: create GRACE work units only for pre-filter routed records."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-inputs", type=Path, required=True)
    parser.add_argument("--prefilter-predictions", type=Path, required=True)
    parser.add_argument("--vector-index", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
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


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def main() -> int:
    options = parse_args()
    files = (options.external_inputs, options.prefilter_predictions, options.vector_index)
    if any(not path.is_file() for path in files):
        raise FileNotFoundError("External inputs, prefilter predictions or vector index are missing.")
    output = options.output_dir.resolve()
    manifest_path = output / "step_14_03_grace_units_manifest.json"
    hashes = {path.name: sha256(path) for path in files}
    if output.exists():
        if not options.resume or not manifest_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != hashes:
            raise ValueError("Resume refused: inputs changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0
    inputs = {row["record_id"]: row for row in read(options.external_inputs)}
    predictions = {row["record_id"]: row for row in read(options.prefilter_predictions)}
    vectors = {row["record_id"]: row for row in read(options.vector_index)}
    if set(inputs) != set(predictions) or set(inputs) != set(vectors):
        raise ValueError("Input, prefilter and vector-index record coverage differs.")
    units = []
    for record_id in sorted(inputs):
        prediction = predictions[record_id]
        if not prediction.get("route_to_grace"):
            continue
        row, index = inputs[record_id], vectors[record_id]
        if row["code_hash"] != index["code_hash"]:
            raise ValueError(f"code_hash mismatch for {record_id}")
        units.append({"execution_unit_id": f"reveal-grace:{row['code_hash']}", "record_id": record_id, "member_record_ids": [record_id], "code_hash": row["code_hash"], "split": "external_test", "oof_fold": None, "retrieval_pool_rule": "devign_outer_train_all", "vector_index": int(index["combined_vector_index"]), "code": row["code"]})
    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output / "step_14_03_grace_units.jsonl", units)
    manifest = {"artifact_version": "step_14_03_grace_units_v1", "input_sha256": hashes, "rows": len(units), "prefilter_skipped": len(inputs) - len(units), "test_labels_used": False}
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
