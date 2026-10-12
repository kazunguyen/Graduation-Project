"""Render Delta-GRACE prompts through the authoritative contract template."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import contract_path, contract_provenance, load_evaluation_contract, read_jsonl, sha256_text, write_json, write_jsonl  # noqa: E402


def bounded_card(card: dict, max_chars: int) -> str:
    """A labeled reference pair, bounded as one contrastive demonstration."""
    value = "\n".join([
        f"PATCH-CAUSAL REFERENCE {card['card_id']} (CWE: {card.get('cwe_id', 'unknown')})",
        "VULNERABLE PRE-FIX STATE:", card["before"],
        "NON-VULNERABLE POST-FIX STATE:", card["after"],
        f"PATCH DELTA: sinks={','.join(card.get('sinks', [])) or 'none'}; guards={ '|'.join(card.get('guard_delta', [])) or 'none'}",
    ])
    return value[:max_chars]


def graph_context(cards: list[dict], max_nodes: int, max_edges: int, max_chars: int | None = None) -> str:
    nodes, edges = [], []
    for card in cards:
        diff = card.get("graph_diff", {})
        nodes.extend(diff.get("before_only_nodes", []) or diff.get("before_nodes", []))
        nodes.extend(diff.get("after_only_nodes", []) or diff.get("after_nodes", []))
        edges.extend(diff.get("changed_edges", []))
        if not diff.get("changed_edges"):
            edges.extend(diff.get("before_only_edges", []))
            edges.extend(diff.get("after_only_edges", []))
    context = "\n".join([
        "Delta-GRACE Joern PDG patch-delta context.",
        "NODES: " + (" | ".join(nodes[:max_nodes]) or "none exported"),
        "EDGES: " + (" | ".join(edges[:max_edges]) or "none exported"),
    ])
    # The contract requires prefix-preserving truncation. Graph evidence is the
    # optional context block, so trim it before ever dropping target/demo text.
    return context if max_chars is None else context[:max_chars]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--retrievals", type=Path, default=HERE.parents[2] / "04_causal_retrieval" / "output" / "retrievals.jsonl")
    parser.add_argument("--cards", type=Path, default=HERE.parents[2] / "03_patch_evidence" / "output" / "patch_evidence_cards_with_cpg.jsonl")
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    contract = load_evaluation_contract()
    policy = contract["prompt_context_policy"]
    truncation = policy["truncation_policy"]
    template_path = contract_path(policy["template"])
    template = template_path.read_text(encoding="utf-8")
    card_map = {row["card_id"]: row for row in read_jsonl(args.cards)}

    def prompts():
        for index, target in enumerate(read_jsonl(args.retrievals)):
            cards = [card_map[item["card_id"]] for item in target["selected_cards"] if item["card_id"] in card_map]
            if not cards:
                raise ValueError(f"No selected cards available for {target['record_id']}")
            if policy["graph"] and any(not card.get("admissible_for_graph_prompt") for card in cards):
                raise ValueError(f"Contract requires non-empty exported graph evidence for {target['record_id']}")
            demonstrations = "\n\n".join(bounded_card(card, int(truncation["contrastive_demo_max_chars"])) for card in cards)
            target_code = target["code"][:int(truncation["target_code_max_chars"])]
            context_limit = int(policy["context_limit"])
            prompt_without_graph = template.format(
                target_code=target_code,
                graph_context="",
                demonstrations=demonstrations,
            )
            graph_budget = context_limit - len(prompt_without_graph)
            if graph_budget < 0:
                raise ValueError(
                    f"Target and demonstrations exceed contract context_limit before graph context: {target['record_id']}"
                )
            full_graph_context = graph_context(
                cards, int(truncation["graph_nodes_max"]), int(truncation["graph_edges_max"])
            )
            bounded_graph_context = graph_context(
                cards,
                int(truncation["graph_nodes_max"]),
                int(truncation["graph_edges_max"]),
                max_chars=graph_budget,
            )
            prompt = template.format(
                target_code=target_code,
                graph_context=bounded_graph_context,
                demonstrations=demonstrations,
            )
            if len(prompt) > context_limit:
                raise ValueError(f"Rendered prompt exceeds contract context_limit after graph truncation: {target['record_id']}")
            yield {
                "target_id": target["record_id"], "record_id": target["record_id"], "canonical_split_id": target.get("canonical_split_id"),
                "dataset": target["dataset"], "split": target["split"],
                "pair_id": target.get("pair_id"), "pair_side": target.get("pair_side"),
                "initial_candidate_card_ids": target["initial_candidate_card_ids"], "selected_cards": target["selected_cards"],
                "demonstration_ids": [card["card_id"] for card in cards], "prompt": prompt,
                "prompt_sha256": sha256_text(prompt), "prompt_chars": len(prompt),
                "graph_context_chars": len(bounded_graph_context),
                "graph_context_truncated": len(bounded_graph_context) < len(full_graph_context),
            }
            if args.limit is not None and index + 1 >= args.limit:
                return
    count = write_jsonl(args.output_dir / "prompts.jsonl", prompts())
    write_json(args.output_dir / "prompt_manifest.json", {
        "count": count, "template_path": str(template_path), "template_sha256": sha256_text(template),
        "prompt_context_policy": policy, "contract_provenance": contract_provenance(),
    })


if __name__ == "__main__":
    main()
