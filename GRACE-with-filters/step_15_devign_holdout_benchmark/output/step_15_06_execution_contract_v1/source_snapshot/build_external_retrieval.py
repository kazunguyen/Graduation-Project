"""Step 14.04: resumable parallel three-view retrieval for external GRACE.

The ranking calculation is deliberately the frozen Stage 07 retrieval rule:
BGE HNSW + lexical BM25 + SimSBT BM25, followed by two diverse demos per
label. Only execution has changed: deterministic shards are atomically
checkpointed, so an interruption loses at most ``--commit-every`` queries per
shard and can be resumed without changing the ranking pool or query order.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np


STAGE07_SRC = Path(__file__).resolve().parents[2] / "step_07_grace_staged" / "src"
RETRIEVAL_CORE = STAGE07_SRC / "retrieval_core.py"
sys.path.insert(0, str(STAGE07_SRC))
from retrieval_core import make_retriever  # noqa: E402


RUN_STATE_NAME = "step_14_04_retrieval_run_state.json"
FINAL_NAME = "step_14_04_retrieval_candidates.jsonl"
FINAL_MANIFEST_NAME = "step_14_04_retrieval_manifest.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-units", type=Path, required=True)
    parser.add_argument("--devign-units", type=Path, required=True)
    parser.add_argument("--combined-bge", type=Path, required=True)
    parser.add_argument("--combined-simsbt", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2, help="Concurrent CPU workers; use 2 unless RAM is plentiful.")
    parser.add_argument("--shard-count", type=int, default=2, help="Stable checkpoint shards; cannot change during resume.")
    parser.add_argument("--commit-every", type=int, default=8, help="Atomically checkpoint each shard after this many queries.")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--_worker-index", type=int, help=argparse.SUPPRESS)
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def input_hashes(options: argparse.Namespace) -> dict[str, str]:
    files = (options.external_units, options.devign_units, options.combined_bge, options.combined_simsbt, RETRIEVAL_CORE)
    return {str(path.name): sha256(path) for path in files}


def shard_path(output: Path, index: int, shard_count: int) -> Path:
    return output / "_parallel_retrieval" / f"step_14_04_retrieval.shard_{index:02d}_of_{shard_count:02d}.jsonl"


def state_payload(options: argparse.Namespace, hashes: dict[str, str], query_count: int) -> dict[str, Any]:
    return {
        "artifact_version": "step_14_04_parallel_retrieval_v1",
        "input_sha256": hashes,
        "config": {
            "retrieval": "stage07_frozen_three_view_v2",
            "shard_count": options.shard_count,
            "commit_every": options.commit_every,
            "demos_per_label": 2,
        },
        "rows": query_count,
        "retrieval_pool": "devign_outer_train",
        "historical_retrieval_reused": False,
        "test_labels_used": False,
    }


def validate_options(options: argparse.Namespace) -> None:
    if options.workers < 1:
        raise ValueError("--workers must be positive.")
    if options.shard_count < 1:
        raise ValueError("--shard-count must be positive.")
    if options.commit_every < 1:
        raise ValueError("--commit-every must be positive.")
    if options._worker_index is not None and not 0 <= options._worker_index < options.shard_count:
        raise ValueError("Internal worker index is outside --shard-count.")


def load_inputs(options: argparse.Namespace) -> tuple[list[dict[str, Any]], list[dict[str, Any]], np.ndarray, dict[str, str], dict[str, str]]:
    queries = read_jsonl(options.external_units)
    pool = [row for row in read_jsonl(options.devign_units) if row.get("split") == "train"]
    vectors = np.load(options.combined_bge, mmap_mode="r")
    sim = {row["record_id"]: str(row.get("simsbt", "")) for row in read_jsonl(options.combined_simsbt)}
    codes = {row["record_id"]: row["code"] for row in [*pool, *queries]}
    if not queries:
        raise ValueError("No records were routed to GRACE.")
    if any(row["record_id"] not in sim for row in [*pool, *queries]):
        raise ValueError("SimSBT artifact does not cover every retrieval record.")
    if any(not isinstance(row.get("vector_index"), int) or row["vector_index"] < 0 or row["vector_index"] >= len(vectors) for row in [*pool, *queries]):
        raise ValueError("A vector_index is outside the combined BGE matrix.")
    if len({row["execution_unit_id"] for row in queries}) != len(queries):
        raise ValueError("External units contain duplicate execution_unit_id values.")
    return queries, pool, vectors, sim, codes


def load_completed(path: Path, expected_ids: set[str]) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    rows = read_jsonl(path)
    result = {row.get("execution_unit_id"): row for row in rows}
    if len(result) != len(rows) or None in result or not set(result).issubset(expected_ids):
        raise ValueError(f"Invalid checkpoint shard: {path}")
    return result


def run_shard(options: argparse.Namespace) -> int:
    assert options._worker_index is not None
    shard_index = options._worker_index
    queries, pool, vectors, sim, codes = load_inputs(options)
    assigned = queries[shard_index::options.shard_count]
    expected_ids = {row["execution_unit_id"] for row in assigned}
    path = shard_path(options.output_dir.resolve(), shard_index, options.shard_count)
    completed = load_completed(path, expected_ids)
    pending = [row for row in assigned if row["execution_unit_id"] not in completed]
    print(f"[retrieval shard {shard_index + 1}/{options.shard_count}] completed={len(completed)}/{len(assigned)} pending={len(pending)}", flush=True)
    if not pending:
        return 0

    # Multiple Python processes are more efficient here than one process with
    # FAISS/BLAS thread oversubscription. This does not alter the ranking rule.
    try:
        import faiss
        faiss.omp_set_num_threads(1)
    except ImportError:
        pass
    retriever = make_retriever(pool, vectors, codes, sim)
    pool_id = hashlib.sha256("|".join(sorted(row["code_hash"] for row in pool)).encode()).hexdigest()
    for position, query in enumerate(pending, 1):
        demos = retriever(query)
        if len(demos) != 4:
            raise ValueError(f"Expected four demos for {query['record_id']}; got {len(demos)}")
        completed[query["execution_unit_id"]] = {
            "execution_unit_id": query["execution_unit_id"],
            "code_hash": query["code_hash"],
            "retrieval_pool_id": pool_id,
            "demos": demos,
        }
        if position % options.commit_every == 0 or position == len(pending):
            atomic_jsonl(path, [completed[row["execution_unit_id"]] for row in assigned if row["execution_unit_id"] in completed])
            print(f"[retrieval shard {shard_index + 1}/{options.shard_count}] checkpoint={len(completed)}/{len(assigned)}", flush=True)
    return 0


def child_command(options: argparse.Namespace, shard_index: int) -> list[str]:
    return [
        sys.executable, str(Path(__file__).resolve()),
        "--external-units", str(options.external_units),
        "--devign-units", str(options.devign_units),
        "--combined-bge", str(options.combined_bge),
        "--combined-simsbt", str(options.combined_simsbt),
        "--output-dir", str(options.output_dir),
        "--workers", "1",
        "--shard-count", str(options.shard_count),
        "--commit-every", str(options.commit_every),
        "--resume", "--_worker-index", str(shard_index),
    ]


def run_parent(options: argparse.Namespace, queries: list[dict[str, Any]], hashes: dict[str, str]) -> int:
    output = options.output_dir.resolve()
    state = state_payload(options, hashes, len(queries))
    state_path = output / RUN_STATE_NAME
    final_path = output / FINAL_NAME
    final_manifest_path = output / FINAL_MANIFEST_NAME
    if final_path.is_file() and final_manifest_path.is_file():
        old = json.loads(final_manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != hashes:
            raise ValueError("Resume refused: inputs changed since the completed retrieval.")
        print(json.dumps({"resumed": True, "completed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0
    if output.exists():
        if not options.resume or not state_path.is_file():
            raise FileExistsError(f"Output exists: {output}; use --resume only for this parallel retrieval run.")
        old_state = json.loads(state_path.read_text(encoding="utf-8"))
        if old_state != state:
            raise ValueError("Resume refused: retrieval inputs or checkpoint configuration changed.")
    else:
        output.mkdir(parents=True, exist_ok=False)
        atomic_json(state_path, state)

    pending_shards = list(range(options.shard_count))
    running: dict[int, subprocess.Popen[Any]] = {}
    failed: list[int] = []
    try:
        while pending_shards or running:
            while pending_shards and len(running) < options.workers:
                shard_index = pending_shards.pop(0)
                process = subprocess.Popen(child_command(options, shard_index))
                running[shard_index] = process
                print(f"[retrieval shard {shard_index + 1}/{options.shard_count}] started", flush=True)
            completed = [index for index, process in running.items() if process.poll() is not None]
            for index in completed:
                process = running.pop(index)
                if process.returncode:
                    failed.append(index + 1)
                    pending_shards.clear()
                else:
                    print(f"[retrieval shard {index + 1}/{options.shard_count}] finished", flush=True)
            if failed:
                for process in running.values():
                    process.terminate()
                for process in running.values():
                    process.wait()
                running.clear()
                break
            if running:
                time.sleep(0.25)
    except KeyboardInterrupt:
        print("[retrieval] interrupt received; stopping workers after their latest atomic checkpoint.", flush=True)
        for process in running.values():
            process.terminate()
        for process in running.values():
            process.wait()
        raise
    if failed:
        raise RuntimeError(f"Retrieval shards failed: {failed}. Run again with --resume after fixing the cause.")

    rows: list[dict[str, Any]] = []
    for shard_index in range(options.shard_count):
        assigned = queries[shard_index::options.shard_count]
        completed = load_completed(shard_path(output, shard_index, options.shard_count), {row["execution_unit_id"] for row in assigned})
        if len(completed) != len(assigned):
            raise RuntimeError(f"Shard {shard_index + 1} is incomplete; run again with --resume.")
        rows.extend(completed[row["execution_unit_id"]] for row in assigned)
    if len(rows) != len(queries):
        raise RuntimeError("Merged retrieval coverage differs from external units.")
    atomic_jsonl(final_path, sorted(rows, key=lambda row: row["execution_unit_id"]))
    manifest = {
        **state,
        "artifact_version": "step_14_04_external_retrieval_v2",
        "rows": len(rows),
        "parallel": {"workers": options.workers, "shard_count": options.shard_count, "commit_every": options.commit_every},
    }
    atomic_json(final_manifest_path, manifest)
    print(json.dumps({"resumed": options.resume, "completed": True, "output_dir": str(output), "rows": len(rows), "parallel": manifest["parallel"]}, indent=2))
    return 0


def main() -> int:
    options = parse_args()
    validate_options(options)
    required = (options.external_units, options.devign_units, options.combined_bge, options.combined_simsbt, RETRIEVAL_CORE)
    if any(not path.is_file() for path in required):
        raise FileNotFoundError("One or more retrieval inputs or the frozen Stage 07 core are missing.")
    if options._worker_index is not None:
        return run_shard(options)
    queries = read_jsonl(options.external_units)
    if not queries:
        raise ValueError("No records were routed to GRACE.")
    return run_parent(options, queries, input_hashes(options))


if __name__ == "__main__":
    raise SystemExit(main())
