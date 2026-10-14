"""Leave-one-improvement-out runners for the frozen Reveal GRACE test.

Each arm delegates invariant stages (contract audit, fixed test validation,
Vertex calling and strict evaluation) to the Full-cai-tien pipeline.  This
module installs one narrowly-scoped override at a time and writes every arm to
its own directory, so an ablation cannot overwrite the Full run.
"""
from __future__ import annotations

import heapq
import importlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any


ARM_SPECS: dict[str, dict[str, str]] = {
    "no_c1_hybrid_retrieval": {
        "disabled": "C1",
        "folder": "No-C1-hybrid-retrieval",
        "notebook": "no_c1_hybrid_retrieval_reveal.ipynb",
        "control": "code-token Jaccard relevance only; C2/C8 remain enabled",
    },
    "no_c2_stratified_demo_selection": {
        "disabled": "C2",
        "folder": "No-C2-stratified-demo-selection",
        "notebook": "no_c2_stratified_demo_selection_reveal.ipynb",
        "control": "label-blind common ranking, four demonstrations total; C8 remains enabled",
    },
    "no_c3_gepa_prompt_optimization": {
        "disabled": "C3",
        "folder": "No-C3-GEPA-prompt-optimization",
        "notebook": "no_c3_gepa_prompt_optimization_reveal.ipynb",
        "control": "frozen legacy prompt instruction replaces the GEPA instruction",
    },
    "no_c5_graph_verbalization": {
        "disabled": "C5",
        "folder": "No-C5-graph-verbalization",
        "notebook": "no_c5_graph_verbalization_reveal.ipynb",
        "control": "graph context omitted from prompts; CPG/GraphVerb are still audited",
    },
    "no_c6_graph_slicing": {
        "disabled": "C6",
        "folder": "No-C6-graph-slicing",
        "notebook": "no_c6_graph_slicing_reveal.ipynb",
        "control": "fixed-cap whole-CPG verbalization replaces the backward slice",
    },
    "no_c7_security_cot": {
        "disabled": "C7",
        "folder": "No-C7-security-cot",
        "notebook": "no_c7_security_cot_reveal.ipynb",
        "control": "the hidden source/sink-dataflow-guards reasoning instruction is omitted",
    },
    "no_c8_mmr_demo_selection": {
        "disabled": "C8",
        "folder": "No-C8-mmr-demo-selection",
        "notebook": "no_c8_mmr_demo_selection_reveal.ipynb",
        "control": "per-class relevance order replaces MMR; C2 remains enabled",
    },
}

FULL_CPG_NODE_CAP = 40
FULL_CPG_EDGE_CAP = 60


def _full_module(root: Path):
    full_dir = root / "Graduation-Project" / "Ablation_V2" / "Reveal" / "Ablations" / "Full-cai-tien"
    if str(full_dir) not in sys.path:
        sys.path.insert(0, str(full_dir))
    import full_cai_tien_pipeline as full
    return importlib.reload(full)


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


def _mmr_select(candidates: list[tuple], selected: list[tuple], count: int, per_class: int | None) -> list[tuple]:
    candidates = list(candidates)
    while candidates and len(selected) < count:
        chosen = selected if per_class is None else [item for item in selected if int(item[1]["sealed_label"]) == per_class]

        def mmr(item: tuple) -> float:
            diversity = 0.0 if not chosen else max(
                len(item[3]["tokens"] & other[3]["tokens"]) / len(item[3]["tokens"] | other[3]["tokens"])
                if (item[3]["tokens"] | other[3]["tokens"]) else 0.0
                for other in chosen
            )
            return 0.6 * item[0] - 0.4 * diversity

        best = max(candidates, key=lambda item: (mmr(item), item[1]["record_id"]))
        selected.append(best)
        candidates.remove(best)
    return selected


def _retrieve_factory(base: Any, arm: str):
    disable_c1 = arm == "no_c1_hybrid_retrieval"
    disable_c2 = arm == "no_c2_stratified_demo_selection"
    disable_c8 = arm == "no_c8_mmr_demo_selection"

    def retrieve_one(target: dict[str, Any], train_features: list[tuple[dict[str, Any], dict[str, set[str]]]]) -> dict[str, Any]:
        ranked = _ranked(base, target, train_features, use_hybrid=not disable_c1)
        initial = _top(ranked, 50)
        fallback: list[dict[str, int | str]] = []
        selected: list[tuple] = []

        if disable_c2:
            candidates = initial
            if len(candidates) < 4:
                fallback.append({"reason": "initial_pool_too_small", "available": len(candidates)})
                candidates = ranked
            if disable_c8:
                selected = _top(candidates, 4)
            else:
                selected = _mmr_select(candidates, selected, 4, None)
        else:
            for label in (1, 0):
                candidates = [item for item in initial if int(item[1]["sealed_label"]) == label]
                if len(candidates) < 2:
                    fallback.append({"label": label, "reason": "initial_pool_lacks_class", "available": len(candidates)})
                    candidates = [item for item in ranked if int(item[1]["sealed_label"]) == label]
                if len(candidates) < 2:
                    raise ValueError(f"Train pool lacks two examples of label {label} for {target['record_id']}")
                if disable_c8:
                    selected.extend(_top(candidates, 2))
                else:
                    _mmr_select(candidates, selected, len(selected) + 2, label)

        demos = [
            {"record_id": item[1]["record_id"], "label": int(item[1]["sealed_label"]), "code": item[1]["code"],
             "score": round(item[0], 8), "signals": item[2]}
            for item in selected
        ]
        if len(demos) != 4:
            raise RuntimeError(f"Ablation retrieval selected {len(demos)} demonstrations for {target['record_id']}")
        return {
            "record_id": target["record_id"], "retrieval_schema_version": f"{arm}_v1",
            "dataset": target.get("dataset", "reveal"), "split": target.get("split", "test"),
            "code": target["code"], "code_sha256": target["code_sha256"],
            "retrieval_method": "code_jaccard_control" if disable_c1 else "contract_tri_signal_jaccard_mmr",
            "candidate_pool_size": 50, "per_class": None if disable_c2 else 2,
            "initial_candidate_ids": [item[1]["record_id"] for item in initial],
            "retrieval_fallback": fallback, "selected_demos": demos,
        }

    return retrieve_one


def _whole_cpg_graphverb(cpg: dict[str, Any]) -> str:
    if not (cpg.get("node_count", 0) and cpg.get("edge_count", 0)):
        return "GRAPH UNAVAILABLE: Joern exported an empty PDG for this incomplete snippet."
    labels = cpg.get("node_labels", {})
    node_ids = sorted(labels, key=lambda value: (int(value) if str(value).isdigit() else str(value)))[:FULL_CPG_NODE_CAP]
    chosen = set(node_ids)
    node_lines = [f"- {node_id}: {labels[node_id]}" for node_id in node_ids]
    edge_lines = []
    for edge in cpg.get("edges", []):
        if isinstance(edge, dict):
            src, dst = str(edge.get("src")), str(edge.get("dst"))
            label = str(edge.get("label", ""))
        elif isinstance(edge, str):
            # Joern edge strings may be bare ``src -> dst`` or include a
            # bracketed label, e.g. ``src -> dst [DDG: arg]``.
            match = re.fullmatch(r"\s*(\S+)\s*->\s*(\S+?)(?:\s*\[(.*?)\])?\s*", edge)
            if match is None:
                raise ValueError(f"Unsupported CPG edge encoding: {edge[:160]!r}")
            src, dst, label = match.group(1), match.group(2), match.group(3) or ""
        else:
            raise TypeError(f"Unsupported CPG edge type: {type(edge).__name__}")
        if src in chosen and dst in chosen:
            edge_lines.append(f"- {src} -> {dst} [{label}]")
            if len(edge_lines) == FULL_CPG_EDGE_CAP:
                break
    return "WHOLE CPG VIEW (FIXED CAP; NO SINK SLICE)\nNODES:\n" + "\n".join(node_lines) + "\nEDGES:\n" + "\n".join(edge_lines)


def _prompt_runner(base: Any, arm: str):
    def run_prompts(config, targets, retrieval_path, graphverb_rows, p, evaluation, output):
        template = p["prompt_template"].read_text(encoding="utf-8")
        if arm == "no_c3_gepa_prompt_optimization":
            instruction = (p["contract"] / "prompt_goc_v1_legacy.txt").read_text(encoding="utf-8").strip()
            instruction_source = "frozen_legacy_prompt"
        else:
            instruction = p["gepa_instruction"].read_text(encoding="utf-8").strip()
            gepa_manifest = json.loads(p["gepa_manifest"].read_text(encoding="utf-8"))
            if gepa_manifest.get("optimized_instruction_sha256") != base.sha256_file(p["gepa_instruction"]) or gepa_manifest.get("test_used_for_optimization") is not False:
                raise ValueError("GEPA artifact failed provenance checks")
            instruction_source = "frozen_gepa_instruction"
        policy = evaluation["prompt_context_policy"]["truncation_policy"] | {"context_limit": evaluation["prompt_context_policy"]["context_limit"]}
        retrievals = {row["record_id"]: row for row in base.read_jsonl(retrieval_path)}
        cpg_rows = {row["record_id"]: row for row in base.read_jsonl(p["cpg"])} if arm == "no_c6_graph_slicing" else {}
        prompts = []
        for target in targets:
            row = retrievals[target["record_id"]]
            graph_row = graphverb_rows[target["record_id"]]
            if arm == "no_c5_graph_verbalization":
                graph, graph_view = "", "omitted"
            elif arm == "no_c6_graph_slicing":
                graph, graph_view = _whole_cpg_graphverb(cpg_rows[target["record_id"]]), "verbalized_whole_cpg_fixed_cap_v1"
            else:
                graph, graph_view = graph_row["graphverb"], graph_row.get("graph_view", "verbalized_backward_slice_v2")
            reasoning = "" if arm == "no_c7_security_cot" else base.SECURITY_COT + "\n\n"
            prompt, truncation = base.fit_prompt(template, target["code"], graph, row["selected_demos"], reasoning + instruction, policy)
            prompts.append({
                "record_id": target["record_id"], "dataset": config.dataset, "split": config.split,
                "code_sha256": target["code_sha256"], "prompt": prompt, "prompt_sha256": base.sha256_text(prompt),
                "selected_demos": row["selected_demos"], "graph_status": graph_row.get("graph_status", "unknown"),
                "graph_view": graph_view, "retrieval_method": row["retrieval_method"],
                "instruction_source": instruction_source, "security_cot": arm != "no_c7_security_cot",
                "prompt_truncation": truncation,
            })
        path = output / "prompts.jsonl"
        base.write_jsonl(path, prompts)
        base.write_json(output / "prompt_manifest.json", {
            "count": len(prompts), "template_sha256": base.sha256_file(p["prompt_template"]),
            "instruction_source": instruction_source, "security_cot": arm != "no_c7_security_cot",
            "graph_view": prompts[0]["graph_view"] if prompts else "none", "context_limit": policy["context_limit"],
            "disabled_improvement": ARM_SPECS[arm]["disabled"],
        })
        return path

    return run_prompts


def _iter_jsonl(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{line_number}") from exc


def _checkpoint_offsets(path: Path) -> dict[str, tuple[str, int]]:
    """Index compact offsets only; do not load prompt/response payloads into RAM."""
    offsets: dict[str, tuple[str, int]] = {}
    if not path.is_file():
        return offsets
    truncate_at: int | None = None
    file_size = path.stat().st_size
    with path.open("rb") as handle:
        while True:
            offset = handle.tell()
            line = handle.readline()
            if not line:
                break
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                if handle.tell() == file_size:
                    truncate_at = offset  # discard only a torn final checkpoint row
                    break
                raise ValueError(f"Corrupt non-final checkpoint row at byte {offset}: {path}")
            if handle.tell() == file_size and not line.endswith(b"\n"):
                truncate_at = offset  # a valid but unterminated tail cannot be safely appended to
                break
            record_id, prompt_hash = row.get("record_id"), row.get("prompt_sha256")
            if record_id and prompt_hash:
                # Last checkpoint entry wins if this record was re-inferred
                # after its prompt hash changed.
                offsets[record_id] = (prompt_hash, offset)
    if truncate_at is not None:
        with path.open("r+b") as handle:
            handle.truncate(truncate_at)
    return offsets


def _run_inference_streaming(base: Any, config: Any, prompts_path: Path,
                             evaluation: dict[str, Any], output: Path) -> Path:
    """Run bounded parallel Vertex requests with per-record durable resume."""
    project, location = os.environ.get("VERTEX_PROJECT"), os.environ.get("VERTEX_LOCATION")
    if not project or not location:
        raise RuntimeError("Set VERTEX_PROJECT and VERTEX_LOCATION before inference")
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError("google-genai is required for Vertex inference") from exc

    output.mkdir(parents=True, exist_ok=True)
    response_path = output / "raw_responses.jsonl"
    checkpoint = output / "raw_responses.checkpoint.jsonl"
    checkpoint_offsets = _checkpoint_offsets(checkpoint)
    model = evaluation["backbone_llm"]["model"]
    provider = evaluation["backbone_llm"]["provider"]
    inf = evaluation["inference_config"]
    generation = types.GenerateContentConfig(
        temperature=float(inf["temperature"]), seed=int(inf["seed"]),
        max_output_tokens=int(inf["max_tokens"]),
    )
    attempts_match = re.search(r"max_attempts=(\d+)", str(inf["retry_policy"]))
    delay_match = re.search(r"exponential_backoff=(\d+)s\.\.(\d+)s", str(inf["retry_policy"]))
    if not attempts_match or not delay_match:
        raise ValueError("Unsupported retry policy in Reveal contract")
    max_attempts, initial_delay, max_delay = map(int, (attempts_match.group(1), delay_match.group(1), delay_match.group(2)))
    total = sum(1 for _ in _iter_jsonl(prompts_path))
    worker_count = max(1, int(getattr(config, "inference_workers", 10)))
    max_in_flight = 2 * worker_count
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
                raw = client.models.generate_content(
                    model=model, contents=prompt["prompt"], config=generation,
                ).text or ""
                error = None
                break
            except Exception as exc:
                error = repr(exc)
                if attempt < max_attempts:
                    time.sleep(min(max_delay, initial_delay * (2 ** (attempt - 1))))
        return {
            "record_id": prompt["record_id"], "code_sha256": prompt.get("code_sha256"),
            "prompt_sha256": prompt["prompt_sha256"], "raw_response": raw,
            "request_status": "ok" if error is None else "invalid_exhausted",
            "request_error": error, "attempts": attempts, "model": model,
            "provider": provider, "temperature": inf["temperature"],
            "seed": inf["seed"], "max_tokens": inf["max_tokens"],
        }

    prompt_iter = iter(_iter_jsonl(prompts_path))
    futures: dict[Any, dict[str, Any]] = {}
    submitted = completed = skipped = 0
    exhausted = False
    with checkpoint.open("ab") as checkpoint_handle:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            while futures or not exhausted:
                while not exhausted and len(futures) < max_in_flight:
                    try:
                        prompt = next(prompt_iter)
                    except StopIteration:
                        exhausted = True
                        break
                    previous = checkpoint_offsets.get(prompt["record_id"])
                    if previous and previous[0] == prompt["prompt_sha256"]:
                        skipped += 1
                        continue
                    futures[executor.submit(infer_one, prompt)] = prompt
                    submitted += 1
                if not futures:
                    continue
                done, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in done:
                    prompt = futures.pop(future)
                    row = future.result()
                    encoded_row = (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
                    checkpoint_handle.write(encoded_row)
                    checkpoint_handle.flush()
                    os.fsync(checkpoint_handle.fileno())
                    checkpoint_offsets[prompt["record_id"]] = (
                        prompt["prompt_sha256"], checkpoint_handle.tell() - len(encoded_row),
                    )
                    completed += 1
                    if completed % 10 == 0 or len(checkpoint_offsets) == total:
                        print(f"inference checkpointed: {len(checkpoint_offsets)}/{total}; new={completed}; resumed={skipped}", flush=True)
    print(f"inference requests finished: new={submitted}; resumed={skipped}; workers={worker_count}", flush=True)

    # Stream a prompt-ordered final response file. The temporary file is
    # atomically promoted, so an interrupted finalize can be retried safely.
    temporary = response_path.with_name(response_path.name + ".tmp")
    with checkpoint.open("rb") as checkpoint_handle, temporary.open("w", encoding="utf-8", newline="\n") as response_handle:
        for prompt in _iter_jsonl(prompts_path):
            record_id = prompt["record_id"]
            indexed = checkpoint_offsets.get(record_id)
            if not indexed or indexed[0] != prompt["prompt_sha256"]:
                raise RuntimeError(f"No matching durable inference response for {record_id}")
            checkpoint_handle.seek(indexed[1])
            row = json.loads(checkpoint_handle.readline())
            response_handle.write(json.dumps({**prompt, **row}, ensure_ascii=False, sort_keys=True) + "\n")
        response_handle.flush()
        os.fsync(response_handle.fileno())
    os.replace(temporary, response_path)
    return response_path


def _evaluate_streaming(base: Any, responses_path: Path, labels_path: Path,
                        output: Path) -> dict[str, Any]:
    """Compute the same metrics without retaining all responses/predictions."""
    labels = {row["record_id"]: int(row["sealed_label"]) for row in base.read_jsonl(labels_path)}
    output.mkdir(parents=True, exist_ok=True)
    predictions_path = output / "predictions.jsonl"
    tp = tn = fp = fn = invalid = total = 0
    with predictions_path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in _iter_jsonl(responses_path):
            record_id = row["record_id"]
            if record_id not in labels:
                raise ValueError(f"Response has no sealed label: {record_id}")
            label = labels[record_id]
            prediction = base.parse_prediction(row.get("raw_response", ""))
            item = {"record_id": record_id, "sealed_label": label, "prediction": prediction,
                    "raw_response": row.get("raw_response", ""), "request_status": row.get("request_status")}
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
            total += 1
            if prediction is None:
                invalid += 1
            elif prediction == 1 and label == 1:
                tp += 1
            elif prediction == 0 and label == 0:
                tn += 1
            elif prediction == 1:
                fp += 1
            else:
                fn += 1

    valid = total - invalid
    precision = base.ratio(tp, tp + fp)
    recall = base.ratio(tp, tp + fn)
    specificity = base.ratio(tn, tn + fp)
    denominator = (tp + fp) * (tp + fn) * (tn + fp) * (tn + fn)
    metrics = {
        "n_responses": total, "n_valid": valid, "n_invalid": invalid,
        "invalid_rate": base.ratio(invalid, total),
        "confusion_matrix": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        "accuracy_valid": base.ratio(tp + tn, valid), "precision": precision,
        "recall": recall,
        "f1": None if precision is None or recall is None or precision + recall == 0 else 2 * precision * recall / (precision + recall),
        "balanced_accuracy": None if recall is None or specificity is None else (recall + specificity) / 2,
        "mcc": None if denominator == 0 else (tp * tn - fp * fn) / (denominator ** 0.5),
        "predicted_vulnerable_rate_valid": base.ratio(tp + fp, valid),
    }
    base.write_json(output / "evaluation.json", metrics)
    return metrics


def _exclusive_ablation_lock(root: Path):
    """Serialize Reveal ablation runs across notebook kernels to cap peak RAM."""
    try:
        import fcntl
    except ImportError as exc:
        raise RuntimeError("Reveal ablations must run in WSL/Linux for the cross-notebook memory lock") from exc
    # Keep the lock on WSL's Linux filesystem so flock works consistently
    # across kernels even when the project itself lives on /mnt/c.
    lock_path = Path("/tmp/grace_reveal_ablation_runner.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+")
    print("Waiting for the Reveal ablation memory lock; only one arm runs at a time.", flush=True)
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    print("Reveal ablation lock acquired.", flush=True)
    return handle, fcntl


def run_ablation(config: Any, arm: str) -> dict[str, Any]:
    """Run exactly one leave-one-improvement-out Reveal arm."""
    if arm not in ARM_SPECS:
        raise ValueError(f"Unknown ablation arm: {arm}")
    if config.dataset != "reveal" or config.split != "test" or config.max_targets is not None:
        raise ValueError("Ablation notebooks are frozen for the complete Reveal test cohort only")
    lock_handle, fcntl = _exclusive_ablation_lock(Path(config.root))
    try:
        base = _full_module(Path(config.root))
        spec = ARM_SPECS[arm]
        original = {name: getattr(base, name) for name in ("paths", "retrieve_one", "run_prompts", "run_inference", "evaluate", "RETRIEVAL_SCHEMA_VERSION")}
        base_paths = base.paths

        def arm_paths(cfg):
            result = base_paths(cfg)
            result["output"] = result["grad"] / "Ablation_V2" / "Reveal" / "Ablations" / spec["folder"] / cfg.split
            return result

        try:
            base.paths = arm_paths
            base.retrieve_one = _retrieve_factory(base, arm)
            base.run_prompts = _prompt_runner(base, arm)
            base.run_inference = lambda cfg, prompts, evaluation, output: _run_inference_streaming(base, cfg, prompts, evaluation, output)
            base.evaluate = lambda responses, labels, output: _evaluate_streaming(base, responses, labels, output)
            base.RETRIEVAL_SCHEMA_VERSION = f"{arm}_v1"
            manifest = base.run_pipeline(config)
            manifest["pipeline"] = f"GRACE_reveal_{arm}"
            manifest["disabled_improvement"] = spec["disabled"]
            manifest["ablation_control"] = spec["control"]
            manifest["output_isolated_from_full"] = True
            manifest["inference_checkpoint_policy"] = "append-and-fsync-after-each-record; resume by record_id+prompt_sha256"
            manifest["ablation_concurrency_policy"] = "cross-kernel exclusive lock; one Reveal ablation arm at a time"
            manifest["improvements"][spec["disabled"]] = f"DISABLED: {spec['control']}"
            output = arm_paths(config)["output"]
            base.write_json(output / "full_cai_tien_manifest.json", manifest)
            base.write_json(output / "ablation_manifest.json", manifest)
            return manifest
        finally:
            for name, value in original.items():
                setattr(base, name, value)
    finally:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        lock_handle.close()
