"""Build a leakage-aware index of real vulnerability-fixing function pairs."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import contract_provenance, dataset_parquet, load_evaluation_contract, parquet_rows, sha256_text, stable_id, write_json, write_jsonl  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    args = parser.parse_args()
    contract = load_evaluation_contract()
    source_split = contract["retrieval_pool"]["source"]
    if source_split != "train":
        raise SystemExit(f"Delta-GRACE requires contract retrieval_pool.source=train, got {source_split!r}")

    seen_pairs: set[str] = set()
    rejected = {"not_vulnerable": 0, "unchanged": 0, "missing_code": 0, "duplicate": 0}

    def records():
        emitted = 0
        for raw in parquet_rows(dataset_parquet("bigvul", source_split)):
            if int(raw.get("vul") or 0) != 1:
                rejected["not_vulnerable"] += 1
                continue
            before, after = (raw.get("func_before") or "").strip(), (raw.get("func_after") or "").strip()
            if not before or not after:
                rejected["missing_code"] += 1
                continue
            if before == after:
                rejected["unchanged"] += 1
                continue
            pair_hash = sha256_text(before + "\x1e" + after)
            if pair_hash in seen_pairs:
                rejected["duplicate"] += 1
                continue
            seen_pairs.add(pair_hash)
            project, cve, commit = raw.get("project") or "unknown", raw.get("CVE ID") or "unknown", raw.get("commit_id") or "unknown"
            yield {
                "patch_id": stable_id("patch", project, cve, commit, pair_hash),
                "group_id": stable_id("cve_group", project, cve, commit),
                "project": project,
                "cve_id": cve,
                "cwe_id": raw.get("CWE ID") or "unknown",
                "commit_id": commit,
                "before": before,
                "after": after,
                "before_sha256": sha256_text(before),
                "after_sha256": sha256_text(after),
                "source_split": source_split,
            }
            emitted += 1

    output = args.output_dir / "patch_pairs.jsonl"
    count = write_jsonl(output, records())
    write_json(args.output_dir / "patch_pairs_manifest.json", {
        "source": str(dataset_parquet("bigvul", source_split)),
        "source_split": source_split,
        "pair_count": count,
        "rejected": rejected,
        "policy": "vulnerable Big-Vul records only; before/after must differ; exact pair duplicates removed",
        "contract_provenance": contract_provenance(),
    })


if __name__ == "__main__":
    main()
