"""Run resumable, group-stratified OOF GRACE V2 without prompt optimization.

Default mode is a free dry run.  --execute is required before any Joern or
Vertex AI call is made; a full 21k-unit run also requires explicit consent.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold


SINK_APIS = {"strcpy", "strcat", "sprintf", "gets", "scanf", "vsprintf", "memcpy", "memmove", "memset", "bcopy", "malloc", "calloc", "realloc", "free", "alloca", "kmalloc", "kfree", "kzalloc", "vmalloc", "read", "write", "fread", "fwrite", "recv", "send"}


def args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--execution-manifest", type=Path, required=True)
    parser.add_argument("--label-manifest", type=Path, required=True)
    parser.add_argument("--function-json", type=Path, help="Step 03 immutable function.json; required with --execute")
    parser.add_argument("--manifest-order", type=Path, help="Step 03 artifacts/manifest_order.jsonl; required with --execute")
    parser.add_argument("--bge-vectors", type=Path, help="Step 03 artifacts/bge_vectors.npy; required with --execute")
    parser.add_argument("--simsbt", type=Path, help="Step 03 artifacts/simsbt.jsonl; required with --execute")
    parser.add_argument("--joern-parse", type=Path, help="Local joern-parse executable; required with --execute")
    parser.add_argument("--output-dir", type=Path, default=root / "output" / "devign_oof_grace_v2")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-full-oof-run", action="store_true", help="Required when --execute runs all work units")
    parser.add_argument("--max-units", type=int, default=0, help="Positive cap for a cost-controlled pilot; 0 means all units")
    parser.add_argument("--fold", type=int, choices=range(5), help="Run one fold only; useful for a pilot or recovery")
    parser.add_argument("--num-shards", type=int, default=1, help="Deterministically split execution units across this many independent processes.")
    parser.add_argument("--shard-index", type=int, default=0, help="Zero-based shard index; must be smaller than --num-shards.")
    parser.add_argument("--sleep-seconds", type=float, default=0.0)
    parser.add_argument("--llm-max-attempts", type=int, default=5, help="Attempts per Vertex request, including the initial attempt.")
    parser.add_argument("--llm-retry-base-seconds", type=float, default=5.0, help="Base delay for exponential retry after a transient Vertex failure.")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    # Stream rather than read_text(): SimSBT is large and several workers may
    # start together, so retaining its complete source text causes avoidable
    # RAM spikes.
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, sort_keys=True) + "\n")


def completed_unit_ids(run_root: Path) -> set[str]:
    """Read prior shard and legacy traces, tolerating a torn last line after interruption."""
    completed: set[str] = set()
    for path in run_root.rglob("grace_oof_traces*.jsonl"):
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    print(f"Ignoring malformed trace line {line_number} in {path}; it will be retried.", file=sys.stderr, flush=True)
                    continue
                unit_id = value.get("execution_unit_id")
                if unit_id:
                    completed.add(str(unit_id))
    return completed


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def digest_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def shard_for(unit_id: str, num_shards: int) -> int:
    """Stable assignment; independent of manifest order and repeatable on resume."""
    return int(digest_text(unit_id)[:16], 16) % num_shards


def acquire_shard_lock(run_root: Path, shard_name: str) -> Any | None:
    """Return a process-lifetime non-blocking lock, or None if this shard is live."""
    lock_path = run_root / ".locks" / f"{shard_name}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(json.dumps({"pid": os.getpid(), "started_at_utc": datetime.now(timezone.utc).isoformat()}) + "\n")
    handle.flush()
    return handle


def call_vertex_with_retry(model: Any, rendered: str, generation_config: Any, attempts: int, retry_base_seconds: float) -> str:
    if attempts < 1:
        raise ValueError("--llm-max-attempts must be at least 1")
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return model.generate_content(rendered, generation_config=generation_config).text.strip()
        except Exception as error:
            last_error = error
            if attempt == attempts:
                break
            delay = retry_base_seconds * (2 ** (attempt - 1))
            print(f"Vertex request failed ({type(error).__name__}); retry {attempt + 1}/{attempts} in {delay:.1f}s.", file=sys.stderr, flush=True)
            time.sleep(delay)
    assert last_error is not None
    raise last_error


def load_contract(path: Path) -> dict[str, Any]:
    contract = json.loads(path.read_text(encoding="utf-8"))
    if contract.get("contract_version") != "grace_execution_contract_v1":
        raise ValueError("Unsupported or missing Step 6 contract.")
    if contract["grace"]["prompt"].get("optimization_enabled") is not False:
        raise ValueError("This runner refuses prompt optimization.")
    if contract["oof"].get("folds") != 5:
        raise ValueError("This implementation expects the frozen five-fold OOF contract.")
    return contract


def resolve_joern_parse(explicit: Path | None) -> Path:
    """Resolve both current and legacy Joern archive layouts from JOERN_HOME."""
    if explicit is not None:
        return explicit.resolve()
    home = os.environ.get("JOERN_HOME")
    if not home:
        raise FileNotFoundError("Set JOERN_HOME in .env or pass --joern-parse explicitly.")
    root = Path(home).expanduser()
    candidates = [
        root / "joern-parse",
        root / "joern-cli" / "joern-parse",
        root / "joern" / "joern" / "joern" / "joern-parse",
    ]
    candidates.extend(root.rglob("joern-parse") if root.is_dir() else [])
    for candidate in candidates:
        if candidate.is_file():
            print(f"Using Joern parser: {candidate}", flush=True)
            return candidate.resolve()
    raise FileNotFoundError(f"JOERN_HOME={root} contains no joern-parse executable. Check the installation or pass --joern-parse /absolute/path/to/joern-parse.")


def build_folds(units: list[dict[str, Any]], labels: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    target_by_hash: dict[str, int] = {}
    for row in labels:
        previous = target_by_hash.setdefault(row["code_hash"], int(row["target"]))
        if previous != int(row["target"]):
            raise ValueError(f"Conflicting target for hash {row['code_hash']}")
    ordered = sorted(units, key=lambda row: row["code_hash"])
    y = np.asarray([target_by_hash[row["code_hash"]] for row in ordered])
    groups = np.asarray([row["code_hash"] for row in ordered])
    folds = np.empty(len(ordered), dtype=np.int8)
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    for fold_id, (_, held_out) in enumerate(splitter.split(np.zeros(len(ordered)), y, groups)):
        folds[held_out] = fold_id
    output = []
    for row, fold_id in zip(ordered, folds):
        output.append({**row, "fold_id": int(fold_id)})
    summary = {str(fold): int((folds == fold).sum()) for fold in range(5)}
    return output, summary


def parse_prediction(response: str) -> int:
    last = " ".join(response.strip().splitlines()[-3:]).lower()
    if "non-vulnerable" in last or "non vulnerable" in last:
        return 0
    if "vulnerable" in last:
        return 1
    cleaned = response.strip().replace("`", "")
    return int(cleaned) if cleaned in {"0", "1"} else 2


def prompt(code: str, graph: str, demos: list[dict[str, Any]]) -> str:
    text = f"""[Function Under Analysis]\n{code[:4000]}\n\n[Security-Relevant Graph Analysis]\n{graph[:2000]}\n\n[Reference Examples]\n"""
    for index, demo in enumerate(demos, start=1):
        text += f"Example {index} ({demo['label']}):\n{demo['code'][:1500]}\n\n"
    return text + """[Analysis Instructions]
You are an expert C/C++ security researcher. Analyze the function above for vulnerabilities.
Think step by step:

Step 1 - Identify dangerous operations and external inputs.
Step 2 - Trace data flow from sources to sinks and missing bounds checks.
Step 3 - Check buffer bounds, null checks, integer safety, memory lifecycle, and error paths.
Step 4 - Compare with reference examples.
Step 5 - Final verdict: output exactly 'Vulnerable' or 'Non-vulnerable' on the last line.
"""


def graphverb(code: str, joern_parse: Path, key: str) -> str:
    """Use the frozen V2 sink/backward-slice idea, degrading safely on Joern failure."""
    with TemporaryDirectory(prefix="grace-oof-") as temporary:
        root, output = Path(temporary) / "input", Path(temporary) / "out"
        root.mkdir(); (root / "function.c").write_text(code, encoding="utf-8")
        try:
            subprocess.run([str(joern_parse), str(root), str(output)], capture_output=True, text=True, timeout=30, check=False)
        except Exception:
            return "(No graph information available)"
        node_files, edge_files = list(output.rglob("nodes.csv")), list(output.rglob("edges.csv"))
        if not node_files or not edge_files:
            return "(No graph information available)"
        nodes: dict[str, dict[str, str]] = {}; edges: list[tuple[str, str, str]] = []
        try:
            with node_files[0].open(encoding="utf-8", errors="replace", newline="") as handle:
                for row in csv.DictReader(handle, delimiter="\t"):
                    node_id = row.get("key", row.get("id", "")); nodes[str(node_id)] = {"code": row.get("code", "").replace("\n", " ").strip(), "type": row.get("type", ""), "line": row.get("LINE_NUMBER", row.get("lineNumber", ""))}
            with edge_files[0].open(encoding="utf-8", errors="replace", newline="") as handle:
                for row in csv.DictReader(handle, delimiter="\t"):
                    edges.append((str(row.get("start", "")), str(row.get("end", "")), row.get("type", "")))
        except Exception:
            return "(No graph information available)"
    sinks = {node_id for node_id, info in nodes.items() if any(api in info["code"].lower() for api in SINK_APIS)}
    if not sinks: sinks = {node_id for node_id, info in nodes.items() if "Call" in info["type"]}
    reverse: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for source, destination, edge_type in edges:
        if edge_type in {"DDG", "CDG", "REACHING_DEF", "CALL"}: reverse[destination].append((source, edge_type))
    relevant, frontier, sliced = set(sinks), list(sinks), []
    for _ in range(3):
        next_frontier = []
        for destination in frontier:
            for source, edge_type in reverse[destination]:
                relevant.add(source); next_frontier.append(source); sliced.append((source, destination, edge_type))
        frontier = next_frontier
    dangerous = [f"- {info['code'][:120]} [{info['type']}]" for node_id, info in nodes.items() if node_id in relevant and any(api in info['code'].lower() for api in SINK_APIS)][:10]
    flows = [f"- Data flows from '{nodes.get(source, {}).get('code', '?')[:50]}' to '{nodes.get(destination, {}).get('code', '?')[:50]}'" for source, destination, typ in sliced if typ in {"DDG", "REACHING_DEF"}][:15]
    sections = (["Dangerous operations found:\n" + "\n".join(dangerous)] if dangerous else []) + (["Data flow analysis:\n" + "\n".join(flows)] if flows else [])
    return ("\n\n".join(sections + [f"Graph summary: {len(relevant)} relevant nodes, {len(sliced)} edges analyzed."]))[:2000]


def sbt_trigrams(text: str) -> list[str]:
    tokens = text.split()
    return tokens if len(tokens) < 3 else [" ".join(tokens[index:index + 3]) for index in range(len(tokens) - 2)]


def make_retriever(pool: list[dict[str, Any]], vectors: np.ndarray, codes: dict[str, str], sbt: dict[str, str]):
    try:
        import faiss
        from rank_bm25 import BM25Okapi
    except ImportError as error:
        raise RuntimeError("Install step_07_oof_grace/requirements.txt before --execute.") from error
    by_label = {label: [row for row in pool if row["target"] == label] for label in (0, 1)}
    indexes, lexical, syntactic = {}, {}, {}
    for label, rows in by_label.items():
        matrix = np.asarray([vectors[row["vector_index"]] for row in rows], dtype=np.float32).copy(); faiss.normalize_L2(matrix)
        index = faiss.IndexHNSWFlat(matrix.shape[1], 32, faiss.METRIC_INNER_PRODUCT); index.hnsw.efSearch = 96; index.add(matrix)
        indexes[label] = (index, rows); lexical[label] = BM25Okapi([codes[row["representative_record_id"]].split() for row in rows]); syntactic[label] = BM25Okapi([sbt_trigrams(sbt[row["representative_record_id"]]) for row in rows])
    def retrieve(query: dict[str, Any]) -> list[dict[str, Any]]:
        query_vector = np.asarray(vectors[query["vector_index"]], dtype=np.float32).reshape(1, -1).copy(); faiss.normalize_L2(query_vector)
        demos = []
        for label in (1, 0):
            index, rows = indexes[label]; _, semantic_ids = index.search(query_vector, min(50, len(rows)))
            semantic_rank = {int(item): rank for rank, item in enumerate(semantic_ids[0]) if item >= 0}
            lex_values = lexical[label].get_scores(codes[query["representative_record_id"]].split()); syn_values = syntactic[label].get_scores(sbt_trigrams(sbt[query["representative_record_id"]]))
            lex_rank = {item: rank for rank, item in enumerate(np.argsort(lex_values)[::-1][:50])}; syn_rank = {item: rank for rank, item in enumerate(np.argsort(syn_values)[::-1][:50])}
            candidates = set(semantic_rank) | set(lex_rank) | set(syn_rank)
            scored = sorted(((item, .5 / (60 + semantic_rank.get(item, 9999)) + .25 / (60 + lex_rank.get(item, 9999)) + .25 / (60 + syn_rank.get(item, 9999))) for item in candidates), key=lambda pair: pair[1], reverse=True)[:50]
            chosen: list[tuple[int, float]] = []
            while scored and len(chosen) < 2:
                best = max(scored, key=lambda pair: .6 * pair[1] - .4 * max([float(np.dot(vectors[rows[pair[0]]["vector_index"]], vectors[rows[selected]["vector_index"]])) for selected, _ in chosen] or [0.0]))
                chosen.append(best); scored.remove(best)
            demos.extend({"record_id": rows[item]["representative_record_id"], "code": codes[rows[item]["representative_record_id"]], "label": "Vulnerable" if label else "Non-vulnerable", "score": float(score)} for item, score in chosen)
        return demos
    return retrieve


def main() -> int:
    options = args()
    if options.num_shards < 1:
        raise ValueError("--num-shards must be at least 1")
    if not 0 <= options.shard_index < options.num_shards:
        raise ValueError("--shard-index must be in [0, --num-shards)")
    if options.llm_max_attempts < 1:
        raise ValueError("--llm-max-attempts must be at least 1")
    if options.llm_retry_base_seconds < 0:
        raise ValueError("--llm-retry-base-seconds must be non-negative")
    required = [options.contract, options.execution_manifest, options.label_manifest]
    for path in required:
        if not path.resolve().is_file(): raise FileNotFoundError(path)
    contract = load_contract(options.contract.resolve()); units = read_jsonl(options.execution_manifest.resolve()); labels = read_jsonl(options.label_manifest.resolve())
    folded, fold_sizes = build_folds(units, labels)
    run_root = options.output_dir.resolve()
    shard_name = f"shard_{options.shard_index:02d}_of_{options.num_shards:02d}"
    output = run_root if options.num_shards == 1 else run_root / "shards" / shard_name
    shard_lock = None
    if options.execute and options.num_shards > 1:
        shard_lock = acquire_shard_lock(run_root, shard_name)
        if shard_lock is None:
            print(f"Shard {shard_name} is already running in another process; exiting without duplicate LLM calls.", flush=True)
            return 0
    if output.exists() and any(output.iterdir()) and options.overwrite: shutil.rmtree(output)
    if output.exists() and any(output.iterdir()) and not options.execute: raise FileExistsError(f"Output exists: {output}; use --overwrite to regenerate the dry-run plan.")
    write_jsonl(output / "artifacts" / "oof_fold_assignments.jsonl", folded)
    assigned_units = [row for row in folded if shard_for(row["execution_unit_id"], options.num_shards) == options.shard_index]
    plan = {"contract_sha256": digest_file(options.contract.resolve()), "execution_units": len(folded), "assigned_execution_units": len(assigned_units), "fold_sizes": fold_sizes, "num_shards": options.num_shards, "shard_index": options.shard_index, "shard_name": shard_name, "output_dir": str(output), "llm_calls_if_full_run": len(assigned_units), "prompt_optimization_enabled": False, "execute": options.execute, "max_units": options.max_units or len(assigned_units)}
    write_json(output / "reports" / "run_plan.json", plan)
    if not options.execute:
        print(json.dumps(plan, indent=2)); return 0
    if options.max_units < 0: raise ValueError("--max-units must be non-negative")
    if options.max_units == 0 and not options.confirm_full_oof_run: raise ValueError("Full OOF run requires --confirm-full-oof-run.")
    if options.joern_parse is None:
        options.joern_parse = resolve_joern_parse(None)
    for path in (options.function_json, options.manifest_order, options.bge_vectors, options.simsbt, options.joern_parse):
        if path is None or not path.resolve().is_file(): raise FileNotFoundError(f"--execute requires existing input: {path}")
    joern_sha256 = digest_file(options.joern_parse.resolve())
    provenance_path = output / "reports" / "runtime_provenance.json"
    if provenance_path.exists() and json.loads(provenance_path.read_text(encoding="utf-8")).get("joern_parse_sha256") != joern_sha256:
        raise ValueError("Joern executable differs from the existing run; start a new output directory instead of mixing graph artifacts.")
    write_json(provenance_path, {"joern_parse_sha256": joern_sha256, "joern_parse_name": options.joern_parse.name, "function_json_sha256": digest_file(options.function_json.resolve()), "bge_vectors_sha256": digest_file(options.bge_vectors.resolve()), "simsbt_sha256": digest_file(options.simsbt.resolve())})
    raw = json.loads(options.function_json.read_text(encoding="utf-8")); codes_by_index = {index: str(row["func"]) for index, row in enumerate(raw)}
    order = {row["record_id"]: index for index, row in enumerate(read_jsonl(options.manifest_order.resolve()))}; vectors = np.load(options.bge_vectors.resolve(), mmap_mode="r"); sbt = {row["record_id"]: str(row.get("simsbt", "")) for row in read_jsonl(options.simsbt.resolve())}
    target_by_hash = {row["code_hash"]: int(row["target"]) for row in labels}
    for row in folded: row["target"] = target_by_hash[row["code_hash"]]; row["vector_index"] = order[row["representative_record_id"]]
    codes = {row["representative_record_id"]: codes_by_index[row["original_index"]] for row in folded}
    done_path = output / "traces" / "grace_oof_traces.jsonl"
    completed = completed_unit_ids(run_root)
    import vertexai
    from vertexai.generative_models import GenerationConfig, GenerativeModel
    vertexai.init(project=os.environ["GCP_PROJECT_ID"], location=contract["grace"]["llm"]["location"]); model = GenerativeModel(contract["grace"]["llm"]["model"])
    remaining = sorted((row for row in assigned_units if row["execution_unit_id"] not in completed and (options.fold is None or row["fold_id"] == options.fold)), key=lambda row: (row["fold_id"], row["code_hash"]))
    if options.max_units: remaining = remaining[:options.max_units]
    active_fold: int | None = None
    retrieve: Any = None
    pool_id = ""
    for count, query in enumerate(remaining, start=1):
        if active_fold != query["fold_id"]:
            active_fold = query["fold_id"]
            pool = [row for row in folded if row["fold_id"] != active_fold]
            print(f"Building retrieval indexes for held-out fold {active_fold} ({len(pool)} pool units)...", flush=True)
            retrieve = make_retriever(pool, vectors, codes, sbt)
            pool_id = digest_text("|".join(sorted(row["code_hash"] for row in pool)))
        demos = retrieve(query)
        graph_cache = output / "cache" / "graphverb" / f"{query['code_hash']}.json"
        if graph_cache.exists() and json.loads(graph_cache.read_text(encoding="utf-8")).get("joern_parse_sha256") == joern_sha256:
            graph = json.loads(graph_cache.read_text(encoding="utf-8"))["graph_verbal"]
        else:
            graph = graphverb(codes[query["representative_record_id"]], options.joern_parse.resolve(), query["code_hash"])
            graph_cache.parent.mkdir(parents=True, exist_ok=True); write_json(graph_cache, {"code_hash": query["code_hash"], "joern_parse_sha256": joern_sha256, "graph_verbal": graph})
        rendered = prompt(codes[query["representative_record_id"]], graph, demos); prompt_hash = digest_text(rendered)
        cache_key = digest_text(f"{query['code_hash']}|{contract['grace']['grace_version']}|{pool_id}|{prompt_hash}"); cache_path = output / "cache" / "llm" / f"{cache_key}.json"; started = time.perf_counter()
        if cache_path.exists(): response = json.loads(cache_path.read_text(encoding="utf-8"))["response"]; status = "cached"
        else:
            try:
                response = call_vertex_with_retry(model, rendered, GenerationConfig(temperature=0.0, max_output_tokens=1500), options.llm_max_attempts, options.llm_retry_base_seconds); cache_path.parent.mkdir(parents=True, exist_ok=True); write_json(cache_path, {"response": response, "prompt_hash": prompt_hash, "cache_key": cache_key}); status = "ok"
            except Exception as error: response = ""; status = "llm_failed"; failure = {"type": type(error).__name__, "message": str(error)[:500]}
        prediction = parse_prediction(response); status = "parse_failed" if status != "llm_failed" and prediction == 2 else status
        trace = {"record_id": query["representative_record_id"], "code_hash": query["code_hash"], "fold_id": query["fold_id"], "grace_version": contract["grace"]["grace_version"], "execution_status": status, "prediction": prediction if response else None, "cache_key": cache_key, "retrieval": {"pool_id": pool_id, "top_k": [{key: demo[key] for key in ("record_id", "label", "score")} for demo in demos], "top1_top2_margin": (demos[0]["score"] - demos[1]["score"]) if len(demos) > 1 else None}, "llm": {"model": contract["grace"]["llm"]["model"], "prompt_hash": prompt_hash, "raw_response_hash": digest_text(response) if response else None, "input_tokens": None, "output_tokens": None}, "timing": {"latency_ms": round((time.perf_counter() - started) * 1000, 2)}, "error": failure if status == "llm_failed" else None, "execution_unit_id": query["execution_unit_id"], "member_record_ids": query["member_record_ids"]}
        append_jsonl(done_path, trace); print(f"[{count}/{len(remaining)}] fold={query['fold_id']} {status} pred={trace['prediction']}", flush=True)
        if options.sleep_seconds: time.sleep(options.sleep_seconds)
    print(json.dumps({"completed_now": len(remaining), "trace_file": str(done_path), "shard_name": shard_name}, indent=2))


if __name__ == "__main__": main()
