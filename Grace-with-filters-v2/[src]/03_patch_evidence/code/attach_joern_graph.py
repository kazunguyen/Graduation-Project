"""Attach exported Joern artifacts to cards and derive a transparent graph diff.

The output keeps cards whose export failed, but marks them inadmissible for a
graph-grounded run.  Callers can use `--only-exported` to make this a hard
gate rather than quietly falling back to a text-only pipeline.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import identifiers, read_jsonl, write_json, write_jsonl  # noqa: E402

LABEL_RE = re.compile(r'label\s*=\s*"([^"]+)"')
EDGE_RE = re.compile(r"^\s*[^\s].*?\s+->\s+.*?(?:\[.*\])?\s*;?\s*$")


def graph_labels(path: Path) -> set[str]:
    labels: set[str] = set()
    for dot in path.rglob("*.dot"):
        text = dot.read_text(encoding="utf-8", errors="replace")
        labels.update(item.replace("\\n", " ")[:240] for item in LABEL_RE.findall(text))
    return labels


def graph_edges(path: Path) -> set[str]:
    edges: set[str] = set()
    for dot in path.rglob("*.dot"):
        for line in dot.read_text(encoding="utf-8", errors="replace").splitlines():
            if EDGE_RE.match(line):
                edges.add(" ".join(line.split())[:240])
    return edges


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cards", type=Path, default=HERE.parents[1] / "output" / "patch_evidence_cards.jsonl")
    parser.add_argument("--cpg-manifest", type=Path, default=HERE.parents[1] / "output" / "cpg" / "cpg_export_manifest.jsonl")
    parser.add_argument("--cpg-dir", type=Path, default=HERE.parents[1] / "output" / "cpg")
    parser.add_argument("--output", type=Path, default=HERE.parents[1] / "output" / "patch_evidence_cards_with_cpg.jsonl")
    parser.add_argument("--only-exported", action="store_true")
    args = parser.parse_args()
    if not args.cpg_manifest.is_file():
        raise SystemExit(
            f"Missing CPG export manifest: {args.cpg_manifest}. "
            "Run export_joern_cpg.py successfully first; do not run this "
            "attachment step after a failed export."
        )
    manifests = {item["card_id"]: item for item in read_jsonl(args.cpg_manifest)}
    rejected = 0
    def rows():
        nonlocal rejected
        for card in read_jsonl(args.cards):
            item = manifests.get(card["card_id"])
            status = "not_exported" if item is None else item["graph_status"]
            card_dir = args.cpg_dir / card["card_id"].replace(":", "_")
            before, after = graph_labels(card_dir / "before"), graph_labels(card_dir / "after")
            before_edges, after_edges = graph_edges(card_dir / "before"), graph_edges(card_dir / "after")
            graph_content_present = bool(before or after or before_edges or after_edges)
            graph_diff = {
                "before_nodes": sorted(before)[:30], "after_nodes": sorted(after)[:30],
                "before_only_nodes": sorted(before - after)[:30],
                "after_only_nodes": sorted(after - before)[:30],
                "before_only_edges": sorted(before_edges - after_edges)[:30],
                "after_only_edges": sorted(after_edges - before_edges)[:30],
                "changed_edges": sorted(before_edges ^ after_edges)[:30],
                "changed_node_token_overlap": sorted((identifiers(" ".join(before ^ after)) & set(card["changed_identifiers"])))[:30],
            }
            admissible = status == "joern_exported" and graph_content_present
            if args.only_exported and not admissible:
                rejected += 1
                continue
            yield {**card, "graph_status": status, "graph_diff": graph_diff, "graph_content_present": graph_content_present, "admissible_for_graph_prompt": admissible}
    count = write_jsonl(args.output, rows())
    write_json(args.output.with_suffix(".manifest.json"), {"input_cards": str(args.cards), "cpg_manifest": str(args.cpg_manifest), "only_exported": args.only_exported, "card_count": count, "rejected": rejected})


if __name__ == "__main__":
    main()
