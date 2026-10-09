"""Snapshot completed Joern graph artifacts while the main graph stage runs.

The main pipeline writes graphs.jsonl at the end of its batch. This helper
reconstructs already completed graph rows from per-target CPG/PDG artifacts
into a separate, atomically replaced progress file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from pipeline import parse_dot  # noqa: E402


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, newline="\n") as stream:
        temp = Path(stream.name)
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    targets = read_jsonl(args.targets)
    final_rows = {row["record_id"]: row for row in read_jsonl(args.output / "graphs.jsonl")}
    checkpoint_rows = {row["record_id"]: row for row in read_jsonl(args.output / "graphs.live_checkpoint.jsonl")}
    active_processes = subprocess.run(["ps", "-eo", "args="], check=True, capture_output=True, text=True).stdout.splitlines()
    running_cpg_paths = [line for line in active_processes if "joern-parse" in line or "joern-export" in line]

    rows: dict[str, dict[str, Any]] = {}
    rows.update(checkpoint_rows)
    rows.update(final_rows)
    reconstructed = 0
    active_skipped = 0
    for target in targets:
        record_id = target["record_id"]
        current = rows.get(record_id)
        if current and current.get("code_sha256") == target["code_sha256"] and current.get("graph_status") == "joern_exported":
            continue

        key = hashlib.sha256(record_id.encode("utf-8")).hexdigest()[:24]
        card_dir = args.output / "cpg" / key
        if any(f"/cpg/{key}/" in process for process in running_cpg_paths):
            active_skipped += 1
            continue

        dot_dir = card_dir / "pdg"
        cpg = card_dir / "target.bin"
        dots = list(dot_dir.glob("*.dot")) if dot_dir.is_dir() else []
        if not cpg.is_file() or cpg.stat().st_size == 0 or not dots:
            continue
        nodes, edges = parse_dot(dot_dir)
        if not nodes and not edges:
            continue
        rows[record_id] = {
            "record_id": record_id,
            "code_sha256": target["code_sha256"],
            "graph_status": "joern_exported",
            "nodes": nodes,
            "edges": edges,
            "checkpoint_source": "completed_cpg_pdg_artifacts",
        }
        reconstructed += 1

    ordered = [rows[target["record_id"]] for target in targets if target["record_id"] in rows]
    checkpoint_path = args.output / "graphs.live_checkpoint.jsonl"
    atomic_jsonl(checkpoint_path, ordered)
    manifest = {
        "checkpoint_created_at_utc": datetime.now(timezone.utc).isoformat(),
        "target_count": len(targets),
        "checkpoint_row_count": len(ordered),
        "complete_graph_count": sum(row.get("graph_status") == "joern_exported" for row in ordered),
        "reconstructed_this_snapshot": reconstructed,
        "active_targets_skipped": active_skipped,
        "pending_or_failed_count": len(targets) - sum(row.get("graph_status") == "joern_exported" and row.get("code_sha256") == target["code_sha256"] for target in targets for row in [rows.get(target["record_id"], {})]),
        "checkpoint_file": str(checkpoint_path),
        "note": "Progress snapshot only; the main pipeline owns graphs.jsonl and writes its final complete manifest at batch end.",
    }
    manifest_path = args.output / "graphs.live_checkpoint_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
