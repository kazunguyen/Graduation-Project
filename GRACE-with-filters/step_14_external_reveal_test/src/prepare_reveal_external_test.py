"""Prepare a leakage-audited Reveal external-test set.

The processed Reveal file is treated as a source of code and labels only.  The
provided historical demonstrations/graphs are not copied into the inference
input; later stages must regenerate retrieval and GraphVerb artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reveal", type=Path, required=True)
    parser.add_argument("--devign-manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=0, help="Keep at most this many valid rows; 0 keeps all.")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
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


def normalizer():
    source = Path(__file__).resolve().parents[2] / "step_01_manifest" / "src" / "build_manifest.py"
    spec = importlib.util.spec_from_file_location("step01_build_manifest", source)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load normalizer from {source}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.stable_code_hash


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    options = args()
    if options.limit < 0:
        raise ValueError("--limit must be non-negative")
    for path in (options.reveal, options.devign_manifest):
        if not path.is_file():
            raise FileNotFoundError(path)
    output = options.output_dir.resolve()
    manifest_path = output / "step_14_00_external_test_manifest.json"
    if output.exists():
        if not options.resume or not manifest_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0

    stable_hash = normalizer()
    reveal = json.loads(options.reveal.read_text(encoding="utf-8"))
    if not isinstance(reveal, list):
        raise ValueError("Reveal input must be a JSON list.")
    required = {"func", "target"}
    if any(required - set(row) for row in reveal):
        raise ValueError("Reveal rows must contain func and target.")
    devign_hashes = {
        row["code_hash"]
        for row in read_jsonl(options.devign_manifest)
        if row.get("code_hash")
    }
    groups: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for index, row in enumerate(reveal):
        if int(row["target"]) not in (0, 1) or not str(row["func"]).strip():
            raise ValueError(f"Invalid Reveal row at index {index}")
        code_hash, _ = stable_hash(str(row["func"]))
        groups[code_hash].append((index, row))

    conflicting_hashes = {
        code_hash
        for code_hash, members in groups.items()
        if len({int(row["target"]) for _, row in members}) > 1
    }
    overlap_hashes = set(groups) & devign_hashes
    selected: list[tuple[int, str, dict[str, Any]]] = []
    excluded_conflict = 0
    excluded_overlap = 0
    for code_hash, members in sorted(groups.items(), key=lambda item: min(index for index, _ in item[1])):
        if code_hash in conflicting_hashes:
            excluded_conflict += len(members)
            continue
        if code_hash in overlap_hashes:
            excluded_overlap += len(members)
            continue
        index, row = members[0]
        selected.append((index, code_hash, row))
    selected.sort(key=lambda item: item[0])
    if options.limit:
        selected = selected[: options.limit]
    if not selected:
        raise ValueError("No valid external-test rows remain after audits.")

    inputs: list[dict[str, Any]] = []
    labels: list[dict[str, Any]] = []
    for position, (original_index, code_hash, row) in enumerate(selected):
        record_id = f"reveal_external:{position:05d}"
        inputs.append({"record_id": record_id, "original_index": original_index, "code_hash": code_hash, "split": "external_test", "code": str(row["func"])})
        labels.append({"record_id": record_id, "code_hash": code_hash, "target": int(row["target"]), "split": "external_test"})

    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output / "step_14_00_external_test_inputs.jsonl", inputs)
    atomic_jsonl(output / "step_14_00_external_test_labels.sealed.jsonl", labels)
    report = {
        "artifact_version": "reveal_external_test_v1",
        "source_sha256": file_sha256(options.reveal),
        "devign_manifest_sha256": file_sha256(options.devign_manifest),
        "source_dataset": "Reveal_v2_processed",
        "rows": len(inputs),
        "label_counts": {"0": sum(row["target"] == 0 for row in labels), "1": sum(row["target"] == 1 for row in labels)},
        "excluded_conflicting_duplicate_rows": excluded_conflict,
        "excluded_devign_overlap_rows": excluded_overlap,
        "conflicting_hash_groups": len(conflicting_hashes),
        "overlap_hash_groups": len(overlap_hashes),
        "historical_demonstrations_copied": False,
        "historical_graphs_copied": False,
        "labels_in_inference_input": False,
        "test_used_for_fit_or_threshold": False,
    }
    atomic_json(manifest_path, report)
    print(json.dumps({"resumed": False, "output_dir": str(output), **report}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
