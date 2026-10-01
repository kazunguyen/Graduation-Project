"""Freeze GRACE V2 execution rules and prepare leakage-safe OOF work units."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REQUIRED_POLICY_FIELDS = {
    "artifact_version", "policy_id", "tau_skip", "route_rule", "source_predictions_sha256",
    "prefilter_bundle_sha256", "training_config_sha256",
}


def parse_args() -> argparse.Namespace:
    step_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True, help="Step 01 immutable manifest.jsonl")
    parser.add_argument("--routing-policy", type=Path, required=True, help="Frozen Step 05 routing_policy.json")
    parser.add_argument("--grace-config", type=Path, default=step_root / "configs" / "grace_v2_cot_graphverb_no_prompt_optimization.json")
    parser.add_argument("--grace-source-script", type=Path, required=True, help="Frozen GRACE V2 source entrypoint")
    parser.add_argument("--output-dir", type=Path, default=step_root / "output" / "devign_oof_contract")
    parser.add_argument("--oof-folds", type=int, default=5)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def load_policy(path: Path) -> dict[str, Any]:
    policy = json.loads(path.read_text(encoding="utf-8"))
    missing = REQUIRED_POLICY_FIELDS - policy.keys()
    if missing:
        raise ValueError(f"Routing policy is missing required fields: {sorted(missing)}")
    tau = float(policy["tau_skip"])
    if not 0.0 <= tau <= 1.0:
        raise ValueError(f"Routing policy tau_skip is outside [0, 1]: {tau}")
    if policy["artifact_version"] != "prefilter_routing_policy_v1":
        raise ValueError(f"Unsupported routing policy version: {policy['artifact_version']}")
    return policy


def load_config(path: Path) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("grace_version") != "grace_v2_cot_graphverb_no_prompt_optimization_v1":
        raise ValueError("This Step 6 contract accepts only the frozen GRACE V2 no-optimization config.")
    if config.get("prompt", {}).get("optimization_enabled") is not False:
        raise ValueError("Prompt optimization must remain disabled for this run.")
    if not isinstance(config.get("implementation", {}).get("retrieval_top_k"), int) or config["implementation"]["retrieval_top_k"] <= 0:
        raise ValueError("GRACE retrieval_top_k must be a positive frozen integer.")
    return config


def build_oof_units(manifest: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in manifest:
        if row.get("split") == "train":
            groups[str(row["code_hash"])].append(row)
    if not groups:
        raise ValueError("Manifest has no outer-train records.")
    execution_units: list[dict[str, Any]] = []
    label_rows: list[dict[str, Any]] = []
    for code_hash, members in sorted(groups.items()):
        labels = {int(member["target"]) for member in members}
        if len(labels) != 1:
            raise ValueError(f"Conflicting target labels inside outer-train code_hash group {code_hash}.")
        representative = min(members, key=lambda item: int(item["original_index"]))
        execution_units.append({
            "execution_unit_id": f"oof:{code_hash}",
            "code_hash": code_hash,
            "representative_record_id": representative["record_id"],
            "original_index": int(representative["original_index"]),
            "project": representative.get("project"),
            "commit_id": representative.get("commit_id"),
            "group_size": len(members),
            "member_record_ids": sorted(member["record_id"] for member in members),
            "split": "outer_train",
            "prefilter_bypassed_for_oof": True
        })
        for member in sorted(members, key=lambda item: int(item["original_index"])):
            label_rows.append({
                "record_id": member["record_id"],
                "code_hash": code_hash,
                "target": int(member["target"]),
                "split": "outer_train"
            })
    summary = {
        "outer_train_records": len(label_rows),
        "outer_train_execution_units": len(execution_units),
        "duplicate_records_saved_by_hash_cache": len(label_rows) - len(execution_units),
        "outer_train_vulnerable_records": sum(row["target"] for row in label_rows),
    }
    return execution_units, label_rows, summary


def trace_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "GRACE execution trace v1",
        "type": "object",
        "required": ["record_id", "code_hash", "execution_unit_id", "member_record_ids", "fold_id", "grace_version", "execution_status", "prediction", "cache_key"],
        "properties": {
            "record_id": {"type": "string"}, "code_hash": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
            "execution_unit_id": {"type": "string"}, "member_record_ids": {"type": "array", "items": {"type": "string"}},
            "fold_id": {"type": "integer", "minimum": 0}, "grace_version": {"type": "string"},
            "execution_status": {"enum": ["ok", "cached", "llm_failed", "parse_failed", "feature_failed"]},
            "prediction": {"type": ["integer", "null"], "enum": [0, 1, 2, None]},
            "cache_key": {"type": "string"}, "retrieval": {
                "type": "object", "properties": {"pool_id": {"type": "string"}, "top_k": {"type": "array"}, "top1_top2_margin": {"type": ["number", "null"]}}
            },
            "llm": {"type": "object", "properties": {"model": {"type": "string"}, "prompt_hash": {"type": "string"}, "raw_response_hash": {"type": ["string", "null"]}, "input_tokens": {"type": ["integer", "null"]}, "output_tokens": {"type": ["integer", "null"]}}},
            "timing": {"type": "object", "properties": {"latency_ms": {"type": ["number", "null"]}}},
            "error": {"type": ["object", "null"]}
        },
        "additionalProperties": False
    }


def main() -> int:
    args = parse_args()
    if args.oof_folds < 2:
        raise ValueError("--oof-folds must be at least 2.")
    paths = [args.manifest, args.routing_policy, args.grace_config, args.grace_source_script]
    for path in paths:
        if not path.resolve().is_file():
            raise FileNotFoundError(path)
    output_dir = args.output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        if not args.overwrite:
            raise FileExistsError(f"Output exists: {output_dir}; use --overwrite.")
        shutil.rmtree(output_dir)
    policy, config = load_policy(args.routing_policy.resolve()), load_config(args.grace_config.resolve())
    units, labels, population = build_oof_units(read_jsonl(args.manifest.resolve()))
    prompt_source_hash = sha256(args.grace_source_script.resolve())
    config_hash = sha256(args.grace_config.resolve())
    cache_spec = {
        "key_fields": config["cache"]["key_fields"],
        "canonical_string": "{code_hash}|{grace_version}|{retrieval_pool_id}|{prompt_hash}",
        "hash_algorithm": "sha256",
        "reuse_requires_exact_match": True
    }
    contract = {
        "contract_version": "grace_execution_contract_v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "grace": config,
        "grace_config_sha256": config_hash,
        "grace_source_script": config["implementation"]["source_script"],
        "grace_source_script_sha256": prompt_source_hash,
        "grace_source_snapshot": "source_snapshot/v2_grace.py",
        "routing_policy_id": policy["policy_id"],
        "routing_policy_sha256": sha256(args.routing_policy.resolve()),
        "prefilter_policy_scope": "The prefilter policy is frozen for later cascade routing. It is bypassed for OOF GRACE so every outer-train group obtains one leakage-safe GRACE prediction.",
        "oof": {"folds": args.oof_folds, "group_key": "code_hash", "retrieval_pool_rule": "For fold i, retrieve demonstrations only from the other K-1 outer-train folds."},
        "cache": cache_spec,
        "trace_schema_file": "schemas/grace_trace.schema.json"
    }
    write_json(output_dir / "contract" / "grace_execution_contract.json", contract)
    write_json(output_dir / "schemas" / "grace_trace.schema.json", trace_schema())
    snapshot_path = output_dir / "source_snapshot" / "v2_grace.py"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.grace_source_script.resolve(), snapshot_path)
    write_jsonl(output_dir / "artifacts" / "oof_execution_manifest.jsonl", units)
    write_jsonl(output_dir / "artifacts" / "oof_label_manifest.jsonl", labels)
    write_json(output_dir / "reports" / "oof_population.json", population)
    print(json.dumps({"grace_version": config["grace_version"], "prompt_optimization_enabled": config["prompt"]["optimization_enabled"], **population, "oof_folds": args.oof_folds}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
