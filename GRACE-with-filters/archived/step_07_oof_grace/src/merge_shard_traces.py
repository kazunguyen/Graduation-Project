"""Validate and merge isolated Step 7 shard traces into one OOF trace file."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execution-manifest", type=Path, required=True)
    parser.add_argument("--run-root", type=Path, required=True, help="The base --output-dir passed to every shard.")
    parser.add_argument("--output", type=Path, help="Defaults to <run-root>/merged/traces/grace_oof_traces.jsonl.")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ValueError(f"Malformed JSONL in {path}, line {line_number}") from error
    return rows


def main() -> int:
    options = parse_args()
    run_root = options.run_root.resolve()
    expected = {row["execution_unit_id"] for row in read_jsonl(options.execution_manifest.resolve())}
    trace_paths = sorted(run_root.rglob("grace_oof_traces*.jsonl"))
    # Do not re-ingest a prior merge if the command is re-run.
    trace_paths = [path for path in trace_paths if "merged" not in path.parts]
    if not trace_paths:
        raise FileNotFoundError(f"No shard trace files found under {run_root}")
    traces: dict[str, dict[str, Any]] = {}
    duplicate_ids: list[str] = []
    for path in trace_paths:
        for row in read_jsonl(path):
            unit_id = row.get("execution_unit_id")
            if not unit_id:
                raise ValueError(f"Trace row in {path} has no execution_unit_id")
            if unit_id in traces:
                duplicate_ids.append(unit_id)
            else:
                traces[unit_id] = row
    unexpected = sorted(set(traces) - expected)
    missing = sorted(expected - set(traces))
    if duplicate_ids or unexpected or missing:
        report = {
            "trace_files": [str(path) for path in trace_paths],
            "expected_units": len(expected),
            "observed_units": len(traces),
            "duplicate_execution_unit_ids": sorted(set(duplicate_ids)),
            "unexpected_execution_unit_ids": unexpected,
            "missing_execution_unit_ids": missing,
        }
        raise ValueError("Shard traces are incomplete or overlapping:\n" + json.dumps(report, indent=2))
    merged = sorted(traces.values(), key=lambda row: (int(row["fold_id"]), row["code_hash"]))
    output = (options.output or run_root / "merged" / "traces" / "grace_oof_traces.jsonl").resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for row in merged:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    report = {
        "status": "complete",
        "trace_files": [str(path) for path in trace_paths],
        "merged_trace": str(output),
        "execution_units": len(merged),
        "execution_status_counts": dict(sorted(Counter(row["execution_status"] for row in merged).items())),
        "prediction_counts": dict(sorted(Counter(str(row.get("prediction")) for row in merged).items())),
    }
    report_path = output.parents[1] / "reports" / "merge_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
