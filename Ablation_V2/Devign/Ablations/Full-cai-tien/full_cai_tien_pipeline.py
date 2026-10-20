"""Contract-controlled full GRACE pipeline for the Devign improvement arm.

This module is called by the notebook in the same directory.  It deliberately
keeps the stages explicit so every reusable artifact is checkpointed and every
join is performed by ``record_id`` plus ``code_sha256``.
"""
from __future__ import annotations

import hashlib
import heapq
import json
import math
import os
import re
import threading
import time
import gc
import tempfile
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from fpt_provider import load_fpt_settings, fpt_identity, fpt_sdk


@dataclass(frozen=True)
class PipelineConfig:
    root: Path
    dataset: str = "devign"
    split: str = "validation"
    workers: int = 4
    inference_workers: int = 10
    retrieval_checkpoint_every: int = 10
    run_inference: bool = True
    max_targets: int | None = None


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_text(value: str) -> str:
    return sha256_bytes(value.encode("utf-8", errors="replace"))


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{line_number}") from exc
    return rows


def iter_jsonl(path: Path):
    """Stream JSONL rows so large CPG and prompt artifacts stay off the heap."""
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{line_number}") from exc


def _repair_jsonl_tail(path: Path) -> None:
    """Drop only an incomplete final JSONL line left by an interrupted append."""
    if not path.is_file() or path.stat().st_size == 0:
        return
    with path.open("r+b") as handle:
        handle.seek(-1, os.SEEK_END)
        if handle.read(1) == b"\n":
            return
        position = path.stat().st_size
        chunk_size = 64 * 1024
        truncate_to = 0
        while position > 0:
            start = max(0, position - chunk_size)
            handle.seek(start)
            chunk = handle.read(position - start)
            offset = chunk.rfind(b"\n")
            if offset >= 0:
                truncate_to = start + offset + 1
                break
            position = start
        handle.truncate(truncate_to)


def _append_jsonl_rows(path: Path, rows: Iterable[dict[str, Any]], *, durable: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        if durable:
            os.fsync(handle.fileno())


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            count += 1
    return count


def load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("PyYAML is required in the WSL environment") from exc
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def paths(config: PipelineConfig) -> dict[str, Path]:
    root = config.root.resolve()
    grad = root / "Graduation-Project"
    contract = grad / "Ablation_V2" / "Devign" / "Contract"
    full = grad / "Ablation_V2" / "Devign" / "Ablations" / "Full-cai-tien"
    if config.split == "validation":
        target_dir = grad / "GRACE_ABLATION_BENCHMARK" / "[src]" / "input" / "devign_validation_full_validation"
        run_name = "devign_validation_reextracted"
    elif config.split == "test":
        target_dir = grad / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "01_target_manifest" / "output" / "v3_devign_test_full"
        run_name = "devign_test_reextracted"
    else:
        raise ValueError("This full notebook supports only validation or frozen test")
    return {
        "grad": grad,
        "contract": contract,
        "shared_contract": grad / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml",
        "targets": target_dir / "targets.jsonl",
        "labels": target_dir / "sealed_labels.jsonl",
        "cpg": grad / "Ablation_V2" / "Devign" / "Code-CPG" / run_name / "graphs.jsonl",
        "graphverb": grad / "Ablation_V2" / "Devign" / "Code-GraphVerb" / run_name / "graphverb.jsonl",
        "prompt_template": contract / "prompt_template.txt",
        "gepa_instruction": grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / config.dataset / "optimized_instruction.txt",
        "gepa_manifest": grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / config.dataset / "optimization_manifest.json",
        "test_manifest": grad / "Ablation_V2" / "Devign" / "Contract" / "devign_test_manifest.json",
        "output": full / config.split,
    }


def load_contract(config: PipelineConfig, p: dict[str, Path]) -> tuple[dict[str, Any], dict[str, Any]]:
    evaluation = load_yaml(p["shared_contract"])
    ablation = load_yaml(p["contract"] / "devign_ablation_contract.yaml")
    if evaluation.get("contract_version") != "evaluation_contract_v2":
        raise ValueError("Unsupported shared evaluation contract")
    if ablation.get("dataset") != config.dataset or ablation.get("join_key") != ["record_id", "code_sha256"]:
        raise ValueError("Devign ablation contract does not match this pipeline")
    # The shared evaluation contract is the single source of truth for the
    # Vertex model. Do not duplicate a fragile model identifier here.
    model = evaluation.get("backbone_llm", {}).get("model")
    provider = evaluation.get("backbone_llm", {}).get("provider")
    if not isinstance(model, str) or not model.startswith("publishers/") or provider != "Vertex AI":
        raise ValueError("Shared contract must pin a Vertex publisher model")
    return evaluation, ablation


def validate_target_rows(rows: list[dict[str, Any]], config: PipelineConfig) -> None:
    required = {"record_id", "code", "code_sha256"}
    ids = [row.get("record_id") for row in rows]
    if len(ids) != len(set(ids)) or any(not item for item in ids):
        raise ValueError("Targets have duplicate or missing record_id")
    for row in rows:
        if not required.issubset(row):
            raise ValueError(f"Target is missing fields: {required - row.keys()}")
        if "sealed_label" in row or "label" in row:
            raise ValueError("Sealed target label reached the public target stage")
        if sha256_text(str(row["code"])) != row["code_sha256"]:
            raise ValueError(f"Target code hash mismatch: {row['record_id']}")
        if row.get("split") not in {None, config.split}:
            raise ValueError(f"Target split mismatch: {row['record_id']}")


def validate_fixed_test_manifest(config: PipelineConfig, p: dict[str, Path], target_count: int) -> dict[str, Any] | None:
    if config.split != "test":
        return None
    frozen = json.loads(p["test_manifest"].read_text(encoding="utf-8"))
    if frozen.get("manifest_version") != "devign_test_fixed_v1" or frozen.get("target_count") != target_count:
        raise ValueError("The test manifest does not match the expected frozen Devign cohort")
    if sha256_file(p["targets"]) != frozen["target_ids_and_code_sha256"]:
        raise ValueError("Devign test targets hash differs from the fixed Contract manifest")
    if sha256_file(p["labels"]) != frozen["sealed_labels_sha256"]:
        raise ValueError("Devign test sealed-label hash differs from the fixed Contract manifest")
    return frozen


def load_contract_train_rows(config: PipelineConfig, evaluation: dict[str, Any]) -> list[dict[str, Any]]:
    """Download and load the contract-pinned public HF train split."""
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError("pyarrow is required to load the contract-pinned train pool") from exc
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise RuntimeError("huggingface_hub is required to download the contract-pinned train pool") from exc
    manifest_path = (Path(config.root) / "Graduation-Project" / "Grace-with-filters-v2" / "[CONTRACT]" / "datasets" / "dataset_manifest.json").resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matches = [item for item in manifest["files"] if item["dataset"] == config.dataset and item["split"] == "train"]
    if len(matches) != 1:
        raise ValueError(f"Expected one contract train file, got {matches}")
    dataset_spec = evaluation["dataset_split"][config.dataset]
    dataset_version = dataset_spec["dataset_version"]
    if "@" not in dataset_version:
        raise ValueError(f"Dataset contract must pin a Hugging Face revision: {dataset_version}")
    repo_id, revision = dataset_version.rsplit("@", 1)
    relative_path = matches[0]["path"].replace("\\", "/")
    marker = "/data/"
    if marker not in relative_path:
        raise ValueError(f"Expected a HF parquet path under data/: {relative_path}")
    filename = "data/" + relative_path.split(marker, 1)[1]
    parquet_path = Path(hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        repo_type="dataset",
        revision=revision,
        token=os.environ.get("HF_TOKEN") or None,
    ))
    actual_sha256 = sha256_file(parquet_path)
    if actual_sha256 != matches[0]["sha256"]:
        raise ValueError(
            f"Downloaded {repo_id}@{revision}/{filename} failed contract SHA-256: "
            f"expected {matches[0]['sha256']}, got {actual_sha256}"
        )
    schema_path = (Path(config.root) / "Graduation-Project" / "Grace-with-filters-v2" / "[CONTRACT]" / "datasets" / "canonical_schema.yaml").resolve()
    schema = load_yaml(schema_path)
    adapter = schema["adapters"][config.dataset]
    rows: list[dict[str, Any]] = []
    for raw_batch in pq.ParquetFile(parquet_path).iter_batches(batch_size=128):
        for raw in raw_batch.to_pylist():
            code = str(raw[adapter["code"]])
            label = int(raw[adapter["label"]])
            source_id = str(raw[adapter["source_id"]])
            rows.append({
                "record_id": f"{config.dataset}:train:{source_id}",
                "dataset": config.dataset,
                "split": "train",
                "code": code,
                "code_sha256": sha256_text(code),
                "sealed_label": label,
            })
    if not rows:
        raise ValueError("Contract train pool is empty")
    return rows


TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
GUARD_RE = re.compile(r"\b(?:if|while|for)\s*\(([^\n{}]+)\)")
RETRIEVAL_SCHEMA_VERSION = "full_cai_tien_retrieval_v2"


def features(code: str) -> dict[str, set[str]]:
    return {
        "tokens": {item.lower() for item in TOKEN_RE.findall(code)},
        "calls": {item.lower() for item in CALL_RE.findall(code)},
        "guards": {" ".join(item.split()).lower() for item in GUARD_RE.findall(code)},
    }


def jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return 0.0 if not union else len(left & right) / len(union)


def retrieve_one(target: dict[str, Any], train_features: list[tuple[dict[str, Any], dict[str, set[str]]]]) -> dict[str, Any]:
    target_features = features(target["code"])
    ranked: list[tuple[float, dict[str, Any], dict[str, float], dict[str, set[str]]]] = []
    for demo, demo_features in train_features:
        if demo["code_sha256"] == target["code_sha256"]:
            continue
        signals = {
            "code": jaccard(target_features["tokens"], demo_features["tokens"]),
            "call": jaccard(target_features["calls"], demo_features["calls"]),
            "guard": jaccard(target_features["guards"], demo_features["guards"]),
        }
        score = 0.55 * signals["code"] + 0.30 * signals["call"] + 0.15 * signals["guard"]
        ranked.append((score, demo, signals, demo_features))
    # Only the top-50 label-blind candidates need a total ordering.  Avoid
    # sorting every train record for every target; nsmallest preserves the
    # identical (score desc, record_id asc) selection rule at lower cost.
    initial = heapq.nsmallest(50, ranked, key=lambda item: (-item[0], item[1]["record_id"]))
    selected: list[tuple[float, dict[str, Any], dict[str, float], dict[str, set[str]]]] = []
    fallback: list[dict[str, int | str]] = []
    for label in (1, 0):
        candidates = [item for item in initial if int(item[1]["sealed_label"]) == label]
        if len(candidates) < 2:
            # The fixed top-50 pool is label-blind.  It can be class-skewed for
            # an individual target, so use the ranked candidates of that class
            # while retaining the same tri-signal score and MMR rule.  This is
            # the documented C2 fallback; it does not inspect target labels.
            fallback.append({"label": label, "reason": "initial_pool_lacks_class", "available": len(candidates)})
            candidates = [item for item in ranked if int(item[1]["sealed_label"]) == label]
        if len(candidates) < 2:
            raise ValueError(f"Train pool lacks two examples of label {label} for {target['record_id']}")
        while len([item for item in selected if int(item[1]["sealed_label"]) == label]) < 2:
            chosen = [item for item in selected if int(item[1]["sealed_label"]) == label]
            def mmr(item: tuple[float, dict[str, Any], dict[str, float], dict[str, set[str]]]) -> float:
                diversity = 0.0 if not chosen else max(jaccard(item[3]["tokens"], other[3]["tokens"]) for other in chosen)
                return 0.6 * item[0] - 0.4 * diversity
            best = max(candidates, key=lambda item: (mmr(item), item[1]["record_id"]))
            selected.append(best)
            candidates.remove(best)
    demos = [
        {"record_id": item[1]["record_id"], "label": int(item[1]["sealed_label"]), "code": item[1]["code"], "score": round(item[0], 8), "signals": item[2]}
        for item in selected
    ]
    return {
        "record_id": target["record_id"],
        "retrieval_schema_version": RETRIEVAL_SCHEMA_VERSION,
        "dataset": target.get("dataset", "devign"),
        "split": target.get("split", "validation"),
        "code": target["code"],
        "code_sha256": target["code_sha256"],
        "retrieval_method": "contract_tri_signal_jaccard_mmr",
        "candidate_pool_size": 50,
        "per_class": 2,
        "initial_candidate_ids": [item[1]["record_id"] for item in initial],
        "retrieval_fallback": fallback,
        "selected_demos": demos,
    }


def retrieval_artifact_complete(path: Path, targets: list[dict[str, Any]]) -> bool:
    if not path.is_file():
        return False
    expected = {target["record_id"]: target["code_sha256"] for target in targets}
    found: set[str] = set()
    try:
        for row in iter_jsonl(path):
            record_id = row.get("record_id")
            if (row.get("retrieval_schema_version") != RETRIEVAL_SCHEMA_VERSION
                    or row.get("code_sha256") != expected.get(record_id)
                    or record_id in found):
                return False
            found.add(record_id)
    except (ValueError, OSError):
        return False
    return found == set(expected)


def run_retrieval(config: PipelineConfig, targets: list[dict[str, Any]], train: list[dict[str, Any]], output: Path) -> Path:
    path = output / "retrievals.jsonl"
    checkpoint = output / "retrievals.checkpoint.v2.jsonl"
    output.mkdir(parents=True, exist_ok=True)
    target_hashes = {target["record_id"]: target["code_sha256"] for target in targets}
    if not checkpoint.exists():
        legacy_ids: set[str] = set()
        migrated_count = 0
        with checkpoint.open("a", encoding="utf-8", newline="\n") as destination:
            for legacy in (output / "retrievals.checkpoint.jsonl", path):
                if not legacy.is_file():
                    continue
                for row in iter_jsonl(legacy):
                    record_id = row.get("record_id")
                    if (record_id not in legacy_ids
                            and row.get("retrieval_schema_version") == RETRIEVAL_SCHEMA_VERSION
                            and row.get("code_sha256") == target_hashes.get(record_id)):
                        destination.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                        legacy_ids.add(record_id)
                        migrated_count += 1
            destination.flush()
            if migrated_count:
                os.fsync(destination.fileno())
        if migrated_count:
            print(f"retrieval checkpoint: reused {migrated_count} matching previous rows", flush=True)
    _repair_jsonl_tail(checkpoint)
    reusable_ids: set[str] = set()
    if checkpoint.is_file():
        for row in iter_jsonl(checkpoint):
            record_id = row.get("record_id")
            if (row.get("retrieval_schema_version") == RETRIEVAL_SCHEMA_VERSION
                    and row.get("code_sha256") == target_hashes.get(record_id)):
                reusable_ids.add(record_id)
    pending = [target for target in targets if target["record_id"] not in reusable_ids]
    checkpoint_every = max(1, int(config.retrieval_checkpoint_every))
    train_features = [(row, features(row["code"])) for row in train] if pending else []
    if pending and not train_features:
        raise RuntimeError(f"Retrieval has {len(pending)} pending targets but no training examples were loaded")
    with ThreadPoolExecutor(max_workers=max(1, config.workers)) as executor:
        for start in range(0, len(pending), checkpoint_every):
            batch_targets = pending[start:start + checkpoint_every]
            batch_rows = list(executor.map(lambda target: retrieve_one(target, train_features), batch_targets))
            _append_jsonl_rows(checkpoint, batch_rows, durable=True)
            print(f"retrieval checkpoint: {min(start + len(batch_rows), len(pending))}/{len(pending)} new; batch={len(batch_rows)}", flush=True)
    checkpoint_offsets: dict[str, int] = {}
    with checkpoint.open("rb") as source:
        while True:
            offset = source.tell()
            line = source.readline()
            if not line:
                break
            row = json.loads(line)
            record_id = row.get("record_id")
            if (row.get("retrieval_schema_version") == RETRIEVAL_SCHEMA_VERSION
                    and row.get("code_sha256") == target_hashes.get(record_id)):
                checkpoint_offsets[record_id] = offset
    final_ids = set(checkpoint_offsets)
    expected_ids = set(target_hashes)
    if final_ids != expected_ids:
        raise RuntimeError(f"Retrieval checkpoint coverage mismatch: {len(final_ids)}/{len(expected_ids)}")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=output, delete=False) as temporary:
        temp_path = Path(temporary.name)
        with checkpoint.open("rb") as source:
            for target in targets:
                source.seek(checkpoint_offsets[target["record_id"]])
                row = json.loads(source.readline())
                temporary.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temp_path, path)
    train_count = len(train)
    old_manifest = output / "retrieval_manifest.json"
    if not train_count and old_manifest.is_file():
        try:
            train_count = int(json.loads(old_manifest.read_text(encoding="utf-8")).get("train_count", 0))
        except (ValueError, OSError, TypeError):
            train_count = 0
    write_json(old_manifest, {
        "count": len(targets), "method": "contract_tri_signal_jaccard_mmr", "candidate_pool_size": 50,
        "per_class": 2, "mmr_relevance_weight": 0.6, "mmr_diversity_weight": 0.4,
        "train_count": train_count, "workers": config.workers,
        "checkpoint_every": checkpoint_every, "checkpoint_mode": "append-and-fsync-every-batch",
        "retrieval_schema_version": RETRIEVAL_SCHEMA_VERSION,
        "fallback_policy": "If label-blind top-50 lacks a class, select that class from its full tri-signal ranking.",
    })
    return path


def audit_graphs(targets: list[dict[str, Any]], cpg_path: Path, graphverb_path: Path, output: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    cpg_iter, graphverb_iter = iter(iter_jsonl(cpg_path)), iter(iter_jsonl(graphverb_path))
    graphverb_rows: dict[str, dict[str, Any]] = {}
    missing_cpg, missing_graphverb, mismatches = [], [], []
    status_counts = Counter()
    graph_available, graph_unavailable = [], []
    graphverb_invalid = []
    real_graphverb = 0
    minimum_graph_coverage = 0.95
    for target in targets:
        record_id = target["record_id"]
        cpg = next(cpg_iter, None)
        graphverb = next(graphverb_iter, None)
        if cpg is None or cpg.get("record_id") != record_id:
            missing_cpg.append(record_id)
            continue
        if graphverb is None or graphverb.get("record_id") != record_id:
            missing_graphverb.append(record_id)
            continue
        graphverb_rows[record_id] = graphverb
        if cpg.get("code_sha256") != target["code_sha256"] or graphverb.get("code_sha256") != target["code_sha256"]:
            mismatches.append(record_id)
        status = cpg.get("graph_status", "missing")
        status_counts[status] += 1
        has_graph = cpg.get("node_count", 0) > 0 and cpg.get("edge_count", 0) > 0
        if has_graph:
            graph_available.append(record_id)
            if graphverb.get("graph_status") == "joern_exported" and graphverb.get("slice_node_count", 0) > 0:
                real_graphverb += 1
            else:
                graphverb_invalid.append(record_id)
        else:
            graph_unavailable.append(record_id)
            # Empty PDG is a documented Joern outcome for incomplete Devign snippets.
            # It remains in the fixed test cohort with an explicit fallback GraphVerb.
            if not str(graphverb.get("graphverb", "")).strip():
                graphverb_invalid.append(record_id)
    graph_coverage = len(graph_available) / len(targets) if targets else 0.0
    extra_cpg, extra_graphverb = next(cpg_iter, None), next(graphverb_iter, None)
    audit = {
        "target_count": len(targets), "cpg_count": len(targets) - len(missing_cpg), "graphverb_count": len(graphverb_rows),
        "extra_cpg_rows": extra_cpg is not None, "extra_graphverb_rows": extra_graphverb is not None,
        "missing_cpg": len(missing_cpg), "missing_graphverb": len(missing_graphverb),
        "code_hash_mismatches": len(mismatches), "status_counts": dict(status_counts),
        "graph_available_count": len(graph_available), "graph_unavailable_count": len(graph_unavailable),
        "graph_coverage": graph_coverage, "graph_coverage_percent": round(graph_coverage * 100, 2),
        "real_graphverb_count": real_graphverb, "graphverb_fallback_count": len(graph_unavailable),
        "minimum_graph_coverage_for_claim": minimum_graph_coverage,
        "graph_claim_scope": "Only graph_available records; all canonical test records remain in prediction/evaluation.",
        "graph_slice_method": "reverse_reachable_sink_slice_v2; heuristic graph traversal, not semantic DDG/CDG",
    }
    write_json(output / "graph_audit.json", audit)
    if (missing_cpg or missing_graphverb or extra_cpg is not None or extra_graphverb is not None or mismatches or graphverb_invalid
            or graph_coverage < minimum_graph_coverage or real_graphverb != len(graph_available)):
        raise RuntimeError(f"Graph contract is not ready: {json.dumps(audit, ensure_ascii=False)}")
    # CPG rows can be very large; downstream prompt construction streams CPG
    # only for the arms that need it. Retain only the smaller GraphVerb records.
    return {}, graphverb_rows


SECURITY_COT = """Reason internally in this order: identify source and sink operations; trace the data flow between them; inspect guards, bounds, validation, and error paths; then compare the labeled reference examples. Do not reveal the reasoning."""


def fit_prompt(template: str, target_code: str, graph_context: str, demos: list[dict[str, Any]], instruction: str, policy: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    old_instruction = "Determine whether the target function contains a software vulnerability.\nUse the target code, graph context, and labeled reference examples as evidence."
    if old_instruction not in template:
        raise ValueError("Contract prompt template changed; expected instruction anchor is missing")
    template = template.replace(old_instruction, instruction)
    target_cap = int(policy["target_code_max_chars"])
    demo_cap = int(policy["standard_demo_max_chars"])
    target = target_code[:target_cap]
    graph = graph_context
    demo_texts = [("Vulnerable" if int(demo["label"]) == 1 else "Non-vulnerable", demo["code"][:demo_cap]) for demo in demos]
    def render(t: str, g: str, ds: list[tuple[str, str]]) -> str:
        demonstration_text = "\n\n".join(f"{label} example:\n{code}" for label, code in ds)
        return template.replace("{target_code}", t).replace("{graph_context}", g).replace("{demonstrations}", demonstration_text)
    prompt = render(target, graph, demo_texts)
    while len(prompt) > int(policy["context_limit"]) and any(code for _, code in demo_texts):
        index = max(range(len(demo_texts)), key=lambda i: len(demo_texts[i][1]))
        label, code = demo_texts[index]
        reduction = min(len(code), max(1, len(prompt) - int(policy["context_limit"])))
        demo_texts[index] = (label, code[: len(code) - reduction])
        prompt = render(target, graph, demo_texts)
    if len(prompt) > int(policy["context_limit"]):
        reduction = min(len(graph), max(0, len(prompt) - int(policy["context_limit"])))
        graph = graph[: len(graph) - reduction]
        prompt = render(target, graph, demo_texts)
    if len(prompt) > int(policy["context_limit"]):
        reduction = min(len(target), max(0, len(prompt) - int(policy["context_limit"])))
        target = target[: len(target) - reduction]
        prompt = render(target, graph, demo_texts)
    if len(prompt) > int(policy["context_limit"]):
        raise ValueError(f"Prompt exceeds contract context limit: {len(prompt)}")
    return prompt, {
        "context_limit": int(policy["context_limit"]), "prompt_chars": len(prompt),
        "target_chars_used": len(target), "graph_chars_used": len(graph),
        "demo_chars_used": [len(code) for _, code in demo_texts],
    }


def run_prompts(config: PipelineConfig, targets: list[dict[str, Any]], retrieval_path: Path, graphverb_rows: dict[str, dict[str, Any]], p: dict[str, Path], evaluation: dict[str, Any], output: Path) -> Path:
    template = p["prompt_template"].read_text(encoding="utf-8")
    instruction = p["gepa_instruction"].read_text(encoding="utf-8").strip()
    gepa_manifest = json.loads(p["gepa_manifest"].read_text(encoding="utf-8"))
    actual_gepa_hash = sha256_file(p["gepa_instruction"])
    if gepa_manifest.get("optimized_instruction_sha256") != actual_gepa_hash or gepa_manifest.get("test_used_for_optimization") is not False:
        raise ValueError("GEPA artifact failed provenance checks")
    policy = evaluation["prompt_context_policy"]["truncation_policy"] | {"context_limit": evaluation["prompt_context_policy"]["context_limit"]}
    retrieval_rows = iter(iter_jsonl(retrieval_path))
    path = output / "prompts.jsonl"
    def prompt_rows():
        for target in targets:
            row = next(retrieval_rows, None)
            if row is None or row.get("record_id") != target["record_id"]:
                raise ValueError(f"Retrieval record order/ID mismatch for {target['record_id']}")
            graph_row = graphverb_rows[target["record_id"]]
            graph = graph_row["graphverb"]
            prompt, truncation = fit_prompt(template, target["code"], graph, row["selected_demos"], SECURITY_COT + "\n\n" + instruction, policy)
            yield {
                "record_id": target["record_id"], "dataset": config.dataset, "split": config.split,
                "code_sha256": target["code_sha256"], "prompt": prompt, "prompt_sha256": sha256_text(prompt),
                "selected_demos": row["selected_demos"],
                "graph_status": graph_row.get("graph_status", "unknown"),
                "graph_view": "verbalized_slice", "graph_slice_method": "reverse_reachable_sink_slice_v2",
                "retrieval_method": row["retrieval_method"], "gepa_instruction_sha256": actual_gepa_hash,
                "security_cot": True, "prompt_truncation": truncation,
            }
    prompt_count = write_jsonl(path, prompt_rows())
    write_json(output / "prompt_manifest.json", {
        "count": prompt_count, "template_sha256": sha256_file(p["prompt_template"]), "gepa_instruction_sha256": actual_gepa_hash,
        "security_cot": True, "graph_view": "verbalized_slice", "retrieval": "tri_signal_jaccard_mmr_per_class_2",
        "context_limit": evaluation["prompt_context_policy"]["context_limit"],
    })
    return path


def run_inference(config: PipelineConfig, prompts_path: Path, evaluation: dict[str, Any], output: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    settings = load_fpt_settings()
    if settings is not None:
        genai, types = fpt_sdk(settings)
        project, location = None, None
    else:
        project = os.environ.get("VERTEX_PROJECT")
        location = os.environ.get("VERTEX_LOCATION")
        if not project or not location:
            raise RuntimeError("Set VERTEX_PROJECT and VERTEX_LOCATION before running inference")
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise RuntimeError("google-genai is required for Vertex inference") from exc
    identity = fpt_identity(settings) if settings is not None else evaluation["backbone_llm"]
    model = identity["model"]

    def same_provider(row):
        if settings is None:
            return row.get("provider") != "FPT AI Factory"
        return (row.get("model") == model and row.get("provider") == identity["provider"]
                and row.get("temperature") == inf["temperature"] and row.get("seed") == inf["seed"]
                and row.get("max_tokens") == inf["max_tokens"]
                and row.get("base_url") == identity["base_url"])

    inf = evaluation["inference_config"]
    generation = types.GenerateContentConfig(temperature=float(inf["temperature"]), seed=int(inf["seed"]), max_output_tokens=int(inf["max_tokens"]))
    response_path = output / "raw_responses.jsonl"
    checkpoint = output / "raw_responses.checkpoint.v2.jsonl"
    legacy_sources = [output / "raw_responses.checkpoint.jsonl", response_path]
    expected_hashes: dict[str, str] = {}
    for prompt in iter_jsonl(prompts_path):
        if prompt["record_id"] in expected_hashes:
            raise ValueError(f"Duplicate prompt record_id: {prompt['record_id']}")
        expected_hashes[prompt["record_id"]] = prompt["prompt_sha256"]
    if not expected_hashes:
        raise ValueError("Prompt artifact is empty")
    _repair_jsonl_tail(checkpoint)
    checkpointed: dict[str, str] = {}
    if checkpoint.is_file():
        for row in iter_jsonl(checkpoint):
            record_id = row.get("record_id")
            if row.get("prompt_sha256") == expected_hashes.get(record_id) and same_provider(row):
                checkpointed[record_id] = row["prompt_sha256"]
    migrated_count = 0
    with checkpoint.open("a", encoding="utf-8", newline="\n") as destination:
        for source in legacy_sources:
            if not source.is_file() or source == checkpoint:
                continue
            for row in iter_jsonl(source):
                record_id = row.get("record_id")
                if (row.get("prompt_sha256") == expected_hashes.get(record_id)
                        and record_id not in checkpointed and same_provider(row)):
                    destination.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                    checkpointed[record_id] = row["prompt_sha256"]
                    migrated_count += 1
        destination.flush()
        if migrated_count:
            os.fsync(destination.fileno())
    if migrated_count:
        print(f"inference checkpoint: reused {migrated_count} matching prior responses", flush=True)
    gc.collect()
    attempts_match = re.search(r"max_attempts=(\d+)", str(inf["retry_policy"]))
    delay_match = re.search(r"exponential_backoff=(\d+)s\.\.(\d+)s", str(inf["retry_policy"]))
    if not attempts_match or not delay_match:
        raise ValueError("Unsupported retry policy in contract")
    max_attempts, initial_delay, max_delay = int(attempts_match.group(1)), int(delay_match.group(1)), int(delay_match.group(2))
    worker_state = threading.local()
    def infer_one(prompt: dict[str, Any]) -> dict[str, Any]:
        client = getattr(worker_state, "client", None)
        if client is None:
            client = genai.Client(vertexai=True, project=project, location=location)
            worker_state.client = client
        raw, error, attempts = "", None, 0
        for attempt in range(1, max_attempts + 1):
            attempts = attempt
            try:
                raw = client.models.generate_content(model=model, contents=prompt["prompt"], config=generation).text or ""
                error = None
                break
            except Exception as exc:
                error = repr(exc)
                if attempt < max_attempts:
                    time.sleep(min(max_delay, initial_delay * (2 ** (attempt - 1))))
        return {**prompt, "raw_response": raw, "request_status": "ok" if error is None else "invalid_exhausted",
                "request_error": error, "attempts": attempts, "model": model,
                "provider": identity["provider"], **(identity if settings is not None else {}), "temperature": inf["temperature"],
                "seed": inf["seed"], "max_tokens": inf["max_tokens"]}

    worker_count = max(1, int(config.inference_workers))
    max_in_flight = max(worker_count, worker_count * 2)
    prompts_iter = iter(iter_jsonl(prompts_path))
    submitted = len(checkpointed)
    completed = 0
    futures: dict[Any, dict[str, Any]] = {}
    try:
        import fcntl
    except ImportError as exc:
        raise RuntimeError("Vertex inference requires WSL/Linux for cross-kernel resource locking") from exc
    lock_path = Path(tempfile.gettempdir()) / "grace_vertex_inference.lock"
    with lock_path.open("a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            exhausted = False
            while futures or not exhausted:
                while not exhausted and len(futures) < max_in_flight:
                    try:
                        prompt = next(prompts_iter)
                    except StopIteration:
                        exhausted = True
                        break
                    if checkpointed.get(prompt["record_id"]) == prompt["prompt_sha256"]:
                        continue
                    futures[executor.submit(infer_one, prompt)] = prompt
                    submitted += 1
                if not futures:
                    continue
                done, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in done:
                    prompt = futures.pop(future)
                    row = future.result()
                    # Each finished target is durable before another completion is handled.
                    _append_jsonl_rows(checkpoint, [row], durable=True)
                    checkpointed[prompt["record_id"]] = prompt["prompt_sha256"]
                    completed += 1
                    if completed % 10 == 0 or len(checkpointed) == len(expected_hashes):
                        print(f"inference completed/checkpointed: {len(checkpointed)}/{len(expected_hashes)}; newly completed={completed}", flush=True)
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    # Keep only the latest checkpoint line for the current prompt hash, then
    # atomically publish the complete response artifact.
    latest_line: dict[str, int] = {}
    for line_index, row in enumerate(iter_jsonl(checkpoint)):
        record_id = row.get("record_id")
        if row.get("prompt_sha256") == expected_hashes.get(record_id) and same_provider(row):
            latest_line[record_id] = line_index
    if set(latest_line) != set(expected_hashes):
        raise RuntimeError(f"Inference checkpoint coverage mismatch: {len(latest_line)}/{len(expected_hashes)}")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=output, delete=False) as temporary:
        temp_path = Path(temporary.name)
        for line_index, row in enumerate(iter_jsonl(checkpoint)):
            if latest_line.get(row.get("record_id")) == line_index:
                temporary.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temp_path, response_path)
    return response_path


def parse_prediction(raw: str) -> int | None:
    lines = [line.strip() for line in str(raw).splitlines() if line.strip()]
    if not lines or lines[-1] not in {"0", "1"}:
        return None
    return int(lines[-1])


def ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def evaluate(response_path: Path, labels_path: Path, output: Path) -> dict[str, Any]:
    labels = {row["record_id"]: int(row["sealed_label"]) for row in read_jsonl(labels_path)}
    responses = read_jsonl(response_path)
    predictions: list[dict[str, Any]] = []
    valid = []
    invalid = 0
    for row in responses:
        if row["record_id"] not in labels:
            raise ValueError(f"Response has no sealed label: {row['record_id']}")
        prediction = parse_prediction(row.get("raw_response", ""))
        item = {"record_id": row["record_id"], "sealed_label": labels[row["record_id"]], "prediction": prediction, "raw_response": row.get("raw_response", ""), "request_status": row.get("request_status")}
        predictions.append(item)
        if prediction is None:
            invalid += 1
        else:
            valid.append(item)
    def score(items):
        tp = sum(item["prediction"] == 1 and item["sealed_label"] == 1 for item in items)
        tn = sum(item["prediction"] == 0 and item["sealed_label"] == 0 for item in items)
        fp = sum(item["prediction"] == 1 and item["sealed_label"] == 0 for item in items)
        fn = sum(item["prediction"] == 0 and item["sealed_label"] == 1 for item in items)
        recall = ratio(tp, tp + fn)
        specificity = ratio(tn, tn + fp)
        denominator = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
        # Undefined precision/F1/MCC are zero for a nonempty population;
        # an empty population has no metrics. Missing-class recall/BA stay null.
        return {
            "n": len(items),
            "confusion_matrix": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
            "accuracy_valid": ratio(tp + tn, len(items)),
            "precision": (ratio(tp, tp + fp) if tp + fp else (0.0 if items else None)),
            "recall": recall,
            "f1": (ratio(2 * tp, 2 * tp + fp + fn) if 2 * tp + fp + fn else (0.0 if items else None)),
            "balanced_accuracy": None if recall is None or specificity is None else (recall + specificity) / 2,
            "mcc": (tp * tn - fp * fn) / denominator if denominator else (0.0 if items else None),
            "predicted_vulnerable_rate_valid": ratio(tp + fp, len(items)),
        }

    observed = score(valid)
    baselines = {
        "always_vulnerable": score([{**item, "prediction": 1} for item in valid]),
        "always_non_vulnerable": score([{**item, "prediction": 0} for item in valid]),
    }
    comparison_keys = ("accuracy_valid", "precision", "recall", "f1", "mcc", "balanced_accuracy")
    metrics = {
        **observed,
        "n_responses": len(responses), "n_valid": len(valid), "n_invalid": invalid,
        "invalid_rate": ratio(invalid, len(responses)),
        "metric_population": "valid_predictions_only",
        "coverage": ratio(len(valid), len(responses)),
        "undefined_metric_policy": "nonempty: undefined precision/F1/MCC=0; missing-class recall/balanced_accuracy=null; empty: all metrics=null",
        **baselines,
        "delta_vs_trivial_baselines": {
            name: {key: None if observed[key] is None or baseline[key] is None else observed[key] - baseline[key]
                   for key in comparison_keys}
            for name, baseline in baselines.items()
        },
    }
    write_jsonl(output / "predictions.jsonl", predictions)
    write_json(output / "evaluation.json", metrics)
    return metrics


def run_preparation(config: PipelineConfig) -> dict[str, Any]:
    """Run contract checks, graph audit, retrieval and prompt construction only."""
    p = paths(config)
    evaluation, ablation = load_contract(config, p)
    for key in ("targets", "labels", "cpg", "graphverb", "prompt_template", "gepa_instruction", "gepa_manifest"):
        if not p[key].is_file():
            raise FileNotFoundError(f"Missing required contract artifact: {p[key]}")
    if config.split == "test" and os.environ.get("ALLOW_TEST_AFTER_FREEZE") != "1":
        raise RuntimeError("Test is confirmatory only; set ALLOW_TEST_AFTER_FREEZE=1 after freezing the ablation configuration")
    targets = read_jsonl(p["targets"])
    if config.max_targets is not None:
        targets = targets[: config.max_targets]
    validate_target_rows(targets, config)
    frozen_test_manifest = validate_fixed_test_manifest(config, p, len(targets))
    labels = read_jsonl(p["labels"])
    label_ids = {row["record_id"] for row in labels}
    if not {row["record_id"] for row in targets}.issubset(label_ids):
        raise ValueError("Target and sealed-label IDs are not aligned")
    output = p["output"]
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "contract_audit.json", {
        "dataset": config.dataset, "split": config.split, "target_count": len(targets),
        "contract_path": str(p["shared_contract"]), "contract_sha256": sha256_file(p["shared_contract"]),
        "ablation_contract_path": str(p["contract"] / "devign_ablation_contract.yaml"),
        "ablation_contract_sha256": sha256_file(p["contract"] / "devign_ablation_contract.yaml"),
        "target_labels_sealed": True,
        "fixed_test_manifest": frozen_test_manifest,
    })
    graph_rows, graphverb_rows = audit_graphs(targets, p["cpg"], p["graphverb"], output)
    del graph_rows
    retrieval_dir = output / "retrieval"
    retrieval_path = retrieval_dir / "retrievals.jsonl"
    train = [] if retrieval_artifact_complete(retrieval_path, targets) else load_contract_train_rows(config, evaluation)
    retrieval_path = run_retrieval(config, targets, train, retrieval_dir)
    del train
    gc.collect()
    prompt_path = run_prompts(config, targets, retrieval_path, graphverb_rows, p, evaluation, output / "prompts")
    target_count = len(targets)
    del graphverb_rows, targets, labels, label_ids
    gc.collect()
    manifest = {
        "pipeline": "GRACE_full_cai_tien_devign",
        "status": "prepared_before_inference",
        "dataset": config.dataset, "split": config.split, "target_count": target_count,
        "improvements": {
            "C1": "contract tri-signal retrieval: token/call/guard Jaccard 0.55/0.30/0.15",
            "C2": "class-stratified demonstrations: two vulnerable and two non-vulnerable references",
            "C3": f"GEPA optimized instruction; artifact_sha256={sha256_file(p['gepa_instruction'])}",
            "C4": "MCC and balanced accuracy in strict evaluator",
            "C5": "GraphVerb from admissible parsed Joern CPG",
            "C6": "reverse reachable sink slice; heuristic graph traversal, not semantic DDG/CDG",
            "C7": "security CoT ordering hidden from model output",
            "C8": "MMR 0.6 relevance - 0.4 diversity, per class 2, pool 50",
        },
        "artifacts": {
            "targets": str(p["targets"]), "cpg": str(p["cpg"]), "graphverb": str(p["graphverb"]),
            "retrievals": str(retrieval_path), "prompts": str(prompt_path),
            "responses": None,
        },
        "evaluation": None,
        "config": asdict(config) | {"root": str(config.root)},
    }
    write_json(output / "full_cai_tien_manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


def run_inference_stage(config: PipelineConfig) -> Path:
    p = paths(config)
    evaluation, _ = load_contract(config, p)
    prompt_path = p["output"] / "prompts" / "prompts.jsonl"
    if not prompt_path.is_file():
        raise FileNotFoundError(f"Run the preparation/retrieval stage first: {prompt_path}")
    response_path = run_inference(config, prompt_path, evaluation, p["output"] / "inference")
    write_json(p["output"] / "inference_stage_manifest.json", {
        "status": "inference_complete", "response_path": str(response_path),
        "prompt_path": str(prompt_path), "workers": max(1, int(config.inference_workers)),
        "checkpoint_policy": "fsync after each completed target",
    })
    return response_path


def run_evaluation_stage(config: PipelineConfig) -> dict[str, Any]:
    p = paths(config)
    load_contract(config, p)
    response_path = p["output"] / "inference" / "raw_responses.jsonl"
    if not response_path.is_file():
        raise FileNotFoundError(f"Run the inference stage first: {response_path}")
    metrics = evaluate(response_path, p["labels"], p["output"] / "evaluation")
    write_json(p["output"] / "evaluation_stage_manifest.json", {
        "status": "complete", "response_path": str(response_path), "evaluation": metrics,
    })
    return metrics


def run_pipeline(config: PipelineConfig) -> dict[str, Any]:
    """Convenience wrapper; notebooks may invoke the three durable stages separately."""
    manifest = run_preparation(config)
    if config.run_inference:
        run_inference_stage(config)
        manifest["evaluation"] = run_evaluation_stage(config)
        manifest["status"] = "complete"
        manifest["artifacts"]["responses"] = str(paths(config)["output"] / "inference" / "raw_responses.jsonl")
        write_json(paths(config)["output"] / "full_cai_tien_manifest.json", manifest)
    return manifest
