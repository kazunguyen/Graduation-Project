"""Executable, contract-locked core shared by the V3/V4 GRACE reimplementations."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import multiprocessing as mp
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
# V4 reuses this engine but points this variable at its own contract runtime.
PROJECT_ROOT = Path(os.environ.get("GRACE_PROJECT_ROOT", str(HERE.parents[2]))).resolve()
GRADUATION_ROOT = PROJECT_ROOT.parent
DELTA_SHARED = GRADUATION_ROOT / "Grace-with-filters-v2" / "[src]" / "_shared"
DELTA_EVALUATOR = GRADUATION_ROOT / "Grace-with-filters-v2" / "[src]" / "06_evaluation" / "code" / "evaluate_predictions.py"
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(PROJECT_ROOT / "[src]" / "_shared"))
sys.path.insert(0, str(DELTA_SHARED))
from contract_runtime import provenance, run_config  # noqa: E402
from delta_common import binary_metrics, calls, guards, identifiers, jaccard, load_targets, read_jsonl, write_json, write_jsonl  # noqa: E402
from checkpointing import JsonlCheckpoint, stage_fingerprint  # noqa: E402


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def make_checkpoint(args: argparse.Namespace, stage: str, settings: dict[str, Any], inputs: list[Path]) -> JsonlCheckpoint:
    fingerprint, material = stage_fingerprint(stage, settings, inputs, HERE)
    checkpoint = JsonlCheckpoint(args.output, stage, fingerprint, material)
    print(f"{stage} checkpoint: resuming {len(checkpoint.rows)} records; file={checkpoint.path}", flush=True)
    return checkpoint


def public_targets(dataset: str, split: str, limit: int | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows = load_targets(dataset, split, limit, include_sealed_label=True)
    public = [{key: value for key, value in row.items() if key != "sealed_label"} for row in rows]
    labels = [{"record_id": row["record_id"], "sealed_label": row["sealed_label"], "dataset": dataset, "split": split} for row in rows]
    return public, labels


def stage_targets(args: argparse.Namespace) -> None:
    run_config(args.dataset, args.split)
    public, labels = public_targets(args.dataset, args.split, args.limit)
    write_jsonl(args.output / "targets.jsonl", public)
    write_jsonl(args.output / "sealed_labels.jsonl", labels)
    write_json(args.output / "manifest.json", {"dataset": args.dataset, "split": args.split, "count": len(public), "provenance": provenance()})


def features(code: str) -> dict[str, set[str]]:
    return {"tokens": identifiers(code), "calls": calls(code), "guards": set(guards(code))}


_RETRIEVAL_TRAIN_FEATURES: list[tuple[dict[str, Any], dict[str, set[str]]]] = []
_RETRIEVAL_SETTINGS: dict[str, Any] = {}


def _retrieve_one(target: dict[str, Any]) -> dict[str, Any]:
    """Compute one target's unchanged retrieval rule using inherited cached train features."""
    target_features = features(target["code"])
    ranked: list[tuple[float, dict[str, Any], dict[str, float], dict[str, set[str]]]] = []
    for demo, demo_features in _RETRIEVAL_TRAIN_FEATURES:
        if demo["code_sha256"] == target["code_sha256"]:
            continue
        parts = {
            "code": jaccard(target_features["tokens"], demo_features["tokens"]),
            "call": jaccard(target_features["calls"], demo_features["calls"]),
            "guard": jaccard(target_features["guards"], demo_features["guards"]),
        }
        score = 0.55 * parts["code"] + 0.30 * parts["call"] + 0.15 * parts["guard"]
        ranked.append((score, demo, parts, demo_features))
    ranked.sort(key=lambda item: (-item[0], item[1]["record_id"]))
    initial = ranked[:_RETRIEVAL_SETTINGS["pool_size"]]
    selected: list[tuple[float, dict[str, Any], dict[str, float], dict[str, set[str]]]] = []
    fallback: list[dict[str, Any]] = []
    per_class = _RETRIEVAL_SETTINGS["per_class"]
    selector = _RETRIEVAL_SETTINGS["selector"]

    if selector == "stratified":
        for label in (1, 0):
            members = [item for item in initial if item[1]["sealed_label"] == label]
            if len(members) < per_class:
                fallback.append({"label": label, "reason": "initial_pool_lacks_class", "available": len(members)})
                members = [item for item in ranked if item[1]["sealed_label"] == label]
            selected.extend(members[:per_class])
    else:  # C8 MMR: diversity within the same fixed initial candidate pool.
        for label in (1, 0):
            candidates = [item for item in initial if item[1]["sealed_label"] == label]
            if len(candidates) < per_class:
                fallback.append({"label": label, "reason": "initial_pool_lacks_class", "available": len(candidates)})
                candidates = [item for item in ranked if item[1]["sealed_label"] == label]
            while candidates and len([item for item in selected if item[1]["sealed_label"] == label]) < per_class:
                chosen = [chosen_item for chosen_item in selected if chosen_item[1]["sealed_label"] == label]

                def mmr(item: tuple[float, dict[str, Any], dict[str, float], dict[str, set[str]]]) -> float:
                    similarity = item[0]
                    diversity = 0.0 if not chosen else max(
                        jaccard(item[3]["tokens"], other[3]["tokens"]) for other in chosen
                    )
                    return 0.6 * similarity - 0.4 * diversity

                best = max(candidates, key=lambda item: (mmr(item), item[1]["record_id"]))
                selected.append(best)
                candidates.remove(best)

    demos = [
        {"record_id": demo["record_id"], "label": demo["sealed_label"], "code": demo["code"], "score": round(score, 8), "signals": signals}
        for score, demo, signals, _ in selected
    ]
    return {
        **target,
        "retrieval_method": f"{_RETRIEVAL_SETTINGS['variant']}_{selector}",
        "initial_candidate_ids": [demo[1]["record_id"] for demo in initial],
        "selected_demos": demos,
        "fallback": fallback,
    }


def _migrate_known_single_worker_checkpoint(
    checkpoint: JsonlCheckpoint,
    targets: list[dict[str, Any]],
    settings: dict[str, Any],
) -> int:
    """Migrate only the known pre-parallel V4 checkpoint with identical inputs/settings."""
    legacy_code_sha256 = "6abc85d0eceb10388632f03c76e17d41570846ef90c9f4d851de0c116adba1c9"
    if checkpoint.rows:
        return 0
    expected_ids = {row["record_id"] for row in targets}
    expected_code_hashes = {row["record_id"]: row.get("code_sha256") for row in targets}
    compatible_settings = {key: value for key, value in settings.items() if key != "workers"}
    for progress_path in sorted(checkpoint.directory.glob("retrievals.checkpoint.*.progress.json")):
        if progress_path == checkpoint.progress_path:
            continue
        try:
            progress = json.loads(progress_path.read_text(encoding="utf-8"))
            material = progress.get("fingerprint_material", {})
            if (
                material.get("stage") != "retrievals"
                or material.get("stage_code_sha256") != legacy_code_sha256
                or material.get("settings") != compatible_settings
                or material.get("inputs") != checkpoint.material.get("inputs")
            ):
                continue
            old_path = Path(progress["checkpoint_file"])
            raw_lines = old_path.read_bytes().splitlines()
            old_rows = [json.loads(line) for line in raw_lines if line.strip()]
        except (OSError, KeyError, TypeError, json.JSONDecodeError):
            continue
        ids = [row.get("record_id") for row in old_rows]
        if (
            not old_rows
            or len(ids) != len(set(ids))
            or any(record_id not in expected_ids for record_id in ids)
            or any(row.get("retrieval_method") != f"{settings['variant']}_{settings['selector']}" for row in old_rows)
            or any(row.get("code_sha256") != expected_code_hashes[row["record_id"]] for row in old_rows)
        ):
            continue
        for row in old_rows:
            checkpoint.append(row)
        print(
            f"Migrated {len(old_rows)} records from the verified legacy checkpoint "
            f"({material['stage_code_sha256'][:12]}); old checkpoint retained.",
            flush=True,
        )
        return len(old_rows)
    return 0


def stage_retrieve(args: argparse.Namespace) -> None:
    config = run_config(args.dataset, args.split)
    targets = list(read_jsonl(args.targets))
    for target in targets:
        if "sealed_label" in target or "label" in target:
            raise ValueError("Target labels reached retrieval input")
    train = load_targets(args.dataset, "train", include_sealed_label=True)
    pool_size = int(config["retrieval_pool"]["candidate_pool_size"])
    per_class = args.per_class
    workers = max(1, int(args.workers))
    settings = {"dataset": args.dataset, "split": args.split, "variant": args.variant, "selector": args.selector, "per_class": per_class, "candidate_pool_size": pool_size, "workers": workers, "contract": provenance()}
    checkpoint = make_checkpoint(args, "retrievals", settings, [args.targets])
    _migrate_known_single_worker_checkpoint(checkpoint, targets, settings)
    _RETRIEVAL_SETTINGS.update({"pool_size": pool_size, "per_class": per_class, "selector": args.selector, "variant": args.variant})
    if not _RETRIEVAL_TRAIN_FEATURES:
        print(f"Precomputing features once for {len(train)} train demonstrations...", flush=True)
        _RETRIEVAL_TRAIN_FEATURES.extend((demo, features(demo["code"])) for demo in train)

    pending = [target for target in targets if target["record_id"] not in checkpoint.rows]
    print(f"Retrieval workers: {workers}; pending targets: {len(pending)}; cached train features: {len(_RETRIEVAL_TRAIN_FEATURES)}", flush=True)
    if workers == 1:
        results = map(_retrieve_one, pending)
        for index, result in enumerate(results, start=1):
            checkpoint.append(result)
            if index % 100 == 0:
                print(f"retrieve checkpoint: {len(checkpoint.rows)}/{len(targets)}", flush=True)
    else:
        if "fork" not in mp.get_all_start_methods():
            raise RuntimeError("Four-process retrieval requires the Linux fork start method used by the WSL environment.")
        chunk_size = max(1, len(pending) // (workers * 8))
        with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("fork")) as executor:
            results = executor.map(_retrieve_one, pending, chunksize=chunk_size)
            for index, result in enumerate(results, start=1):
                checkpoint.append(result)
                if index % 100 == 0:
                    print(f"retrieve checkpoint: {len(checkpoint.rows)}/{len(targets)}", flush=True)
    count = checkpoint.finalize(args.output / "retrievals.jsonl", (target["record_id"] for target in targets))
    write_json(args.output / "retrieval_manifest.json", {"count": count, "dataset": args.dataset, "split": args.split, "selector": args.selector, "per_class": per_class, "candidate_pool_size": pool_size, "workers": workers, "checkpoint_file": str(checkpoint.path), "provenance": provenance()})


def command(binary: Path, args: list[str]) -> list[str]:
    return [str(binary), *args] if binary.suffix != ".bat" else ["cmd", "/c", str(binary), *args]


def parse_dot(directory: Path) -> tuple[list[str], list[str]]:
    labels: dict[str, str] = {}
    edges: list[tuple[str, str]] = []
    for dot in directory.glob("*.dot"):
        for line in dot.read_text(encoding="utf-8", errors="replace").splitlines():
            node = re.search(r'^\s*"?([^"\s]+)"?\s*\[label\s*=\s*"(.*)"', line)
            edge = re.search(r'"?([^"\s]+)"?\s*->\s*"?([^"\s]+)"?', line)
            if node:
                labels[node.group(1)] = node.group(2).replace(r'\n', " ")[:400]
            elif edge:
                edges.append((edge.group(1), edge.group(2)))
    nodes = [f"{key}: {value}" for key, value in sorted(labels.items())]
    rendered_edges = [f"{left} -> {right}" for left, right in edges]
    return nodes, rendered_edges


def export_one_graph(target: dict[str, Any], output_root: Path, joern: Path, timeout: int) -> dict[str, Any]:
    parse_bin, export_bin = joern / "joern-parse", joern / "joern-export"
    card_dir = output_root / sha(target["record_id"])[:24]; card_dir.mkdir(parents=True, exist_ok=True)
    source, cpg, dot = card_dir / "target.c", card_dir / "target.bin", card_dir / "pdg"
    # A stopped Joern invocation can leave incomplete per-target artifacts.
    if cpg.exists(): cpg.unlink()
    if dot.exists(): shutil.rmtree(dot)
    source.write_text(target["code"], encoding="utf-8")
    result: dict[str, Any] = {"record_id": target["record_id"], "code_sha256": target["code_sha256"], "graph_status": "failed", "nodes": [], "edges": []}
    try:
        first = subprocess.run(command(parse_bin, [str(source), "--output", str(cpg)]), capture_output=True, text=True, timeout=timeout)
        second = subprocess.run(command(export_bin, ["--repr", "pdg", "--out", str(dot), str(cpg)]), capture_output=True, text=True, timeout=timeout) if first.returncode == 0 else None
        if second and second.returncode == 0:
            nodes, edges = parse_dot(dot)
            if nodes or edges:
                result.update({"graph_status": "joern_exported", "nodes": nodes, "edges": edges})
            else:
                result.update({"graph_status": "joern_exported_empty", "graph_empty": True, "nodes": [], "edges": [], "error": "Joern successfully exported an empty PDG"})
        else:
            result["error"] = (second.stderr if second else first.stderr)[-2000:]
    except Exception as exc:
        result["error"] = repr(exc)
    return result


def stage_graphs(args: argparse.Namespace) -> None:
    targets = list(read_jsonl(args.targets))
    joern = args.joern_home
    parse_bin, export_bin = joern / "joern-parse", joern / "joern-export"
    if not parse_bin.exists() or not export_bin.exists():
        raise FileNotFoundError("Expected Linux Joern with joern-parse and joern-export under --joern-home")
    graph_path = args.output / "graphs.jsonl"
    prior = {row["record_id"]: row for row in read_jsonl(graph_path)} if graph_path.is_file() else {}
    empty_export_error = "Joern exported no readable PDG dot content"
    successful_statuses = {"joern_exported", "joern_exported_empty"}
    pending = [
        target for target in targets
        if prior.get(target["record_id"], {}).get("code_sha256") != target["code_sha256"]
        or (
            prior.get(target["record_id"], {}).get("graph_status") not in successful_statuses
            and prior.get(target["record_id"], {}).get("error") != empty_export_error
        )
    ]
    with ThreadPoolExecutor(max_workers=args.workers, thread_name_prefix="joern") as executor:
        fresh = list(executor.map(lambda target: export_one_graph(target, args.output / "cpg", joern, args.timeout), pending))
    merged = {**prior, **{row["record_id"]: row for row in fresh}}
    for row in merged.values():
        if row.get("error") == empty_export_error:
            row.update({"graph_status": "joern_exported_empty", "graph_empty": True, "nodes": [], "edges": []})
    count = write_jsonl(graph_path, (merged[target["record_id"]] for target in targets))
    status_counts: dict[str, int] = {}
    for row in merged.values():
        status = row.get("graph_status", "missing")
        status_counts[status] = status_counts.get(status, 0) + 1
    write_json(args.output / "graph_manifest.json", {"count": count, "reused_count": len(targets) - len(pending), "new_count": len(pending), "status_counts": status_counts, "joern_workers": args.workers, "joern_home": str(joern), "provenance": provenance()})


def graph_text(graph: dict[str, Any], view: str, code: str) -> str:
    if graph.get("graph_status") == "joern_exported_empty" or (
        graph.get("graph_status") == "failed"
        and graph.get("error") == "Joern exported no readable PDG dot content"
    ):
        return "JOERN PDG STATUS: successful export, but no readable graph nodes or edges were produced. Graph evidence is empty for this target."
    if graph.get("graph_status") != "joern_exported":
        raise ValueError(f"No admissible Joern graph for {graph.get('record_id')}")
    nodes, edges = graph.get("nodes", []), graph.get("edges", [])
    if view == "raw":
        return "NODES:\n" + "\n".join(nodes[:25]) + "\nEDGES:\n" + "\n".join(edges[:25])
    sinks = [node for node in nodes if re.search(r"\b(memcpy|strcpy|sprintf|malloc|free|read|write|copy)\b", node, re.I)]
    if view in {"slice", "verbalized_slice"}:
        kept = sinks or nodes[:25]
        if view == "slice":
            return "BACKWARD-SLICE CANDIDATES:\n" + "\n".join(kept[:25]) + "\nEDGES:\n" + "\n".join(edges[:25])
        return "Graph verbalization of the backward-slice candidates: " + ("; ".join(kept[:10]) if kept else "no candidate node found") + "."
    return "Graph verbalization: the PDG has " + str(len(nodes)) + " nodes and " + str(len(edges)) + " edges. Security-relevant operations: " + ("; ".join(sinks[:10]) if sinks else "no named sink found") + "."


def fit_prompt_context(
    target_code: str,
    graph: str,
    demo_codes: list[tuple[str, str]],
    target_max_chars: int,
    demo_max_chars: int,
    context_limit: int,
    instruction: str,
) -> tuple[str, dict[str, Any]]:
    """Render within the contract's character budget, truncating content prefixes only."""
    task = f"TASK\n{instruction}\nThe final non-empty line must be exactly 1 for vulnerable or 0 for non-vulnerable."

    def render(target: str, graph_content: str, demos: list[str]) -> str:
        rendered_demos = "\n\n".join(
            f"DEMO label={label}\n{code}" for label, code in demos
        )
        return (
            f"TARGET CODE\n{target}\n\nGRAPH CONTEXT\n{graph_content}"
            f"\n\nREFERENCE DEMONSTRATIONS\n{rendered_demos}\n\n{task}"
        )

    target = target_code[:target_max_chars]
    graph_content = graph
    demos = [(label, code[:demo_max_chars]) for label, code in demo_codes]
    prompt = render(target, graph_content, demos)
    # Keep graph evidence whenever possible. First reduce the longest demo-code
    # prefixes evenly by need; only then trim graph text, and target code last.
    while len(prompt) > context_limit and any(code for _, code in demos):
        overflow = len(prompt) - context_limit
        index = max(range(len(demos)), key=lambda i: len(demos[i][1]))
        label, code = demos[index]
        reduction = min(len(code), overflow)
        demos[index] = (label, code[: len(code) - reduction])
        prompt = render(target, graph_content, demos)

    if len(prompt) > context_limit:
        overflow = len(prompt) - context_limit
        cut = min(len(graph_content), overflow)
        graph_content = graph_content[: len(graph_content) - cut]
        prompt = render(target, graph_content, demos)

    if len(prompt) > context_limit:
        overflow = len(prompt) - context_limit
        target = target[: max(0, len(target) - overflow)]
        prompt = render(target, graph_content, demos)
    if len(prompt) > context_limit:
        raise ValueError(
            f"Prompt scaffold alone exceeds shared context limit: "
            f"{len(prompt)} > {context_limit} characters"
        )

    truncation = {
        "unit": "characters",
        "context_limit": context_limit,
        "prompt_chars": len(prompt),
        "target_chars_original": len(target_code),
        "target_chars_after_policy_cap": min(len(target_code), target_max_chars),
        "target_chars_used": len(target),
        "graph_chars_original": len(graph),
        "graph_chars_used": len(graph_content),
        "demo_chars_original": [len(code) for _, code in demo_codes],
        "demo_chars_after_policy_cap": [min(len(code), demo_max_chars) for _, code in demo_codes],
        "demo_chars_used": [len(code) for _, code in demos],
    }
    return prompt, truncation


def stage_prompts(args: argparse.Namespace) -> None:
    config = run_config(args.dataset, args.split)
    graphs = {row["record_id"]: row for row in read_jsonl(args.graphs)}
    limits = config["prompt_context_policy"]["truncation_policy"]
    context_limit = int(config["prompt_context_policy"]["context_limit"])
    retrieval_rows = list(read_jsonl(args.retrievals))
    instruction_sha = sha(args.instruction_file.read_text(encoding="utf-8")) if args.instruction_file else None
    checkpoint = make_checkpoint(args, "prompts", {"dataset": args.dataset, "split": args.split, "variant": args.variant, "graph_view": args.graph_view, "selector": args.selector, "instruction_sha256": instruction_sha, "context_limit": context_limit, "truncation_policy": limits, "contract": provenance()}, [args.retrievals, args.graphs, *([args.instruction_file] if args.instruction_file else [])])
    def rows():
        completed = len(checkpoint.rows)
        for row in retrieval_rows:
            if row["record_id"] in checkpoint.rows:
                continue
            if "sealed_label" in row or "label" in row:
                raise ValueError("Target label reached prompt builder")
            graph_record = graphs.get(row["record_id"], {})
            graph = graph_text(graph_record, args.graph_view, row["code"])
            demo_codes = [(str(demo["label"]), demo["code"]) for demo in row["selected_demos"]]
            if args.instruction_file:
                instruction = args.instruction_file.read_text(encoding="utf-8").strip()
                if not instruction:
                    raise ValueError(f"Prompt instruction file is empty: {args.instruction_file}")
            else:
                instruction = "Analyze internally and return only the final binary value." if args.variant in {"v3", "v5"} else "Analyze internally in order: source/sink, data flow, guards, error paths, then compare demonstrations. Do not reveal reasoning; return only the final binary value."
            prompt, truncation = fit_prompt_context(
                row["code"],
                graph,
                demo_codes,
                int(limits["target_code_max_chars"]),
                int(limits["standard_demo_max_chars"]),
                context_limit,
                instruction,
            )
            result = {"record_id": row["record_id"], "target_id": row["record_id"], "dataset": row["dataset"], "split": row["split"], "prompt": prompt, "prompt_sha256": sha(prompt), "prompt_truncation": truncation, "selected_demos": row["selected_demos"], "graph_status": graph_record.get("graph_status"), "graph_empty": graph_record.get("graph_status") == "joern_exported_empty" or graph_record.get("error") == "Joern exported no readable PDG dot content", "graph_view": args.graph_view, "selector": args.selector}
            checkpoint.append(result)
            completed += 1
            if completed % 100 == 0:
                print(f"prompts checkpoint: {completed}/{len(retrieval_rows)}", flush=True)
    rows()
    count = checkpoint.finalize(args.output / "prompts.jsonl", (row["record_id"] for row in retrieval_rows))
    write_json(args.output / "prompt_manifest.json", {"count": count, "variant": args.variant, "graph_view": args.graph_view, "selector": args.selector, "checkpoint_file": str(checkpoint.path), "provenance": provenance()})


def stage_infer(args: argparse.Namespace) -> None:
    config = run_config(args.dataset, args.split); llm, inf = config["backbone_llm"], config["inference_config"]
    from google import genai
    from google.genai import types
    client = genai.Client(vertexai=True, project=args.project, location=args.location)
    generation = types.GenerateContentConfig(temperature=float(inf["temperature"]), seed=int(inf["seed"]), max_output_tokens=int(inf["max_tokens"]))
    policy = str(inf["retry_policy"])
    attempts_match, delays_match = re.search(r"max_attempts=(\d+)", policy), re.search(r"exponential_backoff=(\d+)s\.\.(\d+)s", policy)
    if not attempts_match or not delays_match:
        raise ValueError(f"Unsupported retry policy in shared contract: {policy}")
    max_attempts, initial_delay, max_delay = int(attempts_match.group(1)), int(delays_match.group(1)), int(delays_match.group(2))
    prompts = list(read_jsonl(args.prompts))
    if args.limit:
        prompts = prompts[:args.limit]
    checkpoint = make_checkpoint(args, "raw_responses", {"dataset": args.dataset, "split": args.split, "project": args.project, "location": args.location, "model": llm["model"], "provider": llm["provider"], "generation": {"temperature": inf["temperature"], "seed": inf["seed"], "max_tokens": inf["max_tokens"]}, "retry_policy": policy, "limit": args.limit, "contract": provenance()}, [args.prompts])
    def rows():
        completed = len(checkpoint.rows)
        for index, prompt in enumerate(prompts):
            if prompt["record_id"] in checkpoint.rows:
                continue
            raw, error, used_attempts = "", None, 0
            for attempt in range(1, max_attempts + 1):
                used_attempts = attempt
                try:
                    raw = client.models.generate_content(model=llm["model"], contents=prompt["prompt"], config=generation).text or ""
                    error = None
                    break
                except Exception as exc:
                    error = repr(exc)
                    if attempt < max_attempts:
                        time.sleep(min(max_delay, initial_delay * (2 ** (attempt - 1))))
            result = {**prompt, "raw_response": raw, "request_status": "ok" if error is None else "invalid_exhausted", "request_error": error, "attempts": used_attempts, "retry_policy": policy, "model": llm["model"], "provider": llm["provider"], "temperature": inf["temperature"], "seed": inf["seed"], "max_tokens": inf["max_tokens"]}
            checkpoint.append(result)
            completed += 1
            if completed % 25 == 0:
                print(f"inference checkpoint: {completed}/{min(len(prompts), args.limit or len(prompts))}", flush=True)
            if args.limit and index + 1 >= args.limit: return
    rows()
    count = checkpoint.finalize(args.output / "raw_responses.jsonl", (prompt["record_id"] for prompt in prompts))
    write_json(args.output / "inference_manifest.json", {"count": count, "checkpoint_file": str(checkpoint.path), "provenance": provenance()})


def stage_evaluate(args: argparse.Namespace) -> None:
    commandline = [sys.executable, str(DELTA_EVALUATOR), "--responses", str(args.responses), "--sealed-labels", str(args.labels), "--output-dir", str(args.output)]
    if args.baseline: commandline.extend(["--baseline", str(args.baseline)])
    settings = {"bootstrap_repeats": 5000, "seed": 20261007}
    # The evaluator is intentionally reused from V2, and its loader resolves
    # the parser from that same V2 contract. Fingerprint the exact parser that
    # evaluation will execute (V3 has no local parser directory).
    evaluator_contract_parser = DELTA_EVALUATOR.parents[3] / "[CONTRACT]" / "parser" / "parse_prediction.py"
    inputs = [args.responses, args.labels, *([args.baseline] if args.baseline else []), evaluator_contract_parser]
    fingerprint, _ = stage_fingerprint("evaluation", settings, inputs, DELTA_EVALUATOR)
    checkpoint_path = args.output / f"predictions.checkpoint.{fingerprint[:16]}.jsonl"
    commandline.extend(["--checkpoint-file", str(checkpoint_path), "--checkpoint-fingerprint", fingerprint])
    subprocess.run(commandline, check=True)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(); commands = root.add_subparsers(dest="command", required=True)
    def common(p): p.add_argument("--dataset", choices=("devign", "reveal"), required=True); p.add_argument("--split", choices=("validation", "test"), required=True)
    p = commands.add_parser("targets"); common(p); p.add_argument("--output", type=Path, required=True); p.add_argument("--limit", type=int); p.set_defaults(func=stage_targets)
    p = commands.add_parser("retrieve"); common(p); p.add_argument("--targets", type=Path, required=True); p.add_argument("--output", type=Path, required=True); p.add_argument("--variant", choices=("v3", "v4"), required=True); p.add_argument("--selector", choices=("stratified", "mmr"), required=True); p.add_argument("--per-class", type=int, default=1); p.add_argument("--workers", type=int, default=1); p.set_defaults(func=stage_retrieve)
    p = commands.add_parser("graphs"); p.add_argument("--targets", type=Path, required=True); p.add_argument("--joern-home", type=Path, required=True); p.add_argument("--output", type=Path, required=True); p.add_argument("--timeout", type=int, default=180); p.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1)); p.set_defaults(func=stage_graphs)
    p = commands.add_parser("prompts"); common(p); p.add_argument("--retrievals", type=Path, required=True); p.add_argument("--graphs", type=Path, required=True); p.add_argument("--output", type=Path, required=True); p.add_argument("--variant", choices=("v3", "v4", "v5", "v6"), required=True); p.add_argument("--graph-view", choices=("raw", "verbalized", "slice", "verbalized_slice"), required=True); p.add_argument("--selector", choices=("stratified", "mmr"), required=True); p.add_argument("--instruction-file", type=Path); p.set_defaults(func=stage_prompts)
    p = commands.add_parser("infer"); common(p); p.add_argument("--prompts", type=Path, required=True); p.add_argument("--output", type=Path, required=True); p.add_argument("--project", required=True); p.add_argument("--location", required=True); p.add_argument("--limit", type=int); p.set_defaults(func=stage_infer)
    p = commands.add_parser("evaluate"); p.add_argument("--responses", type=Path, required=True); p.add_argument("--labels", type=Path, required=True); p.add_argument("--output", type=Path, required=True); p.add_argument("--baseline", type=Path); p.set_defaults(func=stage_evaluate)
    return root


if __name__ == "__main__":
    args = parser().parse_args(); args.func(args)
