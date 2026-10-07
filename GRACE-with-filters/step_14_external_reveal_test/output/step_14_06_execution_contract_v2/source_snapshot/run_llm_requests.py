"""Resumable, shardable Vertex caller for pre-built GRACE prompt requests.

This script intentionally performs no retrieval, Joern work, or prompt build.
It accepts JSONL rows with at least ``request_id`` and ``prompt``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import time
from pathlib import Path
from collections.abc import Iterator
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--completed-output",
        type=Path,
        help="Optional canonical output whose successful request IDs must be skipped.",
    )
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--project", default=os.environ.get("GCP_PROJECT_ID"))
    parser.add_argument("--location", default="global")
    parser.add_argument("--model", default="publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas")
    parser.add_argument("--max-output-tokens", type=int, default=1500)
    parser.add_argument("--max-attempts", type=int, default=5)
    parser.add_argument("--retry-base-seconds", type=float, default=5.0)
    parser.add_argument("--retry-max-seconds", type=float, default=120.0)
    parser.add_argument("--execute", action="store_true", help="Required before a Vertex request is sent.")
    return parser.parse_args()


def iter_jsonl(path: Path, *, tolerate_partial_last_line: bool = False) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                if tolerate_partial_last_line:
                    print(f"warning: ignored incomplete output line {line_number} in {path}", flush=True)
                    continue
                raise


def read_jsonl(path: Path, *, tolerate_partial_last_line: bool = False) -> list[dict[str, Any]]:
    return list(iter_jsonl(path, tolerate_partial_last_line=tolerate_partial_last_line))


def successful_ids(path: Path | None) -> set[str]:
    if path is None or not path.exists():
        return set()
    return {
        row["request_id"]
        for row in iter_jsonl(path, tolerate_partial_last_line=True)
        if row.get("request_id") and is_success(row)
    }


def shard_of(request_id: str, count: int) -> int:
    return int(hashlib.sha256(request_id.encode()).hexdigest()[:16], 16) % count


def parse_prediction(response: str) -> int:
    last = " ".join(response.strip().splitlines()[-3:]).lower()
    if "non-vulnerable" in last or "non vulnerable" in last:
        return 0
    if "vulnerable" in last:
        return 1
    return 2


def is_success(row: dict[str, Any]) -> bool:
    """Only a parsed binary verdict is a cacheable completed GRACE request."""
    return row.get("status") == "ok" and row.get("prediction") in (0, 1)


def append(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_separator = False
    if path.exists() and path.stat().st_size:
        with path.open("rb") as existing:
            existing.seek(-1, os.SEEK_END)
            needs_separator = existing.read(1) != b"\n"
    with path.open("a", encoding="utf-8") as handle:
        if needs_separator:
            # Isolate a partial final line left by an abruptly stopped process.
            handle.write("\n")
        handle.write(json.dumps(row, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def main() -> int:
    options = parse_args()
    if options.shard_count < 1 or not 0 <= options.shard_index < options.shard_count:
        raise ValueError("Invalid shard count/index.")
    if not options.execute:
        raise ValueError("Pass --execute to send LLM requests.")
    if not options.project:
        raise ValueError("Set GCP_PROJECT_ID or pass --project.")
    completed = successful_ids(options.output) | successful_ids(options.completed_output)
    pending: list[dict[str, Any]] = []
    for row in iter_jsonl(options.requests.resolve()):
        if not row.get("request_id") or not row.get("prompt"):
            raise ValueError("Every request needs request_id and prompt.")
        if shard_of(row["request_id"], options.shard_count) == options.shard_index and row["request_id"] not in completed:
            pending.append(row)
    import vertexai
    from vertexai.generative_models import GenerationConfig, GenerativeModel
    vertexai.init(project=options.project, location=options.location)
    model = GenerativeModel(options.model)
    for index, request in enumerate(pending, start=1):
        started = time.perf_counter(); response = ""; error: dict[str, str] | None = None
        for attempt in range(1, options.max_attempts + 1):
            try:
                response = model.generate_content(request["prompt"], generation_config=GenerationConfig(temperature=0.0, max_output_tokens=options.max_output_tokens)).text.strip()
                break
            except Exception as exc:
                error = {"type": type(exc).__name__, "message": str(exc)[:500]}
                if attempt < options.max_attempts:
                    # Exponential backoff with jitter prevents concurrent shards from
                    # retrying a 429 in lockstep and creating another request spike.
                    backoff = min(options.retry_max_seconds, options.retry_base_seconds * 2 ** (attempt - 1))
                    time.sleep(backoff * random.uniform(0.75, 1.25))
        prediction = parse_prediction(response) if response else None
        status = "ok" if prediction in (0, 1) else ("parse_failed" if response else "llm_failed")
        if status == "parse_failed":
            error = {"type": "ParseError", "message": "The final response did not contain an accepted binary verdict."}
        append(options.output, {"request_id": request["request_id"], "execution_unit_id": request.get("execution_unit_id"), "record_id": request.get("record_id"), "code_hash": request.get("code_hash"), "route": request.get("route"), "grace_prediction": request.get("grace_prediction"), "reliability_probability": request.get("reliability_probability"), "verifier_version": request.get("verifier_version"), "grace_version": request.get("grace_version"), "execution_contract_sha256": request.get("execution_contract_sha256"), "cache_key": request.get("cache_key"), "status": status, "prediction": prediction, "response": response, "response_sha256": hashlib.sha256(response.encode()).hexdigest() if response else None, "latency_ms": round((time.perf_counter() - started) * 1000, 2), "error": error})
        print(f"[{index}/{len(pending)}] status={status}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
