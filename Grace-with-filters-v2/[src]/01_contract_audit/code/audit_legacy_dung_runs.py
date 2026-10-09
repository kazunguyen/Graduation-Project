"""Read-only teacher audit of Dung's archived GRACE artifacts.

The audit never changes a historical response or prediction. It distinguishes
artifacts that retain raw responses from CSV summaries that cannot be
re-parsed, and measures what legacy graph/retrieval stages actually supplied.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import binary_metrics, contract_provenance, read_jsonl, sha256_file, write_json, write_jsonl  # noqa: E402

PROJECT_ROOT = HERE.parents[4]
LEGACY_ROOT = PROJECT_ROOT / "GRACE-with-filters"
VERDICT_RE = re.compile(r"^[*_`\s]*(non[ -]vulnerable|vulnerable)[*_`\s.!:]*$", re.IGNORECASE)


def as_binary(value: object) -> int | None:
    value = str(value).strip()
    return int(value) if value in {"0", "1"} else None


def parse_legacy_final_verdict(response: str) -> tuple[int | None, str]:
    """Accept only a standalone final verdict, never a keyword in reasoning."""
    lines = [line.strip() for line in response.splitlines() if line.strip()]
    if not lines:
        return None, "empty_response"
    match = VERDICT_RE.fullmatch(lines[-1])
    if not match:
        return None, "last_line_not_exact_legacy_verdict"
    normalized = match.group(1).casefold().replace(" ", "-")
    return (0 if normalized == "non-vulnerable" else 1), "exact_last_line_legacy_verdict"


def with_trivial_baselines(metric_rows: list[dict[str, int]]) -> dict[str, Any]:
    return {
        "observed": binary_metrics(metric_rows),
        "always_vulnerable": binary_metrics([{**row, "prediction": 1} for row in metric_rows]),
        "always_non_vulnerable": binary_metrics([{**row, "prediction": 0} for row in metric_rows]),
    }


def audit_response_file(path: Path, reparsed: list[dict[str, Any]], labels_by_hash: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for row in read_jsonl(path):
        response = row.get("response", row.get("raw_response", ""))
        response = response if isinstance(response, str) else ""
        prediction, method = parse_legacy_final_verdict(response)
        stored = as_binary(row.get("prediction"))
        label_row = labels_by_hash.get(row.get("code_hash"), {})
        label = as_binary(row.get("target", row.get("sealed_label", label_row.get("target"))))
        item = {
            "source_path": str(path), "record_id": row.get("record_id") or label_row.get("record_id"), "request_id": row.get("request_id"),
            "split": row.get("split") or label_row.get("split"), "stored_prediction": stored, "reparsed_prediction": prediction,
            "sealed_label": label, "parse_method": method,
            "reparse_matches_stored": None if prediction is None or stored is None else prediction == stored,
            "raw_response_sha256": hashlib.sha256(response.encode("utf-8", errors="replace")).hexdigest() if response else None,
        }
        rows.append(item)
        reparsed.append(item)
    valid = [row for row in rows if row["reparsed_prediction"] in {0, 1}]
    comparable = [row for row in valid if row["stored_prediction"] in {0, 1}]
    changed = [row for row in comparable if not row["reparse_matches_stored"]]
    metric_rows = [{"prediction": row["reparsed_prediction"], "sealed_label": row["sealed_label"]} for row in valid if row["sealed_label"] in {0, 1}]
    return {
        "kind": "raw_response_jsonl", "path": str(path), "sha256": sha256_file(path), "rows": len(rows),
        "strict_contract_reparse_eligible": 0,
        "legacy_exact_final_verdict_coverage": 0 if not rows else len(valid) / len(rows),
        "legacy_parse_methods": dict(Counter(row["parse_method"] for row in rows)),
        "invalid_response_count": len(rows) - len(valid),
        "changed_prediction_count": len(changed),
        "changed_prediction_by_sealed_label": dict(Counter(str(row["sealed_label"]) for row in changed)),
        "stored_prediction_match": None if not comparable else sum(row["reparse_matches_stored"] for row in comparable) / len(comparable),
        "metrics_from_reparsed_raw_response": with_trivial_baselines(metric_rows),
        "interpretation": "The archived prompt required Vulnerable/Non-vulnerable, not strict final 0/1. This compatibility reparse is an audit only, never the parser for a new run.",
    }


def audit_historical_csv(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    metric_rows = [
        {"prediction": prediction, "sealed_label": label}
        for row in rows
        if (prediction := as_binary(row.get("Prediction"))) in {0, 1}
        and (label := as_binary(row.get("Groundtruth"))) in {0, 1}
    ]
    columns = list(rows[0]) if rows else []
    return {
        "kind": "historical_csv", "path": str(path), "sha256": sha256_file(path), "rows": len(rows), "columns": columns,
        "has_record_ids": False, "has_raw_response": False,
        "has_reasoning_field": any((row.get("Reasoning") or "").strip() for row in rows),
        "strict_contract_reparse_eligible": 0, "metrics_from_stored_predictions_only": with_trivial_baselines(metric_rows),
        "interpretation": "This archive lacks per-record IDs and raw model responses. It is not eligible for strict re-parse, paired testing, or prompt/demo inspection.",
    }


def audit_graph(path: Path) -> dict[str, Any]:
    rows = list(read_jsonl(path))
    no_graph = sum(row.get("graph_verbal") == "(No graph information available)" for row in rows)
    return {
        "path": str(path), "rows": len(rows), "no_graph_count": no_graph,
        "graph_coverage": 0 if not rows else (len(rows) - no_graph) / len(rows),
        "unique_graph_sha256": len({row.get("graph_sha256") for row in rows}),
    }


def audit_retrieval(path: Path) -> dict[str, Any]:
    shapes, exposure = Counter(), Counter()
    queries = 0
    for row in read_jsonl(path):
        demos = row.get("demos", [])
        shapes[tuple(demo.get("label") for demo in demos)] += 1
        exposure.update(demo.get("record_id") for demo in demos if demo.get("record_id"))
        queries += 1
    top = exposure.most_common(10)
    slots = sum(exposure.values())
    return {
        "path": str(path), "queries": queries, "demo_slots": slots,
        "label_shapes": {" | ".join(shape): count for shape, count in shapes.items()},
        "top_10_demo_exposure": [{"record_id": identifier, "count": count, "share_of_demo_slots": 0 if not slots else count / slots} for identifier, count in top],
        "top_10_share_of_demo_slots": 0 if not slots else sum(count for _, count in top) / slots,
    }


def existing(paths: Iterable[Path]) -> list[Path]:
    return [path for path in paths if path.is_file()]


def write_legacy_ledger(path: Path, csv_runs: list[dict[str, Any]], response_runs: list[dict[str, Any]]) -> None:
    fields = [
        "run_id", "git_commit", "contract_hash", "dataset", "split", "target_ids_path", "patch_cards_path",
        "joern_version", "graph_coverage", "model_provider", "model_revision", "prompt_hash", "retrieval_config",
        "temperature", "max_tokens", "seed", "truncation_policy", "raw_responses_path", "parser_report_path",
        "metrics_path", "cost", "labels_previously_viewed", "notes",
    ]
    entries: list[dict[str, Any]] = []
    for run in csv_runs:
        source = Path(run["path"])
        entries.append({
            "run_id": f"legacy_csv:{source.parent.name}:{source.stem}", "git_commit": "unknown_pre_contract",
            "contract_hash": "not_available", "dataset": source.parent.name, "split": "unknown", "target_ids_path": "not_retained",
            "patch_cards_path": "not_applicable", "joern_version": "unknown", "graph_coverage": "unknown",
            "model_provider": "unknown", "model_revision": "unknown", "prompt_hash": "not_retained", "retrieval_config": "not_retained",
            "temperature": "unknown", "max_tokens": "unknown", "seed": "unknown", "truncation_policy": "not_retained",
            "raw_responses_path": "not_retained", "parser_report_path": "not_retained", "metrics_path": run["path"], "cost": "unknown",
            "labels_previously_viewed": "unknown", "notes": "Archival prediction CSV only; not eligible for paired claims or strict re-parse.",
        })
    for run in response_runs:
        source = Path(run["path"])
        entries.append({
            "run_id": f"raw_response_audit:{source.stem}", "git_commit": "unknown_pre_contract", "contract_hash": "not_available",
            "dataset": "see_source_artifact", "split": "see_source_artifact", "target_ids_path": "partially_recoverable_by_code_hash",
            "patch_cards_path": "not_applicable", "joern_version": "see_graph_audit", "graph_coverage": "see_graph_audit",
            "model_provider": "see_source_artifact", "model_revision": "see_source_artifact", "prompt_hash": "in_request_artifact",
            "retrieval_config": "in_retrieval_artifact", "temperature": "see_source_artifact", "max_tokens": "see_source_artifact",
            "seed": "unknown", "truncation_policy": "in_prompt_artifact", "raw_responses_path": run["path"],
            "parser_report_path": "legacy_reparsed_predictions.jsonl", "metrics_path": "dung_teacher_round1_audit.json",
            "cost": "not_reconstructed", "labels_previously_viewed": "unknown", "notes": "Compatibility reparse only; future runs use strict final 0/1 parser.",
        })
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(entries)


def labels_by_code_hash(paths: Iterable[Path]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for path in paths:
        for row in read_jsonl(path):
            if row.get("code_hash") and as_binary(row.get("target")) in {0, 1}:
                result[row["code_hash"]] = {"record_id": row.get("record_id"), "split": row.get("split"), "target": row["target"]}
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    args = parser.parse_args()
    if not LEGACY_ROOT.is_dir():
        raise SystemExit(f"Missing legacy Dung pipeline: {LEGACY_ROOT}")

    response_files = existing([
        LEGACY_ROOT / "step_07_grace_staged" / "output" / "devign" / "05_llm_responses" / "responses.shard_00_of_01.jsonl",
        LEGACY_ROOT / "step_14_external_reveal_test" / "output" / "step_14_08_llm_responses_v2" / "step_14_08_llm_responses_v2.jsonl",
    ])
    graph_files = existing([
        LEGACY_ROOT / "step_07_grace_staged" / "output" / "devign" / "03_graphverb" / "graphverb.jsonl",
        LEGACY_ROOT / "step_14_external_reveal_test" / "output" / "step_14_05_graphverb_v2" / "step_14_05_graphverb.jsonl",
    ])
    retrieval_files = existing([
        LEGACY_ROOT / "step_07_grace_staged" / "output" / "devign" / "02_retrieval" / "retrieval_candidates.jsonl",
        LEGACY_ROOT / "step_14_external_reveal_test" / "output" / "step_14_04_retrieval_v1" / "step_14_04_retrieval_candidates.jsonl",
    ])
    label_files = existing([
        LEGACY_ROOT / "step_07_grace_staged" / "output" / "devign" / "06_predictions" / "grace_predictions.jsonl",
        LEGACY_ROOT / "step_14_external_reveal_test" / "output" / "step_14_00_reveal_external_test_v1" / "step_14_00_external_test_labels.sealed.jsonl",
    ])
    response_labels = labels_by_code_hash(label_files)
    reparsed: list[dict[str, Any]] = []
    csv_runs = [audit_historical_csv(path) for path in sorted((LEGACY_ROOT / "data" / "predictions" / "historical").glob("*/*.csv"))]
    response_runs = [audit_response_file(path, reparsed, response_labels) for path in response_files]
    payload = {
        "audit_version": "dung_teacher_round1_v1",
        "scope": "Read-only audit of archived Dung GRACE artifacts; no old prediction or response is modified.",
        "historical_csv_runs": csv_runs,
        "raw_response_runs": response_runs,
        "graph_artifacts": [audit_graph(path) for path in graph_files],
        "retrieval_artifacts": [audit_retrieval(path) for path in retrieval_files],
        "required_next_actions": [
            "Do not use archival CSV rows for paired claims because they lack record IDs and raw responses.",
            "Do not make graph-grounded claims for artifacts with graph coverage below 1.0.",
            "Use the strict shared final-0/1 parser, raw responses, prompt hashes, target IDs, and demonstration IDs for every new run.",
            "Use a method-independent candidate pool and blinded manual evidence review before interpreting retrieval-score gains.",
        ],
        "contract_provenance": contract_provenance(),
    }
    write_jsonl(args.output_dir / "legacy_reparsed_predictions.jsonl", reparsed)
    write_legacy_ledger(args.output_dir / "dung_legacy_run_ledger.csv", csv_runs, response_runs)
    write_json(args.output_dir / "dung_teacher_round1_audit.json", payload)


if __name__ == "__main__":
    main()
