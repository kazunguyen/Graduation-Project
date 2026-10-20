"""Contract-controlled full GRACE pipeline for the Reveal improvement arm.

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
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from fpt_provider import load_fpt_settings, fpt_identity, fpt_sdk


@dataclass(frozen=True)
class PipelineConfig:
    root: Path
    dataset: str = "reveal"
    split: str = "test"
    workers: int = 4
    inference_workers: int = 10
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
    contract = grad / "Ablation_V2" / "Reveal" / "Contract"
    full = grad / "Ablation_V2" / "Reveal" / "Ablations" / "Full-cai-tien"
    if config.split != "test" or config.dataset != "reveal":
        raise ValueError("This full Reveal notebook supports only the frozen test cohort")
    target_dir = grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "01_target_manifest" / "output" / "v5_reveal_test_full"
    run_name = "reveal_test_full"
    return {
        "grad": grad,
        "contract": contract,
        "shared_contract": grad / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml",
        "targets": target_dir / "targets.jsonl",
        "labels": target_dir / "sealed_labels.jsonl",
        "cpg": grad / "Ablation_V2" / "Reveal" / "Code-CPG" / run_name / "graphs.jsonl",
        "graphverb": grad / "Ablation_V2" / "Reveal" / "Code-GraphVerb" / run_name / "graphverb.jsonl",
        "prompt_template": contract / "prompt_template.txt",
        "gepa_instruction": grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / config.dataset / "optimized_instruction.txt",
        "gepa_manifest": grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / config.dataset / "optimization_manifest.json",
        "test_manifest": contract / "reveal_test_manifest.json",
        "output": full / config.split,
    }


def load_contract(config: PipelineConfig, p: dict[str, Path]) -> tuple[dict[str, Any], dict[str, Any]]:
    evaluation = load_yaml(p["shared_contract"])
    ablation = load_yaml(p["contract"] / "reveal_ablation_contract.yaml")
    if evaluation.get("contract_version") != "evaluation_contract_v2":
        raise ValueError("Unsupported shared evaluation contract")
    if ablation.get("dataset") != config.dataset or ablation.get("join_key") != ["record_id", "code_sha256"]:
        raise ValueError("Reveal ablation contract does not match this pipeline")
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
    if frozen.get("manifest_version") != "reveal_test_fixed_v1" or frozen.get("target_count") != target_count:
        raise ValueError("The test manifest does not match the expected frozen Reveal cohort")
    if sha256_file(p["targets"]) != frozen["target_ids_and_code_sha256"]:
        raise ValueError("Reveal test targets hash differs from the fixed Contract manifest")
    if sha256_file(p["labels"]) != frozen["sealed_labels_sha256"]:
        raise ValueError("Reveal test sealed-label hash differs from the fixed Contract manifest")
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
    row_index = 0
    for raw_batch in pq.ParquetFile(parquet_path).iter_batches(batch_size=1024):
        for raw in raw_batch.to_pylist():
            code = str(raw[adapter["code"]])
            label = int(raw[adapter["label"]])
            source_id = str(raw[adapter["source_id"]])
            if config.dataset == "reveal":
                # ReVeal's source hash groups multiple function rows. Match the
                # canonical adapter's pinned parquet row index so every train
                # example has a stable, unique candidate ID.
                source_id = f"{source_id}#{row_index}"
            rows.append({
                "record_id": f"{config.dataset}:train:{source_id}",
                "dataset": config.dataset,
                "split": "train",
                "code": code,
                "code_sha256": sha256_text(code),
                "sealed_label": label,
            })
            row_index += 1
    if not rows:
        raise ValueError("Contract train pool is empty")
    return rows


TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
GUARD_RE = re.compile(r"\b(?:if|while|for)\s*\(([^\n{}]+)\)")
# v4 stores canonical unique record IDs. Older caches treated ReVeal's source
# hash as a row ID, even though the hash can identify multiple functions.
RETRIEVAL_SCHEMA_VERSION = "full_cai_tien_retrieval_v4_canonical_record_ids"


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
        "dataset": target.get("dataset", "reveal"),
        "split": target.get("split", "test"),
        "code": target["code"],
        "code_sha256": target["code_sha256"],
        "retrieval_method": "contract_tri_signal_jaccard_mmr",
        "candidate_pool_size": 50,
        "per_class": 2,
        "initial_candidate_ids": [item[1]["record_id"] for item in initial],
        "retrieval_fallback": fallback,
        "selected_demos": demos,
    }


def run_retrieval(config: PipelineConfig, targets: list[dict[str, Any]], train: list[dict[str, Any]], output: Path) -> Path:
    path = output / "retrievals.jsonl"
    checkpoint = output / "retrievals.checkpoint.jsonl"
    train_features = [(row, features(row["code"])) for row in train]
    prior = {row["record_id"]: row for row in read_jsonl(checkpoint)} if checkpoint.is_file() else {}
    target_hashes = {target["record_id"]: target["code_sha256"] for target in targets}
    reusable = {
        row["record_id"]: row
        for row in prior.values()
        if row.get("retrieval_schema_version") == RETRIEVAL_SCHEMA_VERSION
        and row.get("code_sha256") == target_hashes.get(row["record_id"])
    }
    pending = [target for target in targets if target["record_id"] not in reusable]
    fresh: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, config.workers)) as executor:
        for index, row in enumerate(executor.map(lambda target: retrieve_one(target, train_features), pending), 1):
            fresh.append(row)
            if index % 100 == 0 or index == len(pending):
                write_jsonl(checkpoint, [*reusable.values(), *fresh])
                print(f"retrieval: {index}/{len(pending)} new; total={len(reusable) + len(fresh)}", flush=True)
    merged = {**reusable, **{row["record_id"]: row for row in fresh}}
    expected_ids = {target["record_id"] for target in targets}
    valid_ids = {
        record_id for record_id, row in merged.items()
        if record_id in expected_ids
        and row.get("retrieval_schema_version") == RETRIEVAL_SCHEMA_VERSION
        and row.get("code_sha256") == target_hashes.get(record_id)
    }
    if valid_ids != expected_ids:
        raise RuntimeError(
            f"Retrieval checkpoint coverage mismatch: {len(valid_ids)}/{len(expected_ids)} "
            "rows match the active schema and target hashes"
        )
    write_jsonl(checkpoint, (merged[target["record_id"]] for target in targets))
    write_jsonl(path, (merged[target["record_id"]] for target in targets))
    write_json(output / "retrieval_manifest.json", {
        "count": len(targets), "method": "contract_tri_signal_jaccard_mmr", "candidate_pool_size": 50,
        "per_class": 2, "mmr_relevance_weight": 0.6, "mmr_diversity_weight": 0.4,
        "train_count": len(train), "workers": config.workers,
        "retrieval_schema_version": RETRIEVAL_SCHEMA_VERSION,
        "fallback_policy": "If label-blind top-50 lacks a class, select that class from its full tri-signal ranking.",
    })
    return path


def audit_graphs(targets: list[dict[str, Any]], cpg_path: Path, graphverb_path: Path, output: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    cpg_rows = {row["record_id"]: row for row in read_jsonl(cpg_path)}
    graphverb_rows = {row["record_id"]: row for row in read_jsonl(graphverb_path)}
    missing_cpg, missing_graphverb, mismatches = [], [], []
    status_counts = Counter()
    graph_available, graph_unavailable = [], []
    graphverb_invalid = []
    real_graphverb = 0
    # Reveal's ablation contract requires per-record admissibility and honest
    # coverage reporting, but does not impose a cohort-wide 95% cutoff. Keep
    # empty/failed Joern cases in the fixed cohort with an explicit fallback.
    minimum_graph_coverage = None
    for target in targets:
        record_id = target["record_id"]
        cpg = cpg_rows.get(record_id)
        graphverb = graphverb_rows.get(record_id)
        if cpg is None:
            missing_cpg.append(record_id)
            continue
        if graphverb is None:
            missing_graphverb.append(record_id)
            continue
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
            # Empty PDG is a documented Joern outcome for incomplete code snippets.
            # It remains in the fixed test cohort with an explicit fallback GraphVerb.
            if not str(graphverb.get("graphverb", "")).strip():
                graphverb_invalid.append(record_id)
    graph_coverage = len(graph_available) / len(targets) if targets else 0.0
    audit = {
        "target_count": len(targets), "cpg_count": len(cpg_rows), "graphverb_count": len(graphverb_rows),
        "missing_cpg": len(missing_cpg), "missing_graphverb": len(missing_graphverb),
        "code_hash_mismatches": len(mismatches), "status_counts": dict(status_counts),
        "graph_available_count": len(graph_available), "graph_unavailable_count": len(graph_unavailable),
        "graph_coverage": graph_coverage, "graph_coverage_percent": round(graph_coverage * 100, 2),
        "real_graphverb_count": real_graphverb, "graphverb_fallback_count": len(graph_unavailable),
        "minimum_graph_coverage_for_claim": minimum_graph_coverage,
        "graph_claim_scope": "Only graph_available records; all canonical test records remain in prediction/evaluation.",
        "graph_coverage_threshold": None,
        "graph_slice_method": "reverse_reachable_sink_slice_v2; heuristic graph traversal, not semantic DDG/CDG",
    }
    write_json(output / "graph_audit.json", audit)
    if (missing_cpg or missing_graphverb or mismatches or graphverb_invalid
            or real_graphverb != len(graph_available)):
        raise RuntimeError(f"Graph contract is not ready: {json.dumps(audit, ensure_ascii=False)}")
    return cpg_rows, graphverb_rows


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
    rows = {row["record_id"]: row for row in read_jsonl(retrieval_path)}
    prompts: list[dict[str, Any]] = []
    for target in targets:
        row = rows[target["record_id"]]
        graph = graphverb_rows[target["record_id"]]["graphverb"]
        prompt, truncation = fit_prompt(template, target["code"], graph, row["selected_demos"], SECURITY_COT + "\n\n" + instruction, policy)
        prompts.append({
            "record_id": target["record_id"], "dataset": config.dataset, "split": config.split,
            "code_sha256": target["code_sha256"], "prompt": prompt, "prompt_sha256": sha256_text(prompt),
            "selected_demos": row["selected_demos"],
            "graph_status": graphverb_rows[target["record_id"]].get("graph_status", "unknown"),
            "graph_view": "verbalized_slice",
            "graph_slice_method": "reverse_reachable_sink_slice_v2", "retrieval_method": row["retrieval_method"],
            "gepa_instruction_sha256": actual_gepa_hash, "security_cot": True, "prompt_truncation": truncation,
        })
    path = output / "prompts.jsonl"
    write_jsonl(path, prompts)
    write_json(output / "prompt_manifest.json", {
        "count": len(prompts), "template_sha256": sha256_file(p["prompt_template"]), "gepa_instruction_sha256": actual_gepa_hash,
        "security_cot": True, "graph_view": "verbalized_slice", "retrieval": "tri_signal_jaccard_mmr_per_class_2",
        "context_limit": evaluation["prompt_context_policy"]["context_limit"],
    })
    return path


def run_inference(config: PipelineConfig, prompts_path: Path, evaluation: dict[str, Any], output: Path) -> Path:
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
    client = genai.Client(vertexai=True, project=project, location=location)
    generation = types.GenerateContentConfig(temperature=float(inf["temperature"]), seed=int(inf["seed"]), max_output_tokens=int(inf["max_tokens"]))
    prompts = read_jsonl(prompts_path)
    response_path = output / "raw_responses.jsonl"
    checkpoint = output / "raw_responses.checkpoint.jsonl"
    prior = {row["record_id"]: row for row in read_jsonl(checkpoint)} if checkpoint.is_file() else {}
    attempts_match = re.search(r"max_attempts=(\d+)", str(inf["retry_policy"]))
    delay_match = re.search(r"exponential_backoff=(\d+)s\.\.(\d+)s", str(inf["retry_policy"]))
    if not attempts_match or not delay_match:
        raise ValueError("Unsupported retry policy in contract")
    max_attempts, initial_delay, max_delay = int(attempts_match.group(1)), int(delay_match.group(1)), int(delay_match.group(2))
    for index, prompt in enumerate(prompts, 1):
        old = prior.get(prompt["record_id"])
        if old and old.get("prompt_sha256") == prompt["prompt_sha256"] and same_provider(old):
            continue
        raw, error, attempts = "", None, 0
        for attempt in range(1, max_attempts + 1):
            attempts = attempt
            try:
                raw = client.models.generate_content(model=model, contents=prompt["prompt"], config=generation).text or ""
                break
            except Exception as exc:
                error = repr(exc)
                if attempt < max_attempts:
                    time.sleep(min(max_delay, initial_delay * (2 ** (attempt - 1))))
        prior[prompt["record_id"]] = {**prompt, "raw_response": raw, "request_status": "ok" if error is None else "invalid_exhausted", "request_error": error, "attempts": attempts, "model": model, "provider": identity["provider"], **(identity if settings is not None else {}), "temperature": inf["temperature"], "seed": inf["seed"], "max_tokens": inf["max_tokens"]}
        if index % 25 == 0 or index == len(prompts):
            write_jsonl(checkpoint, (prior[item["record_id"]] for item in prompts if item["record_id"] in prior))
            print(f"inference: {index}/{len(prompts)}", flush=True)
    write_jsonl(checkpoint, (prior[item["record_id"]] for item in prompts if item["record_id"] in prior))
    write_jsonl(response_path, (prior[item["record_id"]] for item in prompts))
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


def run_pipeline(config: PipelineConfig) -> dict[str, Any]:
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
        "ablation_contract_path": str(p["contract"] / "reveal_ablation_contract.yaml"),
        "ablation_contract_sha256": sha256_file(p["contract"] / "reveal_ablation_contract.yaml"),
        "target_labels_sealed": True,
        "fixed_test_manifest": frozen_test_manifest,
    })
    graph_rows, graphverb_rows = audit_graphs(targets, p["cpg"], p["graphverb"], output)
    train = load_contract_train_rows(config, evaluation)
    retrieval_path = run_retrieval(config, targets, train, output / "retrieval")
    prompt_path = run_prompts(config, targets, retrieval_path, graphverb_rows, p, evaluation, output / "prompts")
    response_path = None
    metrics = None
    if config.run_inference:
        response_path = run_inference(config, prompt_path, evaluation, output / "inference")
        metrics = evaluate(response_path, p["labels"], output / "evaluation")
    manifest = {
        "pipeline": "GRACE_full_cai_tien_reveal",
        "status": "complete" if metrics is not None else "prepared_before_inference",
        "dataset": config.dataset, "split": config.split, "target_count": len(targets),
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
            "responses": str(response_path) if response_path else None,
        },
        "evaluation": metrics,
        "config": asdict(config) | {"root": str(config.root)},
    }
    write_json(output / "full_cai_tien_manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest
