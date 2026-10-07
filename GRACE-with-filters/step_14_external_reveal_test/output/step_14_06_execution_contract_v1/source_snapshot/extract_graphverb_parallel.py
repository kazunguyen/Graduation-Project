"""Stage 03: resumable, memory-bounded parallel GraphVerb extraction."""
from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path
from typing import Any

from grace_v2_core import graphverb


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def make_record(unit: dict[str, Any], joern_parse: str) -> dict[str, Any]:
    graph = graphverb(unit["code"], Path(joern_parse))
    return {"execution_unit_id": unit["execution_unit_id"], "code_hash": unit["code_hash"], "graph_verbal": graph, "graph_sha256": hashlib.sha256(graph.encode()).hexdigest()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=Path, required=True)
    parser.add_argument("--joern-parse", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--max-units", type=int, default=0)
    options = parser.parse_args()
    if options.workers < 1: raise ValueError("--workers must be at least 1")
    if not options.joern_parse.is_file(): raise FileNotFoundError(options.joern_parse)
    completed = {row["execution_unit_id"] for row in read_jsonl(options.output)} if options.output.exists() else set()
    pending = [row for row in read_jsonl(options.units) if row["execution_unit_id"] not in completed]
    if options.max_units: pending = pending[:options.max_units]
    print(f"GraphVerb: {len(completed)} completed; {len(pending)} pending; workers={options.workers}", flush=True)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    with options.output.open("a", encoding="utf-8") as handle, ProcessPoolExecutor(max_workers=options.workers) as pool:
        for index, record in enumerate(pool.map(make_record, pending, repeat(str(options.joern_parse)), chunksize=1), start=1):
            handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
            if index % 10 == 0 or index == len(pending):
                print(f"GraphVerb: {len(completed) + index}/{len(completed) + len(pending)} checkpointed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
