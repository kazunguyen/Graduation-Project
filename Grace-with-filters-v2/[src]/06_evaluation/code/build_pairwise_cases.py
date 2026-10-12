"""Create a held-out before/after causal-orientation control from Big-Vul."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import dataset_parquet, parquet_rows, sha256_text, stable_id, write_json, write_jsonl  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("validation", "test"), default="validation")
    parser.add_argument("--output", type=Path, default=HERE.parents[1] / "output" / "pairwise_cases.jsonl")
    parser.add_argument("--sealed-labels", type=Path, default=HERE.parents[1] / "output" / "pairwise_sealed_labels.jsonl")
    parser.add_argument("--limit-pairs", type=int, default=None)
    args = parser.parse_args()
    def cases():
        accepted = 0
        for raw in parquet_rows(dataset_parquet("bigvul", args.split)):
            before, after = (raw.get("func_before") or "").strip(), (raw.get("func_after") or "").strip()
            if int(raw.get("vul") or 0) != 1 or not before or not after or before == after:
                continue
            pair_id = stable_id("heldout_patch", raw.get("project"), raw.get("CVE ID"), raw.get("commit_id"), sha256_text(before + "\x1e" + after))
            common = {"pair_id": pair_id, "dataset": "bigvul", "split": args.split, "source_id": str(raw.get("commit_id")), "project": raw.get("project") or "unknown", "commit_id": raw.get("commit_id"), "cwe_id": raw.get("CWE ID") or "unknown"}
            for side, code, label in (("before", before, 1), ("after", after, 0)):
                yield {**common, "record_id": stable_id("pair_target", pair_id, side), "pair_side": side, "code": code, "code_sha256": sha256_text(code), "sealed_label": label}
            accepted += 1
            if args.limit_pairs is not None and accepted >= args.limit_pairs:
                return
    labeled = list(cases())
    public = [{key: value for key, value in row.items() if key != "sealed_label"} for row in labeled]
    labels = [{"record_id": row["record_id"], "sealed_label": row["sealed_label"], "dataset": row["dataset"], "split": row["split"]} for row in labeled]
    count = write_jsonl(args.output, public)
    write_jsonl(args.sealed_labels, labels)
    write_json(args.output.with_suffix(".manifest.json"), {"source_split": args.split, "records": count, "pairs": count // 2, "sealed_labels_path": str(args.sealed_labels), "policy": "held-out real vulnerable-before/fixed-after pairs"})


if __name__ == "__main__":
    main()
