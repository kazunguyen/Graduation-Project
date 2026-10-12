"""Freeze the comparable V1/V2 target cohorts before any LLM inference."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import contract_provenance, read_jsonl, sha256_file, write_json  # noqa: E402


def public_targets(path: Path, dataset: str) -> list[dict]:
    rows = list(read_jsonl(path))
    if not rows:
        raise ValueError(f"No targets in {path}")
    ids: set[str] = set()
    for row in rows:
        if row.get("dataset") != dataset or row.get("split") not in {"validation", "test"}:
            raise ValueError(f"Unexpected dataset/split in {path}: {row.get('record_id')}")
        if "label" in row or "sealed_label" in row:
            raise ValueError(f"Target manifest must be public and label-free: {path}")
        if not row.get("record_id") or row["record_id"] in ids:
            raise ValueError(f"Missing or duplicate record_id in {path}")
        ids.add(row["record_id"])
    return rows


def run_card(dataset: str, version: str, path: Path, count: int, protocol_split: str) -> dict:
    # V1 is intentionally a named baseline slot. Its exact legacy/reimplementation
    # mapping must be recorded before it is run; V2 is the patch-causal Delta-GRACE slot.
    return {
        "run_id": f"{dataset}_{protocol_split}_{version}",
        "dataset": dataset,
        "split": protocol_split,
        "version": version,
        "target_manifest": str(path),
        "target_manifest_sha256": sha256_file(path),
        "target_count": count,
        "status": "planned",
        "required_artifacts": ["rendered_prompts.jsonl", "raw_responses.jsonl", "predictions.jsonl", "metrics.json"],
        "method": (
            "V1 baseline slot: write the exact GRACE implementation/prompt/retrieval mapping before execution."
            if version == "v1" else
            "V2 Delta-GRACE: label-free patch-causal retrieval with admissible Joern patch evidence."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--devign-targets", type=Path, required=True)
    parser.add_argument("--reveal-targets", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    args = parser.parse_args()
    devign, reveal = public_targets(args.devign_targets, "devign"), public_targets(args.reveal_targets, "reveal")
    splits = {row["split"] for row in devign} | {row["split"] for row in reveal}
    if len(splits) != 1:
        raise ValueError("Devign and ReVeal must use the same protocol split in one registry")
    split = splits.pop()
    write_json(args.output_dir / "experiment_registry.json", {
        "purpose": "Freeze V1/V2 × Devign/ReVeal cohorts before inference; compare only same-ID predictions within a dataset.",
        "protocol_split": split,
        "runs": [
            run_card("devign", "v1", args.devign_targets, len(devign), split),
            run_card("devign", "v2", args.devign_targets, len(devign), split),
            run_card("reveal", "v1", args.reveal_targets, len(reveal), split),
            run_card("reveal", "v2", args.reveal_targets, len(reveal), split),
        ],
        "comparison_rules": [
            "Never pool Devign and ReVeal metrics.",
            "Within a dataset, V1 and V2 must have identical target IDs, backbone, sampling, parser and evaluator.",
            "Target labels stay sealed until evaluation; this registry reads only public target manifests.",
        ],
        "contract_provenance": contract_provenance(),
    })


if __name__ == "__main__":
    main()
