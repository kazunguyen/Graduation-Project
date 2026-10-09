"""Turn real before/after patches into inspectable causal evidence cards.

This stage deliberately does not call an LLM.  It emits conservative lexical
and diff evidence now, while carrying a graph-status field for the Joern export
stage.  `--require-graph` prevents heuristic-only cards from entering a final
LLM experiment.
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import calls, guards, identifiers, read_jsonl, write_json, write_jsonl  # noqa: E402

SINKS = {"memcpy", "memmove", "strcpy", "strncpy", "sprintf", "snprintf", "gets", "read", "recv", "malloc", "calloc", "realloc", "free", "open", "fopen", "system", "execve"}


def changed_lines(before: str, after: str) -> tuple[list[str], list[str], list[str]]:
    diff = list(difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=2))
    removed = [line[1:].strip() for line in diff if line.startswith("-") and not line.startswith("---")]
    added = [line[1:].strip() for line in diff if line.startswith("+") and not line.startswith("+++")]
    return removed, added, diff


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", type=Path, default=HERE.parents[2] / "02_patch_pair_index" / "output" / "patch_pairs.jsonl")
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    parser.add_argument("--require-graph", action="store_true")
    args = parser.parse_args()

    kept, skipped = 0, {"no_changed_security_signal": 0, "missing_graph": 0}

    def cards():
        nonlocal kept
        for pair in read_jsonl(args.pairs):
            removed, added, diff = changed_lines(pair["before"], pair["after"])
            before_calls, after_calls = calls(pair["before"]), calls(pair["after"])
            sinks = sorted((before_calls | after_calls) & SINKS)
            guard_delta = sorted(set(guards(pair["after"])) - set(guards(pair["before"])))
            changed_identifiers = sorted((identifiers("\n".join(removed)) | identifiers("\n".join(added))) - {"if", "else", "return"})[:40]
            if not (sinks or guard_delta or changed_identifiers):
                skipped["no_changed_security_signal"] += 1
                continue
            # A graph exporter may later replace this with joern_exported/failed.
            graph_status = "not_exported"
            if args.require_graph:
                skipped["missing_graph"] += 1
                continue
            evidence = {
                **pair,
                "card_id": f"card:{pair['patch_id'].split(':', 1)[1]}",
                "sinks": sinks,
                "guard_delta": guard_delta,
                "changed_identifiers": changed_identifiers,
                "removed_lines": removed[:20],
                "added_lines": added[:20],
                "unified_diff": diff[:80],
                "pre_calls": sorted(before_calls),
                "post_calls": sorted(after_calls),
                "graph_status": graph_status,
                "evidence_kind": "real_patch_diff",
            }
            kept += 1
            yield evidence

    count = write_jsonl(args.output_dir / "patch_evidence_cards.jsonl", cards())
    write_json(args.output_dir / "evidence_manifest.json", {
        "input": str(args.pairs), "card_count": count, "skipped": skipped,
        "require_graph": args.require_graph,
        "warning": "Cards marked not_exported are suitable only for dry runs and manual audit, not a final graph-grounded claim.",
    })


if __name__ == "__main__":
    main()
