"""Retrieve patch evidence without class-stratified or label-aware ranking."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import calls, contract_provenance, guards, identifiers, jaccard, load_evaluation_contract, read_jsonl, write_json, write_jsonl  # noqa: E402


def feature(code: str) -> dict[str, set[str]]:
    return {"tokens": identifiers(code), "calls": calls(code), "guards": set(guards(code))}


def score(target: dict[str, set[str]], card: dict) -> tuple[float, dict[str, float]]:
    card_tokens = set(card.get("changed_identifiers", [])) | set(card.get("pre_calls", [])) | set(card.get("post_calls", []))
    components = {
        "token": jaccard(target["tokens"], card_tokens),
        "sink": jaccard(target["calls"], set(card.get("sinks", []))),
        "guard": jaccard(target["guards"], set(card.get("guard_delta", []))),
    }
    return 0.45 * components["token"] + 0.40 * components["sink"] + 0.15 * components["guard"], components


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cards", type=Path, default=HERE.parents[2] / "03_patch_evidence" / "output" / "patch_evidence_cards.jsonl")
    parser.add_argument("--dataset", choices=("devign", "reveal", "bigvul"), default="devign")
    parser.add_argument("--split", choices=("train", "validation", "test"), default="validation")
    parser.add_argument("--targets-jsonl", type=Path, default=HERE.parents[2] / "00_target_manifest" / "output" / "targets.jsonl", help="Public, label-free target manifest.")
    parser.add_argument("--top-k", type=int, default=2)
    parser.add_argument("--max-targets", type=int, default=None)
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    args = parser.parse_args()
    contract = load_evaluation_contract()
    candidate_pool_size = int(contract["retrieval_pool"]["candidate_pool_size"])
    cards = list(read_jsonl(args.cards))
    if not cards:
        raise SystemExit("No cards available. Run stage 03 first.")
    targets = list(read_jsonl(args.targets_jsonl))
    if args.max_targets is not None:
        targets = targets[:args.max_targets]
    for target in targets:
        if "label" in target or "sealed_label" in target:
            raise ValueError("Target manifest exposes a label; build it with stage 00 before retrieval.")
        if target.get("dataset") != args.dataset or target.get("split") != args.split:
            raise ValueError(f"Target manifest does not match --dataset/--split: {target.get('record_id')}")
    excluded_same_commit = 0

    def rows():
        nonlocal excluded_same_commit
        for target in targets:
            target_feature = feature(target["code"])
            initial = []
            for card in cards:
                # Prevent direct same-commit and exact-source leakage.  The target
                # label is intentionally absent from this branch.
                if target.get("commit_id") and target["commit_id"] == card.get("commit_id"):
                    excluded_same_commit += 1
                    continue
                if target["code_sha256"] in {card.get("before_sha256"), card.get("after_sha256")}:
                    excluded_same_commit += 1
                    continue
                # This is the frozen, method-independent initial candidate pool.
                initial_score = jaccard(target_feature["tokens"], set(card.get("changed_identifiers", [])) | set(card.get("pre_calls", [])) | set(card.get("post_calls", [])))
                initial.append((initial_score, card))
            initial.sort(key=lambda item: (-item[0], item[1]["card_id"]))
            initial = initial[:candidate_pool_size]
            ranked = []
            for _, card in initial:
                total, components = score(target_feature, card)
                ranked.append((total, card, components))
            ranked.sort(key=lambda item: (-item[0], item[1]["card_id"]))
            selected = [{"card_id": card["card_id"], "patch_id": card["patch_id"], "score": round(total, 8), "components": components, "cwe_id": card["cwe_id"], "project": card["project"], "sinks": card["sinks"], "guard_delta": card["guard_delta"]} for total, card, components in ranked[:args.top_k]]
            yield {**target, "retrieval_method": "label_free_patch_evidence_v1", "initial_candidate_card_ids": [card["card_id"] for _, card in initial], "selected_cards": selected}

    output = args.output_dir / "retrievals.jsonl"
    count = write_jsonl(output, rows())
    write_json(args.output_dir / "retrieval_manifest.json", {
        "dataset": args.dataset, "split": args.split, "targets": count, "targets_jsonl": None if args.targets_jsonl is None else str(args.targets_jsonl), "cards_considered": len(cards), "candidate_pool_size": candidate_pool_size, "demonstration_policy": contract["retrieval_pool"]["demonstration_policy"], "top_k": args.top_k,
        "leakage_exclusions": excluded_same_commit,
        "target_manifest": str(args.targets_jsonl),
        "warning": "Same-project and near-duplicate filtering must be audited before a confirmatory external run.",
        "contract_provenance": contract_provenance(),
    })


if __name__ == "__main__":
    main()
