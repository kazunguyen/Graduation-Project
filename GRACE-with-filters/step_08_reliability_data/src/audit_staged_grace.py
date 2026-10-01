"""Audit Stage 07 artifacts before they are used for reliability learning.

This command is deliberately read-only with respect to Stage 07.  Its report
is an explicit gate: structural integrity is necessary, but it does not turn
an undocumented Stage 07 run into a provenance-verified GRACE experiment.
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
    parser.add_argument("--contract-dir", type=Path, required=True)
    parser.add_argument("--posthoc-contract-dir", type=Path, help="Optional output directory from create_posthoc_staged_contract.py.")
    parser.add_argument("--staged-execution-contract", type=Path, help="Pre-run contract from Stage 07 freeze_execution_contract.py.")
    parser.add_argument("--execution-traces", type=Path, help="Stage 07 trace JSONL written by write_execution_traces.py.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true", help="Replace only this audit report atomically.")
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


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def check(name: str, passed: bool, **details: Any) -> dict[str, Any]:
    return {"name": name, "passed": passed, **details}


def selected(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """Drop prompt/code/response text: the audit never needs it in RAM."""
    return {field: row.get(field) for field in fields}


def main() -> int:
    args = parse_args()
    stage = args.stage07_dir.resolve()
    contract_dir = args.contract_dir.resolve()
    artifact = stage / "output" / "devign"
    paths = {
        "units": artifact / "01_units" / "units.jsonl",
        "retrieval": artifact / "02_retrieval" / "retrieval_candidates.jsonl",
        "graphs": artifact / "03_graphverb" / "graphverb.jsonl",
        "requests": artifact / "04_llm_requests" / "llm_requests.jsonl",
        "responses": artifact / "05_llm_responses" / "responses.shard_00_of_01.jsonl",
        "predictions": artifact / "06_predictions" / "grace_predictions.jsonl",
        "contract": contract_dir / "contract" / "grace_execution_contract.json",
        "oof_labels": contract_dir / "artifacts" / "oof_label_manifest.jsonl",
        "snapshot": contract_dir / "source_snapshot" / "v2_grace.py",
        "staged_core": stage / "src" / "grace_v2_core.py",
    }
    absent = [name for name, path in paths.items() if not path.is_file()]
    if absent:
        raise FileNotFoundError(f"Required files are missing: {absent}")
    output = args.output.resolve()
    if output.exists() and not args.overwrite:
        raise FileExistsError(f"Audit already exists: {output}; use --overwrite to refresh that report.")

    units = [selected(row, ("execution_unit_id", "code_hash", "member_record_ids", "split", "oof_fold")) for row in jsonl(paths["units"])]
    if len({row.get("execution_unit_id") for row in units}) != len(units):
        raise ValueError("Duplicate or missing execution_unit_id in units.")
    unit_by_id = {row["execution_unit_id"]: row for row in units}
    unit_ids = set(unit_by_id)
    record_to_unit = {
        record_id: unit
        for unit in units
        for record_id in unit.get("member_record_ids", [])
    }
    if len(record_to_unit) != sum(len(row.get("member_record_ids", [])) for row in units):
        raise ValueError("A raw record belongs to more than one execution unit.")

    checks: list[dict[str, Any]] = []
    id_sets: dict[str, set[str]] = {}
    for name in ("retrieval", "graphs", "requests", "responses"):
        fields = ("execution_unit_id",)
        rows = [selected(row, fields) for row in jsonl(paths[name])]
        ids = {str(row.get("execution_unit_id")) for row in rows if row.get("execution_unit_id")}
        id_sets[name] = ids
        checks.append(check(
            f"{name}_coverage", ids == unit_ids and len(rows) == len(ids),
            rows=len(rows), unique_execution_units=len(ids),
            missing_execution_units=len(unit_ids - ids), unexpected_execution_units=len(ids - unit_ids),
        ))

    responses = [selected(row, ("execution_unit_id", "status", "prediction")) for row in jsonl(paths["responses"])]
    response_status = Counter(str(row.get("status")) for row in responses)
    invalid_response_predictions = sum(row.get("prediction") not in (0, 1) for row in responses)
    checks.append(check("responses_are_binary_ok", response_status == {"ok": len(responses)} and invalid_response_predictions == 0,
                        status_counts=dict(response_status), non_binary_predictions=invalid_response_predictions))

    retrieval_violations: list[dict[str, str]] = []
    for row in jsonl(paths["retrieval"]):
        unit = unit_by_id.get(row.get("execution_unit_id"))
        if unit is None:
            continue
        demos = row.get("demos", [])
        if len(demos) != 4:
            retrieval_violations.append({"execution_unit_id": unit["execution_unit_id"], "reason": "demo_count_not_four"})
        for demo in demos:
            demo_unit = record_to_unit.get(demo.get("record_id"))
            if demo_unit is None:
                retrieval_violations.append({"execution_unit_id": unit["execution_unit_id"], "reason": "unknown_demo"})
            elif demo_unit["code_hash"] == unit["code_hash"]:
                retrieval_violations.append({"execution_unit_id": unit["execution_unit_id"], "reason": "self_demo"})
            elif demo_unit["split"] != "train":
                retrieval_violations.append({"execution_unit_id": unit["execution_unit_id"], "reason": "demo_not_outer_train"})
            elif unit["split"] == "train" and demo_unit.get("oof_fold") == unit.get("oof_fold"):
                retrieval_violations.append({"execution_unit_id": unit["execution_unit_id"], "reason": "same_oof_fold_demo"})
    checks.append(check("retrieval_is_leakage_safe", not retrieval_violations, violations=len(retrieval_violations), examples=retrieval_violations[:10]))

    prediction_rows = [selected(row, ("record_id", "status", "prediction")) for row in jsonl(paths["predictions"])]
    prediction_ids = [row.get("record_id") for row in prediction_rows]
    expected_records = set(record_to_unit)
    checks.append(check(
        "predictions_expand_each_raw_record_once",
        len(prediction_ids) == len(expected_records) and set(prediction_ids) == expected_records and len(set(prediction_ids)) == len(prediction_ids),
        rows=len(prediction_rows), expected_raw_records=len(expected_records),
        missing_records=len(expected_records - set(prediction_ids)), unexpected_records=len(set(prediction_ids) - expected_records),
        duplicate_records=len(prediction_ids) - len(set(prediction_ids)),
    ))
    prediction_status = Counter(str(row.get("status")) for row in prediction_rows)
    invalid_predictions = sum(row.get("prediction") not in (0, 1) for row in prediction_rows)
    checks.append(check("predictions_are_binary_ok", prediction_status == {"ok": len(prediction_rows)} and invalid_predictions == 0,
                        status_counts=dict(prediction_status), non_binary_predictions=invalid_predictions))

    oof_labels = list(jsonl(paths["oof_labels"]))
    train_records = {record_id for record_id, unit in record_to_unit.items() if unit["split"] == "train"}
    oof_label_records = {row.get("record_id") for row in oof_labels}
    checks.append(check("contract_oof_population_matches_train", train_records == oof_label_records,
                        contract_records=len(oof_label_records), staged_train_records=len(train_records),
                        missing=len(train_records - oof_label_records), unexpected=len(oof_label_records - train_records)))

    contract = json.loads(paths["contract"].read_text(encoding="utf-8"))
    # ``oof_fold`` and response ``status`` are useful operational fields, but
    # the Stage 06 trace requires an immutable GRACE identity and cache key.
    # Neither is persisted in the Stage 07 run artifacts.
    required_trace_fields = {"grace_version", "cache_key"}
    sample_unit_fields = set(units[0]) if units else set()
    provenance_fields_present = required_trace_fields <= sample_unit_fields
    snapshot_hash, staged_core_hash = sha256(paths["snapshot"]), sha256(paths["staged_core"])
    checks.append(check("frozen_execution_provenance_recorded", provenance_fields_present and snapshot_hash == staged_core_hash,
                        required_fields=sorted(required_trace_fields), present_in_units=sorted(required_trace_fields & sample_unit_fields),
                        frozen_source_sha256=snapshot_hash, staged_core_sha256=staged_core_hash,
                        contract_grace_version=contract.get("grace", {}).get("grace_version")))

    posthoc_attested = False
    fresh_provenance_verified = False
    if bool(args.staged_execution_contract) != bool(args.execution_traces):
        raise ValueError("Pass --staged-execution-contract and --execution-traces together.")
    if args.staged_execution_contract:
        fresh_contract_path = args.staged_execution_contract.resolve()
        trace_path = args.execution_traces.resolve()
        if not fresh_contract_path.is_file() or not trace_path.is_file():
            raise FileNotFoundError("Staged execution contract or trace file is missing.")
        fresh_contract = json.loads(fresh_contract_path.read_text(encoding="utf-8"))
        fresh_hash = sha256(fresh_contract_path)
        trace_rows = list(jsonl(trace_path))
        trace_ids = {row.get("execution_unit_id") for row in trace_rows}
        fresh_provenance_verified = (
            fresh_contract.get("contract_version") == "grace_staged_execution_contract_v1"
            and fresh_contract.get("frozen_before_stage") == "01_prepare_units"
            and trace_ids == unit_ids and len(trace_rows) == len(trace_ids)
            and all(row.get("execution_contract_sha256") == fresh_hash and row.get("grace_version") == fresh_contract.get("grace_version") and row.get("cache_key") for row in trace_rows)
        )
        checks.append(check("pre_run_contract_and_trace_match", fresh_provenance_verified,
                            trace_execution_units=len(trace_ids), expected_execution_units=len(unit_ids),
                            contract_sha256=fresh_hash, grace_version=fresh_contract.get("grace_version")))
    if args.posthoc_contract_dir:
        posthoc_root = args.posthoc_contract_dir.resolve()
        posthoc_file = posthoc_root / "contract" / "grace_execution_contract_posthoc.json"
        trace_file = posthoc_root / "traces" / "grace_staged_traces.jsonl"
        if not posthoc_file.is_file() or not trace_file.is_file():
            raise FileNotFoundError("Post-hoc contract directory is missing its contract or trace file.")
        posthoc = json.loads(posthoc_file.read_text(encoding="utf-8"))
        staged_hashes = {name: sha256(paths[name]) for name in ("units", "retrieval", "graphs", "requests", "responses", "predictions")}
        trace_ids = {row.get("execution_unit_id") for row in jsonl(trace_file)}
        posthoc_check = (
            posthoc.get("provenance_status") == "posthoc_attested"
            and posthoc.get("inputs_sha256") == staged_hashes
            and trace_ids == unit_ids
        )
        checks.append(check("posthoc_contract_matches_staged_artifacts", posthoc_check,
                            trace_execution_units=len(trace_ids), expected_execution_units=len(unit_ids),
                            input_hashes_match=posthoc.get("inputs_sha256") == staged_hashes))
        posthoc_attested = posthoc_check

    integrity_passed = all(item["passed"] for item in checks if item["name"] != "frozen_execution_provenance_recorded")
    provenance_verified = fresh_provenance_verified or next(item["passed"] for item in checks if item["name"] == "frozen_execution_provenance_recorded")
    integrity_blockers = [
        f"Integrity check failed: {item['name']}."
        for item in checks
        if not item["passed"] and item["name"] != "frozen_execution_provenance_recorded"
    ]
    report = {
        "artifact_version": "staged_grace_audit_v1",
        "stage07_dir": str(stage),
        "contract_dir": str(contract_dir),
        "inputs_sha256": {name: sha256(path) for name, path in paths.items() if name not in {"snapshot", "staged_core"}},
        "counts": {"execution_units": len(units), "raw_records": len(expected_records), "units_by_split": dict(Counter(row["split"] for row in units))},
        "integrity_passed": integrity_passed,
        "provenance_verified": provenance_verified,
        "posthoc_attested": posthoc_attested,
        "provenance_status": "frozen_verified" if provenance_verified else ("posthoc_attested" if posthoc_attested else "unverified"),
        "blockers": integrity_blockers + ([] if provenance_verified or posthoc_attested else [
            "Stage 07 artifacts do not record the frozen grace_version and cache_key required to identify a reproducible GRACE trace.",
            "The current staged prompt helper SHA-256 differs from the Stage 06 frozen V2 source snapshot; equivalence has not been established.",
        ]),
        "warnings": [] if provenance_verified else ([
            "This run is post-hoc attested. It reuses existing responses and is not evidence that identity was frozen before execution."
        ] if posthoc_attested else []),
        "checks": checks,
    }
    atomic_json(output, report)
    print(json.dumps({key: report[key] for key in ("counts", "integrity_passed", "provenance_verified", "posthoc_attested", "provenance_status", "blockers", "warnings")}, indent=2))
    return 0 if integrity_passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
