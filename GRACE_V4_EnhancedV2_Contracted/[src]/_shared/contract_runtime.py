"""Read the shared evaluation contract directly; never duplicate runtime values."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
GRADUATION_ROOT = PROJECT_ROOT.parent
SHARED_CONTRACT = GRADUATION_ROOT / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml"
VERSION_SPEC = PROJECT_ROOT / "[CONTRACT]" / "v4_experiment_spec.yaml"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_shared_contract() -> dict[str, Any]:
    if not SHARED_CONTRACT.is_file():
        raise FileNotFoundError(f"Missing shared contract: {SHARED_CONTRACT}")
    payload = yaml.safe_load(SHARED_CONTRACT.read_text(encoding="utf-8"))
    if payload.get("contract_version") != "evaluation_contract_v2":
        raise ValueError("Unsupported or unpinned evaluation contract")
    required = {"dataset_split", "retrieval_pool", "backbone_llm", "inference_config", "prompt_context_policy", "evaluation_metrics", "run_tracking"}
    missing = required - payload.keys()
    if missing:
        raise ValueError(f"Shared contract is incomplete: {sorted(missing)}")
    return payload


def load_version_spec() -> dict[str, Any]:
    if not VERSION_SPEC.is_file():
        raise FileNotFoundError(f"Missing V4 experiment spec: {VERSION_SPEC}")
    payload = yaml.safe_load(VERSION_SPEC.read_text(encoding="utf-8"))
    if payload.get("version") != "v4_enhanced_v2_contracted":
        raise ValueError("Wrong V4 experiment spec")
    return payload


def contract_path(relative_path: str) -> Path:
    return (SHARED_CONTRACT.parent / relative_path).resolve()


def run_config(dataset: str, split: str) -> dict[str, Any]:
    contract = load_shared_contract()
    if dataset not in contract["dataset_split"]:
        raise ValueError(f"Dataset not in shared contract: {dataset}")
    if split not in {"train", "validation", "test"}:
        raise ValueError(f"Unsupported split: {split}")
    source = contract["dataset_split"][dataset]
    return {
        "dataset": dataset,
        "split": split,
        "dataset_version": source["dataset_version"],
        "dataset_snapshot": contract_path(source["local_snapshot"]),
        "canonical_schema": contract_path(source["canonical_schema"]),
        "retrieval_pool": contract["retrieval_pool"],
        "backbone_llm": contract["backbone_llm"],
        "inference_config": contract["inference_config"],
        "prompt_context_policy": contract["prompt_context_policy"],
        "evaluation_metrics": contract["evaluation_metrics"],
        "parser_path": contract_path(contract["inference_config"]["parser"].split("::", 1)[0]),
    }


def load_frozen_run(path: Path) -> dict[str, Any]:
    """Load an exact, reviewable run selection; never accept notebook overrides."""
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Missing frozen run config: {path}")
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    required = {"run_config_version", "run_id", "version", "purpose", "dataset", "split", "target_limit", "retrieval", "graph", "execution"}
    missing = required - payload.keys()
    if missing or payload.get("run_config_version") != "frozen_run_v1":
        raise ValueError(f"Invalid frozen run config; missing={sorted(missing)}")
    if payload["version"] != "v4_enhanced_v2_contracted":
        raise ValueError("Frozen run config belongs to another implementation")
    smoke = payload["purpose"] == "validation_smoke_only" and payload["split"] == "validation" and isinstance(payload["target_limit"], int) and payload["target_limit"] > 0
    full_test = payload["purpose"] == "full_test_after_configuration_freeze" and payload["split"] == "test" and payload["target_limit"] is None
    if payload["dataset"] not in {"devign", "reveal"} or not (smoke or full_test):
        raise ValueError("Frozen run must be either a fixed validation smoke run or an explicit full test run (target_limit: null)")
    if payload["retrieval"] != {"selector": "mmr", "per_class": 2} or payload["graph"] != {"view": "verbalized_slice"}:
        raise ValueError("V4 frozen run must use its declared MMR and graph controls")
    return {**payload, "path": path, "sha256": sha256(path), "shared_runtime": run_config(payload["dataset"], payload["split"])}


def provenance() -> dict[str, str]:
    return {
        "shared_contract_path": str(SHARED_CONTRACT),
        "shared_contract_sha256": sha256(SHARED_CONTRACT),
        "version_spec_path": str(VERSION_SPEC),
        "version_spec_sha256": sha256(VERSION_SPEC),
    }
