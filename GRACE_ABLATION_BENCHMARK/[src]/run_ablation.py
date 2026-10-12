#!/usr/bin/env python3
"""Build and run one preregistered, one-factor GRACE ablation pair.

All arms use the shared evaluation contract and the benchmark-wide enum output
format. Preparation is reusable across ablations; no target labels enter prompts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve()
BENCH_ROOT = HERE.parents[1]
GRAD_ROOT = HERE.parents[2]
V3_ROOT = GRAD_ROOT / "GRACE_V3_EnhancedV1_Contracted"
V3_SHARED = V3_ROOT / "[src]" / "_shared"
DELTA_SHARED = GRAD_ROOT / "Grace-with-filters-v2" / "[src]" / "_shared"
sys.path.insert(0, str(V3_SHARED))
sys.path.insert(0, str(DELTA_SHARED))

import pipeline as shared_pipeline  # noqa: E402
from contract_runtime import SHARED_CONTRACT, provenance, run_config  # noqa: E402
from checkpointing import JsonlCheckpoint, stage_fingerprint  # noqa: E402
from delta_common import (  # noqa: E402
    calls,
    contract_provenance,
    guards,
    identifiers,
    jaccard,
    load_targets,
    read_jsonl,
    sha256_file,
    sha256_text,
    write_json,
    write_jsonl,
)


MATRIX_PATH = BENCH_ROOT / "[CONTRACT]" / "ablation_matrix.yaml"
FIXED_INSTRUCTION = "Analyze internally and return only the final binary value."
SECURITY_COT_INSTRUCTION = (
    "Analyze internally in order: source/sink, data flow, guards, error paths, "
    "then compare demonstrations. Do not reveal reasoning; return only the final binary value."
)
_RANK_TRAIN: list[dict[str, Any]] = []
_RANK_TRAIN_FEATURES: dict[str, dict[str, set[str]]] = {}
_RANK_TARGET_FEATURES: dict[str, dict[str, set[str]]] = {}
_RANK_SCORE_METHOD = "tri_signal"
_RANK_POOL_SIZE = 50


def _rank_target_worker(target: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    ranked = rank_pool(
        target,
        _RANK_TRAIN,
        _RANK_TARGET_FEATURES[target["record_id"]],
        _RANK_TRAIN_FEATURES,
        _RANK_SCORE_METHOD,
        _RANK_POOL_SIZE,
    )
    return target["record_id"], ranked


def load_matrix() -> dict[str, Any]:
    import yaml

    payload = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    if payload.get("matrix_version") != "grace_ablation_matrix_v2":
        raise ValueError(f"Unsupported benchmark matrix: {MATRIX_PATH}")
    factor_keys = {
        "graph_presence": "graph",
        "demonstrations_per_class": "demonstrations_per_class",
        "retrieval_score": "retrieval_score",
        "selector": "selector",
        "graph_view": "graph_view",
        "instruction": "instruction",
        "demo_order": "demo_order",
        "displayed_demo_labels": "flip_demo_labels",
    }
    for comparison in payload.get("comparisons", []):
        factor = comparison.get("changed_factor")
        if factor not in factor_keys:
            raise ValueError(f"No one-factor validator mapping for {comparison.get('id')}: {factor}")
        control = {**comparison["arms"]["control"], "flip_demo_labels": comparison["arms"]["control"].get("flip_demo_labels", False)}
        treatment = {**comparison["arms"]["treatment"], "flip_demo_labels": comparison["arms"]["treatment"].get("flip_demo_labels", False)}
        changed = {key for key in set(control) | set(treatment) if control.get(key) != treatment.get(key)}
        if changed != {factor_keys[factor]}:
            raise ValueError(f"{comparison['id']} must change exactly {factor_keys[factor]}, found {sorted(changed)}")
    return payload


def generate_graphs_checkpointed(target_path: Path, joern_home: Path, output: Path, timeout: int, workers: int) -> Path:
    targets = list(read_jsonl(target_path))
    parse_bin, export_bin = joern_home / "joern-parse", joern_home / "joern-export"
    if not parse_bin.is_file() or not export_bin.is_file():
        raise FileNotFoundError(f"Expected Linux Joern binaries under {joern_home}")
    output.mkdir(parents=True, exist_ok=True)
    settings = {"joern_home": str(joern_home.resolve()), "timeout": timeout, "workers": workers}
    fingerprint, material = stage_fingerprint(
        "ablation_joern_graphs",
        settings,
        [target_path, SHARED_CONTRACT, Path(shared_pipeline.__file__)],
        HERE,
    )
    checkpoint = JsonlCheckpoint(output, "joern_graphs", fingerprint, material)
    successful = {"joern_exported", "joern_exported_empty"}
    pending = []
    for row in targets:
        prior = checkpoint.rows.get(row["record_id"])
        if (
            prior is None
            or prior.get("code_sha256") != row.get("code_sha256")
            or prior.get("graph_status") not in successful
        ):
            pending.append(row)
    print(f"Joern graph checkpoint: resume={len(checkpoint.rows)}; pending={len(pending)}; workers={workers}", flush=True)
    with ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="ablation-joern") as executor:
        results = executor.map(
            lambda target: shared_pipeline.export_one_graph(target, output / "cpg", joern_home, timeout),
            pending,
        )
        for index, graph in enumerate(results, 1):
            checkpoint.append(graph)
            if index % 25 == 0 or index == len(pending):
                print(f"Joern graph checkpoint: {len(checkpoint.rows)}/{len(targets)}", flush=True)
    checkpoint.finalize(output / "graphs.jsonl", (row["record_id"] for row in targets))
    statuses: dict[str, int] = {}
    for graph in read_jsonl(output / "graphs.jsonl"):
        status = graph.get("graph_status", "missing")
        statuses[status] = statuses.get(status, 0) + 1
    write_json(output / "graph_manifest.json", {
        "target_count": len(targets),
        "status_counts": statuses,
        "checkpoint_file": str(checkpoint.path),
        "joern_home": str(joern_home.resolve()),
        "workers": workers,
    })
    return output / "graphs.jsonl"


def save_prepared(args: argparse.Namespace) -> None:
    run_config(args.dataset, args.split)
    source_rows = load_targets(args.dataset, args.split, include_sealed_label=True)
    excluded_ids: set[str] = set()
    gepa_manifest_path = GRAD_ROOT / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / args.dataset / "optimization_manifest.json"
    if args.split == "validation" and args.exclude_gepa_validation_ids and gepa_manifest_path.is_file():
        gepa_manifest = json.loads(gepa_manifest_path.read_text(encoding="utf-8"))
        if gepa_manifest.get("dataset") != args.dataset or gepa_manifest.get("test_used_for_optimization") is not False:
            raise ValueError(f"Unexpected GEPA provenance; refusing to derive an unseen validation cohort from {gepa_manifest_path}")
        excluded_ids = set(gepa_manifest.get("validation_ids", []))
    filtered_rows = [row for row in source_rows if row["record_id"] not in excluded_ids]
    if args.limit is not None:
        if args.limit <= 0:
            raise ValueError("--limit must be positive")
        filtered_rows = filtered_rows[:args.limit]
    if not filtered_rows:
        raise ValueError("No targets loaded from the contract split")
    public = [{key: value for key, value in row.items() if key != "sealed_label"} for row in filtered_rows]
    labels = [{"record_id": row["record_id"], "sealed_label": int(row["sealed_label"]), "dataset": args.dataset, "split": args.split} for row in filtered_rows]
    if [row["record_id"] for row in public] != [row["record_id"] for row in labels]:
        raise RuntimeError("Public target and sealed-label manifests do not have identical IDs/order")
    args.output.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.output / "targets.jsonl", public)
    write_jsonl(args.output / "sealed_labels.jsonl", labels)
    write_jsonl(args.output / "gepa_validation_excluded_ids.jsonl", ({"record_id": rid} for rid in sorted(excluded_ids)))
    graph_path = args.output / "graphs.jsonl"
    if args.graphs:
        graph_rows = list(read_jsonl(args.graphs))
        graph_by_id = {row.get("record_id"): row for row in graph_rows}
        expected = {row["record_id"]: row.get("code_sha256") for row in public}
        missing = set(expected) - set(graph_by_id)
        mismatched = [rid for rid, digest in expected.items() if rid in graph_by_id and graph_by_id[rid].get("code_sha256") != digest]
        if missing or mismatched:
            raise ValueError(f"Provided graph artifact is not a complete exact-ID/code match; missing={len(missing)}, mismatched={len(mismatched)}")
        write_jsonl(graph_path, (graph_by_id[row["record_id"]] for row in public))
        graph_source = str(args.graphs.resolve())
    elif args.joern_home:
        graph_file = generate_graphs_checkpointed(
            args.output / "targets.jsonl", args.joern_home,
            args.output / "graph_stage", args.joern_timeout, args.joern_workers,
        )
        graph_rows = list(read_jsonl(graph_file))
        write_jsonl(graph_path, graph_rows)
        graph_source = "generated_or_resumed_by_shared_v3_joern_stage"
    else:
        graph_source = None

    payload = {
        "prepared_version": "grace_ablation_prepared_v1",
        "dataset": args.dataset,
        "split": args.split,
        "target_count": len(public),
        "excluded_gepa_validation_id_count": len(excluded_ids),
        "excluded_gepa_validation_ids_sha256": hashlib.sha256("\n".join(sorted(excluded_ids)).encode()).hexdigest() if excluded_ids else None,
        "gepa_optimization_manifest": str(gepa_manifest_path.resolve()) if excluded_ids else None,
        "gepa_optimization_manifest_sha256": sha256_file(gepa_manifest_path) if excluded_ids else None,
        "target_ids_sha256": hashlib.sha256("\n".join(row["record_id"] for row in public).encode()).hexdigest(),
        "targets_sha256": sha256_file(args.output / "targets.jsonl"),
        "sealed_labels_sha256": sha256_file(args.output / "sealed_labels.jsonl"),
        "graphs_sha256": sha256_file(graph_path) if graph_path.is_file() else None,
        "graph_source": graph_source,
        "contract_provenance": contract_provenance(),
    }
    write_json(args.output / "prepared_manifest.json", payload)
    print(f"Prepared {len(public)} {args.dataset}/{args.split} targets at {args.output}")


def feature_bundle(code: str) -> dict[str, set[str]]:
    return {"code": identifiers(code), "calls": calls(code), "guards": set(guards(code))}


def cached_features(
    rows: list[dict[str, Any]],
    name: str,
    prepared: Path,
    dataset: str,
    split: str,
    source_digest: str,
    source_path: Path | None = None,
) -> dict[str, dict[str, set[str]]]:
    cache_dir = prepared / "feature_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    settings = {
        "dataset": dataset,
        "split": split,
        "feature_set": name,
        "source_digest": source_digest,
        "row_count": len(rows),
    }
    inputs = [SHARED_CONTRACT]
    if source_path is not None:
        inputs.append(source_path)
    fingerprint, material = stage_fingerprint("ablation_features", settings, inputs, HERE)
    checkpoint = JsonlCheckpoint(cache_dir, name, fingerprint, material)
    for index, row in enumerate(rows, 1):
        prior = checkpoint.rows.get(row["record_id"])
        if prior and prior.get("code_sha256") == row.get("code_sha256"):
            continue
        values = feature_bundle(row["code"])
        checkpoint.append({
            "record_id": row["record_id"],
            "code_sha256": row["code_sha256"],
            "features": {key: sorted(value) for key, value in values.items()},
        })
        if index % 1000 == 0 or index == len(rows):
            print(f"{name} feature checkpoint: {len(checkpoint.rows)}/{len(rows)}", flush=True)
    output_file = cache_dir / f"{name}.jsonl"
    count = checkpoint.finalize(output_file, (row["record_id"] for row in rows))
    if count != len(rows):
        raise RuntimeError(f"Incomplete {name} feature cache: {count}/{len(rows)}")
    return {
        row["record_id"]: {key: set(values) for key, values in row["features"].items()}
        for row in read_jsonl(output_file)
    }


def similarity(left: dict[str, set[str]], right: dict[str, set[str]], method: str) -> float:
    code_score = jaccard(left["code"], right["code"])
    if method == "code_only":
        return code_score
    return 0.55 * code_score + 0.30 * jaccard(left["calls"], right["calls"]) + 0.15 * jaccard(left["guards"], right["guards"])


def rank_pool(
    target: dict[str, Any],
    train: list[dict[str, Any]],
    target_features: dict[str, set[str]],
    train_features: dict[str, dict[str, set[str]]],
    score_method: str,
    pool_size: int,
) -> list[dict[str, Any]]:
    candidates = []
    for row in train:
        if row["code_sha256"] == target["code_sha256"]:
            continue
        score = similarity(target_features, train_features[row["record_id"]], score_method)
        candidates.append((score, row))
    candidates.sort(key=lambda pair: (-pair[0], pair[1]["record_id"]))
    return [{**row, "retrieval_score": score} for score, row in candidates[:pool_size]]


def cached_rankings(
    targets: list[dict[str, Any]],
    train: list[dict[str, Any]],
    target_features: dict[str, dict[str, set[str]]],
    train_features: dict[str, dict[str, set[str]]],
    prepared: Path,
    dataset: str,
    split: str,
    train_pool_sha256: str,
    target_ids_sha256: str,
    score_method: str,
    pool_size: int,
    workers: int,
) -> dict[str, list[dict[str, Any]]]:
    cache_dir = prepared / "rank_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    settings = {
        "dataset": dataset,
        "split": split,
        "score_method": score_method,
        "candidate_pool_size": pool_size,
        "train_pool_sha256": train_pool_sha256,
        "target_ids_sha256": target_ids_sha256,
    }
    fingerprint, material = stage_fingerprint(
        "ablation_rankings",
        settings,
        [prepared / "targets.jsonl", SHARED_CONTRACT],
        HERE,
    )
    checkpoint = JsonlCheckpoint(cache_dir, f"rank_{score_method}", fingerprint, material)
    pending = [row for row in targets if row["record_id"] not in checkpoint.rows]
    print(f"{score_method} ranking checkpoint: resume={len(targets)-len(pending)}; pending={len(pending)}", flush=True)
    global _RANK_TRAIN, _RANK_TRAIN_FEATURES, _RANK_TARGET_FEATURES, _RANK_SCORE_METHOD, _RANK_POOL_SIZE
    _RANK_TRAIN = train
    _RANK_TRAIN_FEATURES = train_features
    _RANK_TARGET_FEATURES = target_features
    _RANK_SCORE_METHOD = score_method
    _RANK_POOL_SIZE = pool_size
    if workers > 1 and "fork" not in mp.get_all_start_methods():
        raise RuntimeError("Parallel retrieval requires Linux fork; run this benchmark in WSL")
    if workers > 1 and pending:
        chunk_size = max(1, len(pending) // (workers * 8))
        executor_context = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("fork"))
        result_rows = executor_context.map(_rank_target_worker, pending, chunksize=chunk_size)
    else:
        executor_context = None
        result_rows = map(_rank_target_worker, pending)
    try:
        for index, (record_id, ranked) in enumerate(result_rows, 1):
            checkpoint.append({
                "record_id": record_id,
                "candidate_ids": [
                    {"record_id": row["record_id"], "score": row["retrieval_score"]}
                    for row in ranked
                ],
            })
            if index % 100 == 0 or index == len(pending):
                print(f"{score_method} ranking checkpoint: {len(checkpoint.rows)}/{len(targets)}", flush=True)
    finally:
        if executor_context is not None:
            executor_context.shutdown(wait=True, cancel_futures=True)
    output_file = cache_dir / f"rank_{score_method}.jsonl"
    checkpoint.finalize(output_file, (row["record_id"] for row in targets))
    train_by_id = {row["record_id"]: row for row in train}
    ranked_by_target = {}
    for row in read_jsonl(output_file):
        candidates = []
        for candidate in row["candidate_ids"]:
            demo = train_by_id[candidate["record_id"]]
            candidates.append({**demo, "retrieval_score": float(candidate["score"])})
        ranked_by_target[row["record_id"]] = candidates
    return ranked_by_target


def select_demos(
    pool: list[dict[str, Any]],
    target: dict[str, Any],
    train_features: dict[str, dict[str, set[str]]],
    selector: str,
    per_class: int,
    seed: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if selector == "none" or per_class == 0:
        return [], []
    selected: list[dict[str, Any]] = []
    fallbacks: list[dict[str, Any]] = []
    rng_seed = int(hashlib.sha256(f"{seed}:{target['record_id']}".encode()).hexdigest()[:16], 16)
    rng = random.Random(rng_seed)
    for label in (1, 0):
        members = [row for row in pool if int(row["sealed_label"]) == label]
        if len(members) < per_class:
            fallbacks.append({"label": label, "available_in_fixed_top50": len(members), "requested": per_class})
        if selector in {"stratified", "random"}:
            if selector == "stratified":
                chosen = members[:per_class]
            else:
                chosen = rng.sample(members, min(per_class, len(members)))
        elif selector == "mmr":
            remaining = list(members)
            chosen = []
            while remaining and len(chosen) < per_class:
                def score(candidate: dict[str, Any]) -> tuple[float, str]:
                    candidate_features = train_features[candidate["record_id"]]
                    diversity = max(
                        (jaccard(candidate_features["code"], train_features[item["record_id"]]["code"]) for item in chosen),
                        default=0.0,
                    )
                    mmr = 0.6 * float(candidate["retrieval_score"]) - 0.4 * diversity
                    return mmr, candidate["record_id"]
                best = max(remaining, key=score)
                chosen.append(best)
                remaining.remove(best)
        else:
            raise ValueError(f"Unknown selector: {selector}")
        selected.extend(chosen)
    return selected, fallbacks


def instruction_for(arm: dict[str, Any], dataset: str) -> tuple[str, str | None]:
    mode = arm["instruction"]
    if mode == "fixed":
        return FIXED_INSTRUCTION, None
    if mode == "security_cot":
        return SECURITY_COT_INSTRUCTION, None
    if mode == "gepa":
        path = GRAD_ROOT / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / dataset / "optimized_instruction.txt"
        if not path.is_file():
            raise FileNotFoundError(f"Missing frozen GEPA instruction artifact: {path}")
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            raise ValueError(f"GEPA instruction is empty: {path}")
        return text, str(path.resolve())
    raise ValueError(f"Unknown instruction mode: {mode}")


def render_prompt(
    target_code: str,
    graph_text: str | None,
    demos: list[dict[str, Any]],
    instruction: str,
    limits: dict[str, Any],
    context_limit: int,
    demo_order: list[int],
    flip_demo_labels: bool = False,
) -> tuple[str, dict[str, Any]]:
    target_cap = int(limits["target_code_max_chars"])
    demo_cap = int(limits["standard_demo_max_chars"])
    target = target_code[:target_cap]
    graph = graph_text or ""
    ordered = [row for label in demo_order for row in demos if int(row["sealed_label"]) == label]
    demo_codes = [
        (1 - int(row["sealed_label"]) if flip_demo_labels else int(row["sealed_label"]), row["code"][:demo_cap])
        for row in ordered
    ]

    def build(target_text: str, graph_content: str, demo_content: list[tuple[int, str]]) -> str:
        parts = [f"TARGET CODE\n{target_text}"]
        if graph_text is not None:
            parts.append(f"GRAPH CONTEXT\n{graph_content}")
        if demo_content:
            parts.append("REFERENCE DEMONSTRATIONS\n" + "\n\n".join(f"DEMO label={label}\n{code}" for label, code in demo_content))
        parts.append(f"TASK\n{instruction}\nThe final non-empty line must be exactly 1 for vulnerable or 0 for non-vulnerable.")
        return "\n\n".join(parts)

    prompt = build(target, graph, demo_codes)
    while len(prompt) > context_limit and any(code for _, code in demo_codes):
        index = max(range(len(demo_codes)), key=lambda i: len(demo_codes[i][1]))
        label, code = demo_codes[index]
        cut = min(len(code), len(prompt) - context_limit)
        demo_codes[index] = (label, code[:-cut] if cut else code)
        prompt = build(target, graph, demo_codes)
    if len(prompt) > context_limit and graph:
        graph = graph[: max(0, len(graph) - (len(prompt) - context_limit))]
        prompt = build(target, graph, demo_codes)
    if len(prompt) > context_limit:
        target = target[: max(0, len(target) - (len(prompt) - context_limit))]
        prompt = build(target, graph, demo_codes)
    if len(prompt) > context_limit:
        raise ValueError(f"Prompt scaffold exceeds contract context limit: {len(prompt)}>{context_limit}")
    metadata = {
        "unit": "characters",
        "context_limit": context_limit,
        "prompt_chars": len(prompt),
        "target_chars_original": len(target_code),
        "target_chars_used": len(target),
        "graph_chars_original": len(graph_text or ""),
        "graph_chars_used": len(graph),
        "demo_ids_in_prompt_order": [row["record_id"] for row in ordered],
        "demo_labels_displayed": [label for label, _ in demo_codes],
        "demo_labels_flipped": flip_demo_labels,
        "demo_chars_used": [len(code) for _, code in demo_codes],
    }
    return prompt, metadata


def build_prompts(prepared: Path, ablation_id: str, output: Path, allow_test: bool = False, workers: int = 4) -> None:
    matrix = load_matrix()
    comparison = next((item for item in matrix["comparisons"] if item["id"] == ablation_id), None)
    if comparison is None:
        available = [item["id"] for item in matrix["comparisons"]]
        raise ValueError(f"Unknown ablation {ablation_id}; choose one of {available}")
    manifest_path = prepared / "prepared_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dataset, split = manifest["dataset"], manifest["split"]
    if split == "test" and not allow_test:
        raise ValueError("Ablation selection belongs on validation. Test is locked; pass --confirm-frozen-test only after configuration freeze.")
    if split == "validation" and any(arm.get("instruction") == "gepa" for arm in comparison["arms"].values()) and not manifest.get("excluded_gepa_validation_id_count"):
        raise ValueError("GEPA prompt was selected using validation examples; prepare the benchmark cohort with its GEPA validation IDs excluded before evaluating A9.")
    runtime = run_config(dataset, split)
    targets = list(read_jsonl(prepared / "targets.jsonl"))
    train = load_targets(dataset, "train", include_sealed_label=True)
    graphs = {row["record_id"]: row for row in read_jsonl(prepared / "graphs.jsonl")} if (prepared / "graphs.jsonl").is_file() else {}
    train_pool_sha256 = hashlib.sha256("\n".join(
        f"{row['record_id']}:{row['code_sha256']}:{int(row['sealed_label'])}"
        for row in sorted(train, key=lambda item: item["record_id"])
    ).encode()).hexdigest()
    all_features = cached_features(
        train, "train_features", prepared, dataset, "train", train_pool_sha256
    )
    target_features = cached_features(
        targets, "target_features", prepared, dataset, split,
        manifest["target_ids_sha256"], prepared / "targets.jsonl",
    )
    limits = runtime["prompt_context_policy"]["truncation_policy"]
    context_limit = int(runtime["prompt_context_policy"]["context_limit"])
    pool_size = int(runtime["retrieval_pool"]["candidate_pool_size"])
    arms = comparison["arms"]
    ranking_cache = {
        score_method: cached_rankings(
            targets, train, target_features, all_features, prepared, dataset, split,
            train_pool_sha256, manifest["target_ids_sha256"], score_method, pool_size,
            workers,
        )
        for score_method in sorted({arm["retrieval_score"] for arm in arms.values() if int(arm["demonstrations_per_class"]) > 0})
    }
    output.mkdir(parents=True, exist_ok=True)
    arm_manifests = {}
    for arm_name in ("control", "treatment"):
        arm = arms[arm_name]
        gepa_path = None
        instruction, gepa_path = instruction_for(arm, dataset)
        arm_dir = output / arm_name
        arm_dir.mkdir(parents=True, exist_ok=True)
        input_files = [prepared / "targets.jsonl", MATRIX_PATH, SHARED_CONTRACT]
        if arm["graph"]:
            input_files.append(prepared / "graphs.jsonl")
        if gepa_path:
            input_files.append(Path(gepa_path))
        settings = {
            "ablation_id": ablation_id,
            "arm": arm_name,
            "arm_config": arm,
            "dataset": dataset,
            "split": split,
            "target_ids_sha256": manifest["target_ids_sha256"],
            "train_pool_sha256": train_pool_sha256,
            "context_policy": runtime["prompt_context_policy"],
            "contract_provenance": provenance(),
        }
        fingerprint, material = stage_fingerprint("ablation_prompts", settings, input_files, HERE)
        checkpoint = JsonlCheckpoint(arm_dir, "prompts", fingerprint, material)
        for target in targets:
            if target["record_id"] in checkpoint.rows:
                continue
            if "sealed_label" in target:
                raise ValueError(f"Target label leaked into public target manifest: {target['record_id']}")
            graph_part = None
            graph_row = graphs.get(target["record_id"])
            if arm["graph"]:
                if graph_row is None:
                    raise ValueError(f"Missing Joern graph for {target['record_id']}; prepare exact-ID graphs first")
                if graph_row.get("code_sha256") != target.get("code_sha256"):
                    raise ValueError(f"Graph/source hash mismatch for {target['record_id']}")
                graph_part = shared_pipeline.graph_text(graph_row, arm["graph_view"], target["code"])
            if int(arm["demonstrations_per_class"]) == 0:
                ranked, chosen, fallback = [], [], []
            else:
                ranked = ranking_cache[arm["retrieval_score"]][target["record_id"]]
                chosen, fallback = select_demos(
                    ranked,
                    target,
                    all_features,
                    arm["selector"],
                    int(arm["demonstrations_per_class"]),
                    int(matrix["shared_controls"]["random_seed"]),
                )
            demo_order = arm.get("demo_order", [1, 0])
            ordered_demos = [row for label in demo_order for row in chosen if int(row["sealed_label"]) == label]
            prompt, truncation = render_prompt(
                target["code"], graph_part,
                [{**row, "label": int(row["sealed_label"])} for row in chosen],
                instruction, limits, context_limit, demo_order,
                bool(arm.get("flip_demo_labels", False)),
            )
            prompt_hash = sha256_text(prompt)
            result = {
                "record_id": target["record_id"],
                "target_id": target["record_id"],
                "dataset": dataset,
                "split": split,
                "prompt": prompt,
                "prompt_sha256": prompt_hash,
                "prompt_truncation": truncation,
                "selected_demos": [
                    {
                        "record_id": row["record_id"],
                        "true_label": int(row["sealed_label"]),
                        "displayed_label": 1 - int(row["sealed_label"]) if arm.get("flip_demo_labels", False) else int(row["sealed_label"]),
                        "label": 1 - int(row["sealed_label"]) if arm.get("flip_demo_labels", False) else int(row["sealed_label"]),
                        "code": row["code"],
                        "score": row["retrieval_score"],
                    }
                    for row in ordered_demos
                ],
                "demonstration_ids": [row["record_id"] for row in ordered_demos],
                "initial_candidate_ids": [row["record_id"] for row in ranked],
                "graph_status": graph_row.get("graph_status") if graph_row else None,
                "graph_view": arm["graph_view"] if arm["graph"] else None,
                "selector": arm["selector"],
                "retrieval_score": arm["retrieval_score"],
                "instruction_mode": arm["instruction"],
                "ablation_id": ablation_id,
                "arm": arm_name,
                "fallback": fallback,
            }
            checkpoint.append(result)
            if len(checkpoint.rows) % 100 == 0 or len(checkpoint.rows) == len(targets):
                print(f"{ablation_id}/{arm_name} prompt checkpoint: {len(checkpoint.rows)}/{len(targets)}", flush=True)
        count = checkpoint.finalize(
            arm_dir / "prompts.jsonl",
            (row["record_id"] for row in targets),
        )
        rows = list(read_jsonl(arm_dir / "prompts.jsonl"))
        if count != len(targets):
            raise RuntimeError(f"Incomplete prompt build for {ablation_id}/{arm_name}: {count}/{len(targets)}")
        arm_manifest = {
            "ablation_id": ablation_id,
            "arm": arm_name,
            "config": arm,
            "dataset": dataset,
            "split": split,
            "target_count": len(rows),
            "target_ids_sha256": manifest["target_ids_sha256"],
            "prompt_file_sha256": sha256_file(arm_dir / "prompts.jsonl"),
            "prompt_checkpoint": str(checkpoint.path),
            "instruction_file": gepa_path,
            "instruction_sha256": sha256_file(Path(gepa_path)) if gepa_path else None,
            "graph_applicable": bool(arm["graph"]),
            "graph_coverage": (
                sum(row["graph_status"] in {"joern_exported", "joern_exported_empty"} for row in rows) / len(rows)
                if arm["graph"] else None
            ),
            "contract_provenance": contract_provenance(),
            "enum_output_is_common_to_all_arms": True,
        }
        write_json(arm_dir / "prompt_manifest.json", arm_manifest)
        arm_manifests[arm_name] = arm_manifest
    if [row["record_id"] for row in list(read_jsonl(output / "control" / "prompts.jsonl"))] != [row["record_id"] for row in list(read_jsonl(output / "treatment" / "prompts.jsonl"))]:
        raise RuntimeError("Paired arms do not have identical target IDs/order")
    write_json(output / "ablation_manifest.json", {"ablation_id": ablation_id, "dataset": dataset, "split": split, "changed_factor": comparison["changed_factor"], "arms": arm_manifests, "contract_provenance": provenance()})
    print(f"Built paired prompts for {ablation_id}: {len(targets)} targets; output={output}")


def run_pair(args: argparse.Namespace) -> None:
    prepared_manifest = json.loads((args.prepared / "prepared_manifest.json").read_text(encoding="utf-8"))
    if prepared_manifest["dataset"] != args.dataset or prepared_manifest["split"] != args.split:
        raise ValueError("Prepared dataset/split does not match requested ablation")
    for artifact, key in (("targets.jsonl", "targets_sha256"), ("sealed_labels.jsonl", "sealed_labels_sha256")):
        if sha256_file(args.prepared / artifact) != prepared_manifest[key]:
            raise ValueError(f"Prepared artifact changed after freeze: {artifact}")
    if prepared_manifest.get("graphs_sha256") and sha256_file(args.prepared / "graphs.jsonl") != prepared_manifest["graphs_sha256"]:
        raise ValueError("Prepared graph artifact changed after freeze")
    if args.split == "test" and not args.confirm_frozen_test:
        raise ValueError("Refusing test inference without --confirm-frozen-test; use validation for ablation selection")
    build_dir = args.output / "prompt_build"
    build_prompts(args.prepared, args.ablation_id, build_dir, allow_test=args.confirm_frozen_test, workers=args.retrieval_workers)
    enum_runner = HERE.parent / "infer_enum.py"
    pipeline_path = V3_SHARED / "pipeline.py"
    inference_dir_name = "inference_vertex_openai_v1"
    evaluation_dir_name = "evaluation_vertex_openai_v1"
    for arm in ("control", "treatment"):
        arm_dir = args.output / arm
        prompt_path = build_dir / arm / "prompts.jsonl"
        subprocess.run(
            [sys.executable, str(enum_runner), "--dataset", args.dataset, "--split", args.split,
             "--prompts", str(prompt_path), "--output", str(arm_dir / inference_dir_name),
             "--project", args.project, "--location", args.location],
            check=True,
        )
        subprocess.run(
            [sys.executable, str(pipeline_path), "evaluate", "--responses", str(arm_dir / inference_dir_name / "raw_responses.jsonl"),
             "--labels", str(args.prepared / "sealed_labels.jsonl"), "--output", str(arm_dir / evaluation_dir_name)],
            check=True,
        )
    subprocess.run(
        [sys.executable, str(HERE.parent / "compare_runs.py"),
         "--run", f"control={args.output / 'control' / evaluation_dir_name / 'predictions.jsonl'}",
         "--run", f"treatment={args.output / 'treatment' / evaluation_dir_name / 'predictions.jsonl'}",
         "--output", str(args.output / "comparison_vertex_openai_v1")],
        check=True,
    )
    print(f"Completed {args.ablation_id}; report: {args.output / 'comparison_vertex_openai_v1' / 'benchmark.md'}")


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Freeze targets/labels and reuse or generate exact-ID Joern graphs")
    prepare.add_argument("--dataset", choices=("devign", "reveal"), required=True)
    prepare.add_argument("--split", choices=("validation", "test"), default="validation")
    prepare.add_argument("--output", type=Path, required=True)
    prepare.add_argument("--limit", type=int, help="Use a fixed prefix for smoke tests; omit for the full split")
    prepare.add_argument("--include-gepa-seen-validation", dest="exclude_gepa_validation_ids", action="store_false", help="Do not exclude IDs GEPA used for validation-time prompt selection (not recommended)")
    prepare.set_defaults(exclude_gepa_validation_ids=True)
    prepare.add_argument("--graphs", type=Path, help="Existing JSONL graph artifact; IDs and source hashes are verified")
    prepare.add_argument("--joern-home", type=Path, help="Linux Joern installation; used only when --graphs is absent")
    prepare.add_argument("--joern-timeout", type=int, default=180)
    prepare.add_argument("--joern-workers", type=int, default=4)
    prepare.set_defaults(func=save_prepared)

    run = commands.add_parser("run", help="Build, enum-infer, evaluate, and compare one independent ablation pair")
    run.add_argument("--ablation-id", required=True)
    run.add_argument("--dataset", choices=("devign", "reveal"), required=True)
    run.add_argument("--split", choices=("validation", "test"), default="validation")
    run.add_argument("--prepared", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--project", required=True)
    run.add_argument("--location", required=True)
    run.add_argument("--retrieval-workers", type=int, default=4)
    run.add_argument("--confirm-frozen-test", action="store_true")
    run.set_defaults(func=run_pair)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    cli()
