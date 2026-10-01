"""Attest the completed staged GRACE run without making any LLM/API call.

The result is intentionally labelled ``posthoc_attested``: it reconstructs
the concrete staged execution identity from durable artifacts, but does not
claim that the identity was frozen before the historical LLM calls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage07-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--grace-version", default="grace_staged_graphverb_bge_bm25_simsbt_posthoc_v1")
    parser.add_argument("--llm-model", default="publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas")
    return parser.parse_args()


def jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{number}") from exc


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
            count += 1
        temporary = Path(handle.name)
    os.replace(temporary, path)
    return count


def cache_key(code_hash: str, grace_version: str, pool_id: str, prompt_hash: str) -> str:
    return hashlib.sha256(f"{code_hash}|{grace_version}|{pool_id}|{prompt_hash}".encode()).hexdigest()


def trace_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Post-hoc staged GRACE trace v1",
        "type": "object",
        "required": ["record_id", "code_hash", "execution_unit_id", "member_record_ids", "fold_id", "grace_version", "execution_status", "prediction", "cache_key", "retrieval", "llm"],
        "properties": {
            "record_id": {"type": "string"}, "code_hash": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
            "execution_unit_id": {"type": "string"}, "member_record_ids": {"type": "array", "items": {"type": "string"}},
            "fold_id": {"type": ["integer", "null"], "minimum": 0}, "grace_version": {"type": "string"},
            "execution_status": {"enum": ["ok", "cached", "llm_failed", "parse_failed", "feature_failed"]},
            "prediction": {"type": ["integer", "null"], "enum": [0, 1, 2, None]}, "cache_key": {"type": "string"},
            "retrieval": {"type": "object"}, "llm": {"type": "object"}, "posthoc_attested": {"const": True},
            "timing": {"type": "object"}, "error": {"type": ["object", "null"]},
        },
        "additionalProperties": False,
    }


def main() -> int:
    args = parse_args()
    stage = args.stage07_dir.resolve()
    base = stage / "output" / "devign"
    artifact_paths = {
        "units": base / "01_units" / "units.jsonl",
        "retrieval": base / "02_retrieval" / "retrieval_candidates.jsonl",
        "graphs": base / "03_graphverb" / "graphverb.jsonl",
        "requests": base / "04_llm_requests" / "llm_requests.jsonl",
        "responses": base / "05_llm_responses" / "responses.shard_00_of_01.jsonl",
        "predictions": base / "06_predictions" / "grace_predictions.jsonl",
    }
    source_paths = {
        name: stage / "src" / name
        for name in ("grace_v2_core.py", "retrieval_core.py", "build_retrieval_candidates.py", "build_llm_requests.py")
    }
    missing = [str(path) for path in [*artifact_paths.values(), *source_paths.values()] if not path.is_file()]
    if missing:
        raise FileNotFoundError("Required inputs are missing: " + ", ".join(missing))
    output = args.output_dir.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite contract directory: {output}")

    units = list(jsonl(artifact_paths["units"]))
    by_unit = {row["execution_unit_id"]: row for row in units}
    if len(by_unit) != len(units):
        raise ValueError("Units contains duplicate execution_unit_id.")
    retrieval = {row["execution_unit_id"]: row for row in jsonl(artifact_paths["retrieval"])}
    graphs = {row["execution_unit_id"]: row for row in jsonl(artifact_paths["graphs"])}
    requests = {row["execution_unit_id"]: row for row in jsonl(artifact_paths["requests"])}
    responses = {row["execution_unit_id"]: row for row in jsonl(artifact_paths["responses"])}
    expected = set(by_unit)
    for name, table in (("retrieval", retrieval), ("graphs", graphs), ("requests", requests), ("responses", responses)):
        if set(table) != expected:
            raise ValueError(f"{name} coverage does not match units.")
    invalid = [unit_id for unit_id, row in responses.items() if row.get("status") != "ok" or row.get("prediction") not in (0, 1)]
    if invalid:
        raise ValueError(f"Cannot attest non-binary responses ({len(invalid)}); finish Stage 06 recovery first.")

    def traces() -> Iterable[dict[str, Any]]:
        for unit_id in sorted(expected):
            unit, candidate, request, response = by_unit[unit_id], retrieval[unit_id], requests[unit_id], responses[unit_id]
            scores = [float(demo["score"]) for demo in candidate["demos"]]
            yield {
                "record_id": unit["record_id"], "code_hash": unit["code_hash"], "execution_unit_id": unit_id,
                "member_record_ids": unit["member_record_ids"], "fold_id": unit.get("oof_fold"),
                "grace_version": args.grace_version, "execution_status": "ok", "prediction": int(response["prediction"]),
                "cache_key": cache_key(unit["code_hash"], args.grace_version, candidate["retrieval_pool_id"], request["prompt_sha256"]),
                "retrieval": {
                    "pool_id": candidate["retrieval_pool_id"], "top_k": candidate["demos"],
                    "top1_top2_margin": scores[0] - scores[1] if len(scores) > 1 else None,
                    "graph_sha256": graphs[unit_id].get("graph_sha256"),
                },
                "llm": {"provider": "Vertex AI", "model": args.llm_model, "prompt_hash": request["prompt_sha256"], "raw_response_hash": response.get("response_sha256"), "input_tokens": None, "output_tokens": None},
                "timing": {"latency_ms": response.get("latency_ms")}, "error": None, "posthoc_attested": True,
            }

    output.mkdir(parents=True)
    trace_path = output / "traces" / "grace_staged_traces.jsonl"
    trace_count = write_jsonl(trace_path, traces())
    snapshots: dict[str, dict[str, str]] = {}
    for name, source in source_paths.items():
        destination = output / "source_snapshot" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        snapshots[name] = {"sha256": sha256(source), "snapshot": str(destination.relative_to(output))}
    input_hashes = {name: sha256(path) for name, path in artifact_paths.items()}
    contract = {
        "contract_version": "grace_staged_posthoc_contract_v1",
        "provenance_status": "posthoc_attested",
        "grace_version": args.grace_version,
        "attestation": {
            "created_after_execution": True,
            "reuses_existing_llm_responses": True,
            "limitations": [
                "This identity was reconstructed after the LLM calls and was not frozen before them.",
                "It is a staged implementation contract, not a byte-identical assertion of the prior Step 06 V2 source snapshot.",
            ],
        },
        "implementation": {"graph_representation": "GraphVerb", "retrieval": "BGE + lexical BM25 + SimSBT BM25 weighted RRF/MMR", "retrieval_top_k": 4, "source_snapshots": snapshots},
        "llm": {"provider": "Vertex AI", "location": "global", "model": args.llm_model, "temperature": 0.0, "max_output_tokens": 1500},
        "cache": {"canonical_string": "{code_hash}|{grace_version}|{retrieval_pool_id}|{prompt_hash}", "hash_algorithm": "sha256", "reuse_requires_exact_match": True},
        "trace_schema_file": "schemas/grace_trace_posthoc.schema.json", "trace_file": "traces/grace_staged_traces.jsonl",
        "inputs_sha256": input_hashes,
    }
    write_json(output / "contract" / "grace_execution_contract_posthoc.json", contract)
    write_json(output / "schemas" / "grace_trace_posthoc.schema.json", trace_schema())
    report = {
        "artifact_version": "posthoc_staged_grace_attestation_v1", "contract_file": "contract/grace_execution_contract_posthoc.json",
        "trace_file": "traces/grace_staged_traces.jsonl", "trace_count": trace_count,
        "execution_units_by_split": dict(Counter(row["split"] for row in units)), "input_sha256": input_hashes,
        "provenance_status": "posthoc_attested", "llm_calls_made": 0,
    }
    write_json(output / "reports" / "posthoc_attestation.json", report)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
