"""Step 14.10: merge pre-filter skips and reliability-adjusted GRACE labels."""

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
    parser.add_argument("--reliability-predictions", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--predictions-filename", default="step_14_12_cascade_predictions.jsonl")
    parser.add_argument("--manifest-filename", default="step_14_12_cascade_manifest.json")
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
    files = (options.external_inputs, options.prefilter_predictions, options.reliability_predictions)
    if any(not path.is_file() for path in files):
        raise FileNotFoundError("One or more cascade merge inputs are missing.")
    output = options.output_dir.resolve()
    manifest_path = output / options.manifest_filename
    hashes = {path.name: sha256(path) for path in files}
    if output.exists():
        if not options.resume or not manifest_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != hashes:
            raise ValueError("Resume refused: inputs changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0
    inputs = read(options.external_inputs)
    prefilter = {row["record_id"]: row for row in read(options.prefilter_predictions)}
    reliability = {row["record_id"]: row for row in read(options.reliability_predictions)}
    if {row["record_id"] for row in inputs} != set(prefilter):
        raise ValueError("Prefilter predictions must cover every external input.")
    result = []
    for row in inputs:
        record_id = row["record_id"]
        first = prefilter[record_id]
        if not first["route_to_grace"]:
            result.append({"record_id": record_id, "code_hash": row["code_hash"], "final_prediction": 0, "route": "prefilter_skip_as_non_vulnerable", "p_vulnerable": first["p_vulnerable"], "grace_prediction": None, "reliability_probability": None, "direct_flip_applied": False})
            continue
        second = reliability.get(record_id)
        if second is None:
            raise ValueError(f"Missing GRACE/reliability prediction for routed record {record_id}")
        result.append({"record_id": record_id, "code_hash": row["code_hash"], "final_prediction": int(second["final_prediction"]), "route": "grace_direct_flip" if second.get("direct_flip_applied") else "grace_keep", "p_vulnerable": first["p_vulnerable"], "grace_prediction": int(second["grace_prediction"]), "reliability_probability": float(second["reliability_probability"]), "direct_flip_applied": bool(second["direct_flip_applied"])})
    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output / options.predictions_filename, result)
    routes = {name: sum(row["route"] == name for row in result) for name in ("prefilter_skip_as_non_vulnerable", "grace_keep", "grace_direct_flip")}
    manifest = {"artifact_version": "step_14_12_external_cascade_v1", "input_sha256": hashes, "rows": len(result), "predictions_filename": options.predictions_filename, "routes": routes, "test_labels_used": False}
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
