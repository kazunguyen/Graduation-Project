"""Step 14.05: resumable, fail-fast GraphVerb extraction.

The old Stage 07 wrapper expected ``nodes.csv``/``edges.csv`` and swallowed
Joern failures.  This runner uses the current Joern adapter and refuses to
finish if a placeholder graph is produced.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path
from typing import Any

from graphverb_joern import PLACEHOLDER, graphverb, resolve_export_tool


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def make_record(unit: dict[str, Any], joern_parse: str, joern_export: str | None, timeout: int) -> dict[str, Any]:
    graph = graphverb(unit["code"], Path(joern_parse), Path(joern_export) if joern_export else None, timeout=timeout)
    if graph == PLACEHOLDER:
        raise RuntimeError(f"GraphVerb returned a placeholder for {unit['execution_unit_id']}")
    return {
        "execution_unit_id": unit["execution_unit_id"],
        "code_hash": unit["code_hash"],
        "graph_verbal": graph,
        "graph_sha256": hashlib.sha256(graph.encode()).hexdigest(),
        "graphverb_version": "joern_neo4jcsv_fail_fast_v2",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=Path, required=True)
    parser.add_argument("--joern-parse", type=Path, required=True)
    parser.add_argument("--joern-export", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--max-units", type=int, default=0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--manifest", type=Path)
    options = parser.parse_args()
    if options.workers < 1 or options.timeout < 1:
        raise ValueError("--workers and --timeout must be positive")
    if os.name == "nt" and options.workers > 1:
        # Some restricted Windows/Jupyter hosts deny multiprocessing pipes
        # (WinError 5).  Keep the run resumable instead of failing before the
        # first Joern job; WSL/POSIX still uses the requested parallelism.
        print("GraphVerb v2: Windows host detected; using workers=1", flush=True)
        options.workers = 1
    if not options.units.is_file() or not options.joern_parse.is_file():
        raise FileNotFoundError("Units or joern-parse is missing.")
    units = read_jsonl(options.units)
    if options.max_units:
        units = units[: options.max_units]
    if len({row["execution_unit_id"] for row in units}) != len(units):
        raise ValueError("Units contain duplicate execution_unit_id values.")
    output = options.output.resolve()
    manifest = (options.manifest or output.with_name(output.stem + "_manifest.json")).resolve()
    adapter_source = Path(__file__).with_name("graphverb_joern.py").resolve()
    adapter_sha256 = sha256(adapter_source)
    completed: dict[str, dict[str, Any]] = {}
    if output.exists():
        if not options.resume:
            raise FileExistsError(f"Output exists: {output}; use --resume or a new versioned directory.")
        if manifest.is_file():
            old_manifest = json.loads(manifest.read_text(encoding="utf-8"))
            if old_manifest.get("input_sha256") != sha256(options.units):
                raise ValueError("Resume refused: units input changed.")
            if old_manifest.get("graphverb_source_sha256") not in (None, adapter_sha256):
                raise ValueError("Resume refused: GraphVerb adapter source changed; use a new output path.")
        for row in read_jsonl(output):
            if row.get("graph_verbal") == PLACEHOLDER:
                raise ValueError("Existing GraphVerb output contains placeholders; use a new output path.")
            execution_unit_id = row.get("execution_unit_id")
            if not execution_unit_id or execution_unit_id in completed:
                raise ValueError(f"Invalid or duplicate checkpoint row in {output}.")
            completed[execution_unit_id] = row
    expected = {row["execution_unit_id"] for row in units}
    if not set(completed).issubset(expected):
        raise ValueError("GraphVerb checkpoint contains an unknown execution unit.")
    pending = [row for row in units if row["execution_unit_id"] not in completed]
    output.parent.mkdir(parents=True, exist_ok=True)
    print(f"GraphVerb v2: {len(completed)} completed; {len(pending)} pending; workers={options.workers}", flush=True)
    if pending:
        with output.open("a", encoding="utf-8") as handle:
            if options.workers == 1:
                iterator = (
                    make_record(unit, str(options.joern_parse), str(options.joern_export) if options.joern_export else None, options.timeout)
                    for unit in pending
                )
            else:
                pool = ProcessPoolExecutor(max_workers=options.workers)
                iterator = pool.map(
                    make_record,
                    pending,
                    repeat(str(options.joern_parse)),
                    repeat(str(options.joern_export) if options.joern_export else None),
                    repeat(options.timeout),
                    chunksize=1,
                )
            try:
                for index, record in enumerate(iterator, start=1):
                    handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                    handle.flush()
                    completed[record["execution_unit_id"]] = record
                    if index % 10 == 0 or index == len(pending):
                        print(f"GraphVerb v2: {len(completed)}/{len(units)} checkpointed", flush=True)
            finally:
                if options.workers != 1:
                    pool.shutdown()
    if set(completed) != expected:
        raise RuntimeError(f"GraphVerb coverage incomplete: {len(completed)}/{len(expected)}")
    rows = [completed[row["execution_unit_id"]] for row in units]
    placeholders = sum(row.get("graph_verbal") == PLACEHOLDER for row in rows)
    if placeholders:
        raise RuntimeError(f"GraphVerb produced {placeholders} placeholders; refusing to continue.")
    export_tool = resolve_export_tool(options.joern_parse, options.joern_export)
    atomic_json(manifest, {
        "artifact_version": "step_14_05_graphverb_v2",
        "graphverb_version": "joern_neo4jcsv_fail_fast_v2",
        "input_sha256": sha256(options.units),
        "graphverb_source_sha256": adapter_sha256,
        "joern_parse": str(options.joern_parse.resolve()),
        "joern_export": str(export_tool.resolve()),
        "rows": len(rows),
        "placeholders": placeholders,
        "workers": options.workers,
        "test_labels_used": False,
    })
    print(json.dumps({"rows": len(rows), "placeholders": placeholders, "output": str(output), "manifest": str(manifest)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
