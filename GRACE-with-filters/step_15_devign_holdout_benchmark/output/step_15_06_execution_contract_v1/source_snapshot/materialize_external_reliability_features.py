"""Step 14.08: create label-free reliability features for routed Reveal code."""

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
    parser.add_argument("--units", type=Path, required=True)
    parser.add_argument("--retrieval", type=Path, required=True)
    parser.add_argument("--responses", type=Path, required=True, help="Canonical merged response JSONL")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--features-filename", default="step_14_10_reliability_features_sealed.jsonl")
    parser.add_argument("--manifest-filename", default="step_14_10_reliability_features_manifest.json")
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


def demo_features(row: dict[str, Any]) -> dict[str, float | int | None]:
    demos = row["demos"]
    scores = [float(item["score"]) for item in demos]
    vulnerable = [float(item["score"]) for item in demos if str(item["label"]).lower() == "vulnerable"]
    safe = [float(item["score"]) for item in demos if str(item["label"]).lower() != "vulnerable"]
    return {
        "retrieval_demo_count": len(demos),
        "retrieval_top1_score": scores[0] if scores else None,
        "retrieval_top2_score": scores[1] if len(scores) > 1 else None,
        "retrieval_top1_top2_margin": scores[0] - scores[1] if len(scores) > 1 else None,
        "retrieval_score_mean": sum(scores) / len(scores) if scores else None,
        "retrieval_vulnerable_score_sum": sum(vulnerable),
        "retrieval_nonvulnerable_score_sum": sum(safe),
        "retrieval_label_score_margin": sum(vulnerable) - sum(safe),
    }


def main() -> int:
    options = parse_args()
    files = (options.units, options.retrieval, options.responses)
    if any(not path.is_file() for path in files):
        raise FileNotFoundError("One or more reliability feature inputs are missing.")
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
    units = {row["execution_unit_id"]: row for row in read(options.units)}
    retrieval = {row["execution_unit_id"]: row for row in read(options.retrieval)}
    responses = {row["execution_unit_id"]: row for row in read(options.responses)}
    if set(units) != set(retrieval) or set(units) != set(responses):
        raise ValueError("Unit/retrieval/response coverage differs.")
    rows = []
    failures = []
    for unit_id, unit in sorted(units.items()):
        response = responses[unit_id]
        if response.get("status") != "ok" or response.get("prediction") not in (0, 1):
            failures.append(unit_id)
            continue
        rows.append({"record_id": unit["record_id"], "code_hash": unit["code_hash"], "execution_unit_id": unit_id, "split": "external_test", "grace_prediction": int(response["prediction"]), "llm_latency_ms": response.get("latency_ms"), **demo_features(retrieval[unit_id])})
    if failures:
        raise ValueError(f"LLM responses must be binary ok before reliability inference; examples: {failures[:5]}")
    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output / options.features_filename, rows)
    manifest = {"artifact_version": "step_14_10_external_reliability_features_v1", "input_sha256": hashes, "rows": len(rows), "features_filename": options.features_filename, "test_labels_used": False}
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
