"""Create split-safe GRACE reliability tables from a passed staged-artifact audit.

No model is fitted here.  The train table is OOF-only, validation is kept for
later calibration/threshold selection, and test labels are never written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage07-dir", type=Path, required=True)
    parser.add_argument("--audit-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--include-test-features", action="store_true", help="Write test features without target/correct fields.")
    parser.add_argument("--allow-posthoc-provenance", action="store_true", help="Allow a matching post-hoc attestation and record that status in the output manifest.")
    parser.add_argument("--allow-unverified-provenance", action="store_true", help="Explicitly acknowledge that this table is not eligible for final claims until provenance is repaired.")
    parser.add_argument("--resume", action="store_true", help="Reuse a completed output only when its input hashes match.")
    return parser.parse_args()


def jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{number}") from exc


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def demo_features(retrieval: dict[str, Any]) -> dict[str, Any]:
    demos = retrieval["demos"]
    scores = [float(demo["score"]) for demo in demos]
    vulnerable_scores = [float(demo["score"]) for demo in demos if str(demo["label"]).lower() == "vulnerable"]
    safe_scores = [float(demo["score"]) for demo in demos if str(demo["label"]).lower() != "vulnerable"]
    return {
        "retrieval_pool_id": retrieval["retrieval_pool_id"],
        "retrieval_demo_count": len(demos),
        "retrieval_top1_score": scores[0] if scores else None,
        "retrieval_top2_score": scores[1] if len(scores) > 1 else None,
        "retrieval_top1_top2_margin": scores[0] - scores[1] if len(scores) > 1 else None,
        "retrieval_score_mean": sum(scores) / len(scores) if scores else None,
        # Retrieval intentionally selects two demos from each label.  A count
        # or ratio is therefore constant and cannot be a reliability signal.
        # Keep score evidence instead; positive margin means the vulnerable
        # demos have greater aggregate retrieval score.
        "retrieval_vulnerable_score_sum": sum(vulnerable_scores) if vulnerable_scores else 0.0,
        "retrieval_nonvulnerable_score_sum": sum(safe_scores) if safe_scores else 0.0,
        "retrieval_label_score_margin": (sum(vulnerable_scores) - sum(safe_scores)) if demos else None,
    }


def selected(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """Keep the join metadata only; prompts, code and raw LLM text stay on disk."""
    return {field: row.get(field) for field in fields}


def main() -> int:
    args = parse_args()
    audit = json.loads(args.audit_report.resolve().read_text(encoding="utf-8"))
    if not audit.get("integrity_passed"):
        raise ValueError("Audit integrity did not pass; do not materialize reliability data.")
    posthoc_allowed = bool(audit.get("posthoc_attested")) and args.allow_posthoc_provenance
    if not audit.get("provenance_verified") and not posthoc_allowed and not args.allow_unverified_provenance:
        raise ValueError("Frozen GRACE provenance is unverified. Repair/attest it first, or explicitly pass --allow-unverified-provenance for exploratory-only data.")
    stage = args.stage07_dir.resolve()
    base = stage / "output" / "devign"
    paths = {
        "units": base / "01_units" / "units.jsonl",
        "retrieval": base / "02_retrieval" / "retrieval_candidates.jsonl",
        "graphs": base / "03_graphverb" / "graphverb.jsonl",
        "requests": base / "04_llm_requests" / "llm_requests.jsonl",
        "responses": base / "05_llm_responses" / "responses.shard_00_of_01.jsonl",
    }
    if any(not path.is_file() for path in paths.values()):
        raise FileNotFoundError("Stage 07 input is missing.")
    input_hashes = {name: sha256(path) for name, path in paths.items()}
    output = args.output_dir.resolve()
    manifest_path = output / "artifact_manifest.json"
    if output.exists():
        if not args.resume:
            raise FileExistsError(f"Output directory already exists: {output}; choose a new directory or pass --resume.")
        if not any(output.iterdir()):
            raise ValueError("Cannot resume an empty output directory.")
        if not manifest_path.is_file():
            raise ValueError("Cannot resume without artifact_manifest.json.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes or old.get("include_test_features") != args.include_test_features:
            raise ValueError("Resume refused: Stage 07 input or output options changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0

    units = [selected(row, ("execution_unit_id", "code_hash", "member_record_ids", "split", "oof_fold", "target")) for row in jsonl(paths["units"])]
    retrieval = {row["execution_unit_id"]: selected(row, ("execution_unit_id", "retrieval_pool_id", "demos")) for row in jsonl(paths["retrieval"])}
    graphs = {row["execution_unit_id"]: selected(row, ("execution_unit_id", "graph_sha256")) for row in jsonl(paths["graphs"])}
    requests = {row["execution_unit_id"]: selected(row, ("execution_unit_id", "request_id", "prompt_sha256")) for row in jsonl(paths["requests"])}
    responses = {row["execution_unit_id"]: selected(row, ("execution_unit_id", "status", "prediction", "latency_ms", "response_sha256")) for row in jsonl(paths["responses"])}
    rows_by_split: dict[str, list[dict[str, Any]]] = {"train": [], "validation": [], "test": []}
    for unit in units:
        unit_id = unit["execution_unit_id"]
        if not all(unit_id in table for table in (retrieval, graphs, requests, responses)):
            raise ValueError(f"Incomplete Stage 07 join for {unit_id}")
        response, request = responses[unit_id], requests[unit_id]
        if response.get("status") != "ok" or response.get("prediction") not in (0, 1):
            raise ValueError(f"Non-usable GRACE response for {unit_id}")
        common = {
            "record_id": None, "code_hash": unit["code_hash"], "execution_unit_id": unit_id,
            "split": unit["split"], "oof_fold": unit.get("oof_fold"), "grace_prediction": int(response["prediction"]),
            "parse_status": response["status"], "llm_latency_ms": response.get("latency_ms"),
            "llm_response_sha256": response.get("response_sha256"), "request_id": request["request_id"],
            "prompt_sha256": request["prompt_sha256"], "graph_sha256": graphs[unit_id].get("graph_sha256"),
            **demo_features(retrieval[unit_id]),
        }
        for record_id in unit["member_record_ids"]:
            row = {**common, "record_id": record_id}
            if unit["split"] != "test":
                row["target"] = int(unit["target"])
                row["grace_correct"] = int(row["grace_prediction"] == row["target"])
            rows_by_split[unit["split"]].append(row)
    output.mkdir(parents=True, exist_ok=False)
    files = {"train": "oof_train.jsonl", "validation": "outer_validation.jsonl"}
    if args.include_test_features:
        files["test"] = "outer_test_features_sealed.jsonl"
    for split, filename in files.items():
        atomic_jsonl(output / filename, sorted(rows_by_split[split], key=lambda row: row["record_id"]))
    manifest = {
        "artifact_version": "reliability_table_v1",
        "input_sha256": input_hashes,
        "audit_report_sha256": sha256(args.audit_report.resolve()),
        "provenance_verified": bool(audit.get("provenance_verified")),
        "posthoc_attested": bool(audit.get("posthoc_attested")),
        "exploratory_only": not bool(audit.get("provenance_verified") or posthoc_allowed),
        "include_test_features": args.include_test_features,
        "rows": {split: len(rows_by_split[split]) for split in files},
        "correctness_by_split": {split: dict(Counter(row.get("grace_correct") for row in rows_by_split[split])) for split in ("train", "validation")},
        "test_labels_written": False,
    }
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
