"""Create auditable leakage checks and a blinded manual-review sample."""
from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import contract_provenance, jaccard, read_jsonl, tokens, write_json  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--retrievals", type=Path, default=HERE.parents[1] / "output" / "retrievals.jsonl")
    parser.add_argument("--cards", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output" / "audit")
    parser.add_argument("--sample-size", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--near-duplicate-jaccard", type=float, default=0.95)
    args = parser.parse_args()
    cards = {row["card_id"]: row for row in read_jsonl(args.cards)}
    checks, review_rows = [], []
    for target in read_jsonl(args.retrievals):
        for selected in target["selected_cards"]:
            card = cards[selected["card_id"]]
            overlap = jaccard(set(tokens(target["code"])), set(tokens(card["before"])))
            item = {"target_id": target["record_id"], "card_id": card["card_id"], "same_commit": bool(target.get("commit_id") and target.get("commit_id") == card.get("commit_id")), "exact_code": target.get("code_sha256") in {card.get("before_sha256"), card.get("after_sha256")}, "token_jaccard_before": overlap}
            checks.append(item)
            review_rows.append({"target_id": item["target_id"], "card_id": item["card_id"], "target_code": target["code"], "patch_before": card["before"], "patch_after": card["after"], "sink": " | ".join(card.get("sinks", [])), "guard_delta": " | ".join(card.get("guard_delta", [])), "review_sink_correct": "", "review_guard_protects_sink": "", "review_line_evidence": "", "reviewer_notes": ""})
    random.Random(args.seed).shuffle(review_rows)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "blinded_manual_review_sample.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(review_rows[0]) if review_rows else ["target_id", "card_id"])
        writer.writeheader(); writer.writerows(review_rows[:args.sample_size])
    write_json(args.output_dir / "retrieval_audit.json", {"selected_pairs": len(checks), "same_commit_count": sum(row["same_commit"] for row in checks), "exact_code_count": sum(row["exact_code"] for row in checks), "near_duplicate_threshold": args.near_duplicate_jaccard, "near_duplicate_count": sum(row["token_jaccard_before"] >= args.near_duplicate_jaccard for row in checks), "manual_review_sample": str(args.output_dir / "blinded_manual_review_sample.csv"), "contract_provenance": contract_provenance()})


if __name__ == "__main__":
    main()
