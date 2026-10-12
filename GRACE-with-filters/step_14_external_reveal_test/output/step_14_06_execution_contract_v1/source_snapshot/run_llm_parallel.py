"""Run multiple resumable LLM shards and merge them into one ordered output."""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any


def is_success(row: dict[str, Any]) -> bool:
    """A transport success without a binary parse must be retried, not cached."""
    return row.get("status") == "ok" and row.get("prediction") in (0, 1)


def read_jsonl(path: Path, *, tolerate_incomplete: bool = False) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                if tolerate_incomplete:
                    print(f"warning: ignored incomplete line {line_number} in {path}", flush=True)
                    continue
                raise
    return rows


def merge_outputs(requests_path: Path, canonical_path: Path, shard_paths: list[Path]) -> tuple[int, int]:
    """Atomically write one row per request in original request-file order.

    A successful row always wins over a failed row. Within the same status,
    the most recently read row wins, so a later retry replaces an older attempt.
    """
    requests = read_jsonl(requests_path)
    request_ids = {row["request_id"] for row in requests}
    selected: dict[str, dict[str, Any]] = {}

    for source in [canonical_path, *shard_paths]:
        for row in read_jsonl(source, tolerate_incomplete=True):
            request_id = row.get("request_id")
            if request_id not in request_ids:
                continue
            previous = selected.get(request_id)
            if is_success(row) or previous is None or not is_success(previous):
                selected[request_id] = row

    canonical_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = canonical_path.with_name(canonical_path.name + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as handle:
        for request in requests:
            row = selected.get(request["request_id"])
            if row is not None:
                handle.write(json.dumps(row, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary_path, canonical_path)

    ok_count = sum(is_success(row) for row in selected.values())
    return ok_count, len(requests)


def _forward_output(process: subprocess.Popen[str], shard_index: int, shard_count: int, messages: queue.Queue[tuple[int, str | None]]) -> None:
    assert process.stdout is not None
    for line in process.stdout:
        messages.put((shard_index, line.rstrip()))
    messages.put((shard_index, None))


def _stop_workers(processes: list[subprocess.Popen[str]]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    deadline = time.monotonic() + 10
    for process in processes:
        if process.poll() is None:
            try:
                process.wait(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()
    for process in processes:
        if process.poll() is None:
            process.wait()


def run_parallel(
    *,
    requests_path: Path,
    canonical_path: Path,
    shard_dir: Path,
    shard_count: int = 4,
    max_attempts: int = 8,
    retry_base_seconds: float = 5.0,
    retry_max_seconds: float = 120.0,
    launch_stagger_seconds: float = 2.0,
    project: str | None = None,
) -> None:
    if shard_count < 1:
        raise ValueError("shard_count must be at least 1")
    project = project or os.environ.get("GCP_PROJECT_ID")
    if not project:
        raise ValueError("Set GCP_PROJECT_ID, source .env.gcloud, or pass --project before starting workers.")

    requests_path = requests_path.resolve()
    canonical_path = canonical_path.resolve()
    shard_dir = shard_dir.resolve()
    shard_dir.mkdir(parents=True, exist_ok=True)
    shard_paths = [shard_dir / f"responses.worker_{index:02d}_of_{shard_count:02d}.jsonl" for index in range(shard_count)]
    runner = Path(__file__).with_name("run_llm_requests.py")

    # Recover durable shard rows from an earlier interrupted run before deciding
    # which IDs are complete.
    ok_count, total_count = merge_outputs(requests_path, canonical_path, shard_paths)
    print(f"[merge] status=ok completed={ok_count}/{total_count}", flush=True)
    if ok_count == total_count:
        return

    processes: list[subprocess.Popen[str]] = []
    messages: queue.Queue[tuple[int, str | None]] = queue.Queue()
    interrupted = False
    try:
        for index, shard_path in enumerate(shard_paths):
            command = [
                sys.executable,
                str(runner),
                "--requests", str(requests_path),
                "--output", str(shard_path),
                "--completed-output", str(canonical_path),
                "--shard-count", str(shard_count),
                "--shard-index", str(index),
                "--project", project,
                "--max-attempts", str(max_attempts),
                "--retry-base-seconds", str(retry_base_seconds),
                "--retry-max-seconds", str(retry_max_seconds),
                "--execute",
            ]
            popen_options: dict[str, Any] = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.STDOUT,
                "text": True,
                "bufsize": 1,
            }
            if os.name == "nt":
                popen_options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                popen_options["start_new_session"] = True
            process = subprocess.Popen(command, **popen_options)
            processes.append(process)
            threading.Thread(
                target=_forward_output,
                args=(process, index, shard_count, messages),
                daemon=True,
            ).start()
            print(f"[shard {index + 1}/{shard_count}] started", flush=True)
            if index + 1 < shard_count:
                time.sleep(launch_stagger_seconds)

        closed_streams = 0
        while closed_streams < len(processes):
            try:
                shard_index, line = messages.get(timeout=1.0)
            except queue.Empty:
                continue
            if line is None:
                closed_streams += 1
            elif line:
                print(f"[shard {shard_index + 1}/{shard_count}] {line}", flush=True)
    except KeyboardInterrupt:
        interrupted = True
        print("[parent] interrupted; stopping workers and merging durable results...", flush=True)
    finally:
        _stop_workers(processes)
        ok_count, total_count = merge_outputs(requests_path, canonical_path, shard_paths)
        print(f"[merge] status=ok completed={ok_count}/{total_count}", flush=True)

    failed_processes = [index + 1 for index, process in enumerate(processes) if process.returncode not in (0, None)]
    if interrupted:
        print("[parent] stopped safely; run this cell again to resume failed or missing requests.", flush=True)
        return
    if failed_processes:
        raise RuntimeError(f"Worker shards failed: {failed_processes}. Run again to resume.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--shard-dir", type=Path, required=True)
    parser.add_argument("--shard-count", type=int, default=4)
    parser.add_argument("--project", help="GCP project; defaults to GCP_PROJECT_ID.")
    return parser.parse_args()


def main() -> int:
    options = parse_args()
    run_parallel(
        requests_path=options.requests,
        canonical_path=options.output,
        shard_dir=options.shard_dir,
        shard_count=options.shard_count,
        project=options.project,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
