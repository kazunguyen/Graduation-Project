"""GRACE baseline and one-improvement-at-a-time runners for Ablation_V2.

The baseline keeps the shared frozen contract, graph context and four-demo
budget, while disabling C1/C2/C3/C5/C6/C7/C8. Each Plus-Ci arm enables one
change; Plus-C6 also enables C5 because slicing only has meaning after graph
verbalization. C4 remains an evaluation metric in every arm.
"""
from __future__ import annotations

import heapq
import importlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

GRAPH_NODE_CAP = 40
GRAPH_EDGE_CAP = 60
ARM_SPECS: dict[str, dict[str, Any]] = {
    "grace_baseline": {
        "folder": "Grace-baseline",
        "addition": [],
        "control": "contract-controlled additions C1/C2/C3/C5/C6/C7/C8 disabled; original-style raw node/edge context; code-token Jaccard; four globally ranked demonstrations; not a faithful reproduction of the original retrieval stack",
    },
    "plus_c1": {
        "folder": "Plus-C1-tri-signal-retrieval",
        "addition": ["C1"],
        "control": "enable tri-signal code/call/guard Jaccard (0.55/0.30/0.15); all other additions disabled",
    },
    "plus_c2": {
        "folder": "Plus-C2-stratified-demos",
        "addition": ["C2"],
        "control": "select two demonstrations from each label class with code-token Jaccard; all other additions disabled",
    },
    "plus_c3": {
        "folder": "Plus-C3-gepa-prompt",
        "addition": ["C3"],
        "control": "use the frozen GEPA instruction; all other additions disabled",
    },
    "plus_c5": {
        "folder": "Plus-C5-graph-verbalization",
        "addition": ["C5"],
        "control": "verbalize the same whole-graph view with a fixed 40-node/60-edge cap; C6 slicing and all other additions disabled",
    },
    "plus_c6": {
        "folder": "Plus-C6-graph-slicing",
        "addition": ["C5", "C6"],
        "control": "enable GraphVerb plus the existing frozen sink-slice artifact; C5 is required for C6 to have an input",
        "dependency": "C6 requires C5; this arm is baseline+C5+C6, not a standalone C6 contrast",
    },
    "plus_c7": {
        "folder": "Plus-C7-security-cot",
        "addition": ["C7"],
        "control": "add the hidden security-aware source/sink/flow/guard instruction; all other additions disabled",
    },
    "plus_c8": {
        "folder": "Plus-C8-mmr-selection",
        "addition": ["C8"],
        "control": "use MMR over the shared label-blind top-50 pool, without class stratification; all other additions disabled",
    },
}

def _full_module(root: Path, dataset: str):
    full_dir = root / "Graduation-Project" / "Ablation_V2" / dataset.capitalize() / "Ablations" / "Full-cai-tien"
    if str(full_dir) not in sys.path:
        sys.path.insert(0, str(full_dir))
    import full_cai_tien_pipeline as full
    return importlib.reload(full)

def _enabled(arm: str) -> set[str]:
    return set(ARM_SPECS[arm]["addition"])

def _ranked(base: Any, target: dict[str, Any], train_features: list[tuple[dict[str, Any], dict[str, set[str]]]], use_hybrid: bool):
    target_features = base.features(target["code"])
    ranked = []
    for demo, demo_features in train_features:
        if demo["code_sha256"] == target["code_sha256"]:
            continue
        signals = {
            "code": base.jaccard(target_features["tokens"], demo_features["tokens"]),
            "call": base.jaccard(target_features["calls"], demo_features["calls"]),
            "guard": base.jaccard(target_features["guards"], demo_features["guards"]),
        }
        score = 0.55 * signals["code"] + 0.30 * signals["call"] + 0.15 * signals["guard"] if use_hybrid else signals["code"]
        ranked.append((score, demo, signals, demo_features))
    return ranked

def _top(items: list[tuple], count: int) -> list[tuple]:
    return heapq.nsmallest(count, items, key=lambda item: (-item[0], item[1]["record_id"]))

def _mmr_select(base: Any, candidates: list[tuple], count: int, label: int | None = None) -> list[tuple]:
    remaining = list(candidates)
    selected: list[tuple] = []
    while remaining and len(selected) < count:
        same_class = [item for item in selected if label is None or int(item[1]["sealed_label"]) == label]
        def score(item: tuple) -> float:
            diversity = 0.0 if not same_class else max(
                base.jaccard(item[3]["tokens"], other[3]["tokens"]) for other in same_class
            )
            return 0.6 * item[0] - 0.4 * diversity
        best = max(remaining, key=lambda item: (score(item), item[1]["record_id"]))
        selected.append(best)
        remaining.remove(best)
    return selected

def _retrieve_factory(base: Any, arm: str):
    enabled = _enabled(arm)
    def retrieve_one(target: dict[str, Any], train_features: list[tuple[dict[str, Any], dict[str, set[str]]]]) -> dict[str, Any]:
        ranked = _ranked(base, target, train_features, use_hybrid="C1" in enabled)
        initial = _top(ranked, 50)
        fallback: list[dict[str, Any]] = []
        selected: list[tuple] = []
        if "C2" in enabled:
            for label in (1, 0):
                candidates = [item for item in initial if int(item[1]["sealed_label"]) == label]
                if len(candidates) < 2:
                    fallback.append({"label": label, "reason": "initial_pool_lacks_class", "available": len(candidates)})
                    candidates = [item for item in ranked if int(item[1]["sealed_label"]) == label]
                if len(candidates) < 2:
                    raise ValueError(f"Train pool lacks two examples of label {label} for {target['record_id']}")
                selected.extend(_top(candidates, 2))
        elif "C8" in enabled:
            selected = _mmr_select(base, initial, 4)
        else:
            selected = _top(initial, 4)
        demos = [
            {"record_id": item[1]["record_id"], "label": int(item[1]["sealed_label"]), "code": item[1]["code"],
             "score": round(item[0], 8), "signals": item[2]}
            for item in selected
        ]
        if len(demos) != 4:
            raise RuntimeError(f"Expected four demonstrations for {target['record_id']}, got {len(demos)}")
        return {
            "record_id": target["record_id"], "retrieval_schema_version": f"single_add_{arm}_v1",
            "dataset": target.get("dataset"), "split": target.get("split"),
            "code": target["code"], "code_sha256": target["code_sha256"],
            "retrieval_method": "tri_signal_code_call_guard" if "C1" in enabled else "code_token_jaccard_baseline",
            "candidate_pool_size": 50, "per_class": 2 if "C2" in enabled else None,
            "initial_candidate_ids": [item[1]["record_id"] for item in initial],
            "retrieval_fallback": fallback, "selected_demos": demos,
        }
    return retrieve_one

def _graph_parts(cpg: dict[str, Any]) -> tuple[list[str], list[str]]:
    nodes = cpg.get("nodes", []) or []
    edges = cpg.get("edges", []) or []
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise TypeError(f"Unexpected CPG node/edge schema for {cpg.get('record_id')}")
    return [str(x) for x in nodes[:GRAPH_NODE_CAP]], [str(x) for x in edges[:GRAPH_EDGE_CAP]]

def _raw_graph(cpg: dict[str, Any]) -> str:
    nodes, edges = _graph_parts(cpg)
    if not nodes and not edges:
        return "JOERN GRAPH EVIDENCE: no readable nodes or edges for this target."
    return "NODE INFORMATION:\n" + "\n".join(nodes) + "\nEDGE INFORMATION:\n" + "\n".join(edges)

def _whole_graphverb(cpg: dict[str, Any]) -> str:
    nodes, edges = _graph_parts(cpg)
    if not nodes and not edges:
        return "Graph verbalization: no readable nodes or edges for this target."
    node_text = "; ".join(nodes) if nodes else "no nodes"
    edge_text = "; ".join(edges) if edges else "no edges"
    return f"Whole-graph verbalization (fixed cap; no slicing). Nodes: {node_text}. Edges: {edge_text}."

def _prompt_runner(base: Any, arm: str):
    enabled = _enabled(arm)
    def run_prompts(config, targets, retrieval_path, graphverb_rows, p, evaluation, output):
        template = p["prompt_template"].read_text(encoding="utf-8")
        if "C3" in enabled:
            instruction = p["gepa_instruction"].read_text(encoding="utf-8").strip()
            manifest = json.loads(p["gepa_manifest"].read_text(encoding="utf-8"))
            actual_hash = base.sha256_file(p["gepa_instruction"])
            if manifest.get("optimized_instruction_sha256") != actual_hash or manifest.get("test_used_for_optimization") is not False:
                raise ValueError("GEPA artifact failed provenance checks")
            instruction_source = "frozen_gepa_instruction"
        else:
            instruction = (p["contract"] / "prompt_goc_v1_legacy.txt").read_text(encoding="utf-8").strip()
            old_output = "output either 'Vulnerable' or 'Non-vulnerable'"
            new_output = "output either '1' (Vulnerable) or '0' (Non-vulnerable)"
            if old_output not in instruction:
                raise ValueError("Legacy instruction no longer matches the frozen prompt contract")
            instruction = instruction.replace(old_output, new_output)
            instruction_source = "contract_normalized_legacy_instruction"
        policy = evaluation["prompt_context_policy"]["truncation_policy"] | {"context_limit": evaluation["prompt_context_policy"]["context_limit"]}
        retrievals = {row["record_id"]: row for row in base.read_jsonl(retrieval_path)}
        cpg_rows = {row["record_id"]: row for row in base.read_jsonl(p["cpg"])}
        prompts = []
        for target in targets:
            row = retrievals[target["record_id"]]
            cpg = cpg_rows[target["record_id"]]
            if "C6" in enabled:
                graph, graph_view = graphverb_rows[target["record_id"]]["graphverb"], "frozen_sink_slice_graphverb"
            elif "C5" in enabled:
                graph, graph_view = _whole_graphverb(cpg), "whole_graph_graphverb_fixed_cap"
            else:
                graph, graph_view = _raw_graph(cpg), "raw_node_edge_context_fixed_cap"
            security = base.SECURITY_COT + "\n\n" if "C7" in enabled else ""
            prompt, truncation = base.fit_prompt(template, target["code"], graph, row["selected_demos"], security + instruction, policy)
            prompts.append({
                "record_id": target["record_id"], "dataset": config.dataset, "split": config.split,
                "code_sha256": target["code_sha256"], "prompt": prompt, "prompt_sha256": base.sha256_text(prompt),
                "selected_demos": row["selected_demos"], "graph_status": cpg.get("graph_status", "unknown"),
                "graph_view": graph_view, "retrieval_method": row["retrieval_method"],
                "instruction_source": instruction_source, "security_cot": "C7" in enabled,
                "single_addition": sorted(enabled), "prompt_truncation": truncation,
            })
        path = output / "prompts.jsonl"
        base.write_jsonl(path, prompts)
        base.write_json(output / "prompt_manifest.json", {
            "count": len(prompts), "template_sha256": base.sha256_file(p["prompt_template"]),
            "instruction_source": instruction_source, "security_cot": "C7" in enabled,
            "graph_view": prompts[0]["graph_view"] if prompts else "none",
            "context_limit": policy["context_limit"], "single_addition": sorted(enabled),
            "baseline_all_other_additions_disabled": True,
        })
        return path
    return run_prompts

def run_single_addition(config: Any, arm: str) -> dict[str, Any]:
    if arm not in ARM_SPECS:
        raise ValueError(f"Unknown arm: {arm}")
    dataset = str(config.dataset).capitalize()
    if dataset not in {"Devign", "Reveal"}:
        raise ValueError(f"Unsupported dataset: {config.dataset}")
    if dataset == "Reveal" and config.split != "test":
        raise ValueError("Reveal's available contract-controlled cohort is the frozen test split")
    base = _full_module(Path(config.root), dataset)
    spec = ARM_SPECS[arm]
    original_names = ["paths", "retrieve_one", "run_prompts", "RETRIEVAL_SCHEMA_VERSION"]
    if dataset == "Reveal":
        original_names += ["run_inference", "evaluate"]
    original = {name: getattr(base, name) for name in original_names}
    base_paths = base.paths
    def arm_paths(cfg):
        result = base_paths(cfg)
        result["output"] = result["grad"] / "Ablation_V2" / dataset / "Ablations" / spec["folder"] / cfg.split
        return result
    lock_handle = None
    lock_backend = None
    try:
        try:
            import fcntl as lock_backend
        except ImportError as exc:
            raise RuntimeError("Single-addition notebooks must run in WSL/Linux for cross-kernel locking") from exc
        lock_path = Path("/tmp/grace_reveal_ablation_runner.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_handle = lock_path.open("a+")
        print("Waiting for the shared Ablation_V2 notebook lock.", flush=True)
        lock_backend.flock(lock_handle.fileno(), lock_backend.LOCK_EX)
        print("Shared Ablation_V2 notebook lock acquired.", flush=True)
        if dataset == "Reveal":
            from ablation_runner import _evaluate_streaming, _run_inference_streaming
            base.run_inference = lambda cfg, prompts, evaluation, output: _run_inference_streaming(base, cfg, prompts, evaluation, output)
            base.evaluate = lambda responses, labels, output: _evaluate_streaming(base, responses, labels, output)
        base.paths = arm_paths
        base.retrieve_one = _retrieve_factory(base, arm)
        base.run_prompts = _prompt_runner(base, arm)
        base.RETRIEVAL_SCHEMA_VERSION = f"single_add_{arm}_v1"
        manifest = base.run_pipeline(config)
        manifest["pipeline"] = f"GRACE_{config.dataset}_baseline_plus_single_improvement"
        manifest["single_addition_arm"] = arm
        manifest["single_addition"] = spec["addition"]
        manifest["baseline_definition"] = "C1/C2/C3/C5/C6/C7/C8 disabled; C4 reported by the shared evaluator; same frozen target/model/parser/context contract; not a faithful reproduction of every original GRACE retrieval detail"
        manifest["control_definition"] = spec["control"]
        if spec.get("dependency"):
            manifest["dependency_note"] = spec["dependency"]
        manifest["improvements"] = {
            code: (f"ENABLED: {code}" if code in spec["addition"] else ("C4: metric reported for every arm" if code == "C4" else "DISABLED"))
            for code in ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8")
        }
        manifest["output_isolated"] = True
        manifest["inference_workers"] = max(1, int(getattr(config, "inference_workers", 10)))
        manifest["inference_execution_policy"] = "bounded concurrent Vertex requests; each completed response is fsynced before continuing"
        out = arm_paths(config)["output"]
        base.write_json(out / "single_addition_manifest.json", manifest)
        base.write_json(out / "full_cai_tien_manifest.json", manifest)
        return manifest
    finally:
        for name, value in original.items():
            setattr(base, name, value)
        if lock_handle is not None and lock_backend is not None:
            lock_backend.flock(lock_handle.fileno(), lock_backend.LOCK_UN)
            lock_handle.close()


def run_single_addition_inference(config: Any, arm: str) -> dict[str, Any]:
    """Resume Vertex inference/evaluation from prepared prompts without rerunning retrieval."""
    if arm not in ARM_SPECS:
        raise ValueError(f"Unknown arm: {arm}")
    dataset = str(config.dataset).capitalize()
    if dataset not in {"Devign", "Reveal"} or config.split != "test" or config.max_targets is not None:
        raise ValueError("Inference resume is limited to the complete frozen test cohort")
    base = _full_module(Path(config.root), dataset)
    spec = ARM_SPECS[arm]
    original = {name: getattr(base, name) for name in ("paths", "run_inference", "evaluate")}
    base_paths = base.paths

    def arm_paths(cfg):
        result = base_paths(cfg)
        result["output"] = result["grad"] / "Ablation_V2" / dataset / "Ablations" / spec["folder"] / cfg.split
        return result

    lock_handle = None
    lock_backend = None
    try:
        try:
            import fcntl as lock_backend
        except ImportError as exc:
            raise RuntimeError("Inference resume must run in WSL/Linux for cross-kernel locking") from exc
        lock_path = Path("/tmp/grace_reveal_ablation_runner.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_handle = lock_path.open("a+")
        print("Waiting for the shared Reveal ablation lock before resuming inference.", flush=True)
        lock_backend.flock(lock_handle.fileno(), lock_backend.LOCK_EX)
        print("Reveal ablation lock acquired; retrieval will not be rerun.", flush=True)
        base.paths = arm_paths
        if dataset == "Reveal":
            from ablation_runner import _evaluate_streaming, _iter_jsonl, _run_inference_streaming
            base.run_inference = lambda cfg, prompts, evaluation, output: _run_inference_streaming(base, cfg, prompts, evaluation, output)
            base.evaluate = lambda responses, labels, output: _evaluate_streaming(base, responses, labels, output)
            iter_jsonl = _iter_jsonl
        else:
            iter_jsonl = base.iter_jsonl
        p = arm_paths(config)
        evaluation, _ = base.load_contract(config, p)
        prompts_path = p["output"] / "prompts" / "prompts.jsonl"
        prompt_manifest_path = p["output"] / "prompts" / "prompt_manifest.json"
        if not prompts_path.is_file() or not prompt_manifest_path.is_file():
            raise FileNotFoundError("Prepared prompt artifacts are missing; run the preparation pipeline first")
        prompt_manifest = json.loads(prompt_manifest_path.read_text(encoding="utf-8"))
        if config.split == "test" and os.environ.get("ALLOW_TEST_AFTER_FREEZE") != "1":
            raise RuntimeError("Set ALLOW_TEST_AFTER_FREEZE=1 after freezing the ablation configuration")
        target_count = sum(1 for _ in iter_jsonl(p["targets"]))
        base.validate_fixed_test_manifest(config, p, target_count)
        prompt_count = sum(1 for _ in iter_jsonl(prompts_path))
        if prompt_manifest.get("count") != prompt_count or prompt_count != target_count:
            raise ValueError(f"Prepared prompt count does not match the fixed test cohort: {prompt_count}/{target_count}")
        response_path = base.run_inference(config, prompts_path, evaluation, p["output"] / "inference")
        metrics = base.evaluate(response_path, p["labels"], p["output"] / "evaluation")
        manifest = {
            "pipeline": f"GRACE_{config.dataset}_baseline_plus_single_improvement",
            "status": "complete", "dataset": config.dataset, "split": config.split,
            "target_count": target_count, "single_addition_arm": arm,
            "single_addition": spec["addition"], "control_definition": spec["control"],
            "baseline_definition": "C1/C2/C3/C5/C6/C7/C8 disabled; C4 reported by the shared evaluator; same frozen target/model/parser/context contract",
            "improvements": {
                code: (f"ENABLED: {code}" if code in spec["addition"] else ("C4: metric reported for every arm" if code == "C4" else "DISABLED"))
                for code in ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8")
            },
            "inference_workers": max(1, int(getattr(config, "inference_workers", 10))),
            "inference_checkpoint_policy": "append-and-fsync after each completed request; resumes by record_id+prompt_sha256",
            "artifacts": {
                "prompts": str(prompts_path), "responses": str(response_path),
                "retrievals": str(p["output"] / "retrieval" / "retrievals.jsonl"),
            },
            "evaluation": metrics,
            "config": base.asdict(config) | {"root": str(config.root)},
        }
        output = p["output"]
        base.write_json(output / "single_addition_manifest.json", manifest)
        base.write_json(output / "full_cai_tien_manifest.json", manifest)
        return manifest
    finally:
        for name, value in original.items():
            setattr(base, name, value)
        if lock_handle is not None and lock_backend is not None:
            lock_backend.flock(lock_handle.fileno(), lock_backend.LOCK_UN)
            lock_handle.close()
