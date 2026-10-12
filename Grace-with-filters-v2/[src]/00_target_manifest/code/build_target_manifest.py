"""Separate evaluation labels from public targets before retrieval begins."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import contract_provenance, load_targets, write_json, write_jsonl  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=("devign", "reveal", "bigvul"), required=True)
    parser.add_argument("--split", choices=("train", "validation", "test"), required=True)
    parser.add_argument("--max-targets", type=int, default=None)
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    args = parser.parse_args()
    targets = load_targets(args.dataset, args.split, args.max_targets, include_sealed_label=True)
    public = [{key: value for key, value in row.items() if key != "sealed_label"} for row in targets]
    labels = [{"record_id": row["record_id"], "sealed_label": row["sealed_label"], "dataset": row["dataset"], "split": row["split"]} for row in targets]
    write_jsonl(args.output_dir / "targets.jsonl", public)
    write_jsonl(args.output_dir / "sealed_labels.jsonl", labels)
    write_json(args.output_dir / "target_manifest.json", {
        "dataset": args.dataset, "split": args.split, "targets": len(public),
        "public_targets_path": str(args.output_dir / "targets.jsonl"), "sealed_labels_path": str(args.output_dir / "sealed_labels.jsonl"),
        "contract_provenance": contract_provenance(),
    })


if __name__ == "__main__":
    main()
