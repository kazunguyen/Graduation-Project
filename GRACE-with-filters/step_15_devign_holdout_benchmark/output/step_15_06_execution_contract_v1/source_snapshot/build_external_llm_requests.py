"""Step 14.06: join external code, regenerated GraphVerb and Devign demos."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


STAGE07_SRC = Path(__file__).resolve().parents[2] / "step_07_grace_staged" / "src"
sys.path.insert(0, str(STAGE07_SRC))
from grace_v2_core import prompt  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-units", type=Path, required=True)
    parser.add_argument("--devign-units", type=Path, required=True)
    parser.add_argument("--retrieval", type=Path, required=True)
    parser.add_argument("--graphverb", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--requests-filename", default="step_14_07_llm_requests.jsonl")
    parser.add_argument("--manifest-filename", default="step_14_07_llm_requests_manifest.json")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read(path: Path) -> list[dict[str, Any]]:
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


def main() -> int:
    options = parse_args()
    files = (options.external_units, options.devign_units, options.retrieval, options.graphverb, options.contract)
    if any(not path.is_file() for path in files):
        raise FileNotFoundError("One or more LLM request inputs are missing.")
    output = options.output_dir.resolve()
    manifest_path = output / options.manifest_filename
    hashes = {path.name: sha256(path) for path in files}
    if output.exists():
        if not options.resume or not manifest_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != hashes:
            raise ValueError("Resume refused: inputs changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0
    contract = json.loads(options.contract.read_text(encoding="utf-8"))
    if contract.get("contract_version") != "grace_staged_execution_contract_v1":
        raise ValueError("Expected a frozen Step 14 execution contract.")
    version = str(contract["grace_version"])
    contract_hash = sha256(options.contract)
    units = read(options.external_units)
    code_by_record = {row["record_id"]: row["code"] for row in read(options.devign_units)}
    code_by_record.update({row["record_id"]: row["code"] for row in units})
    retrieval = {row["execution_unit_id"]: row for row in read(options.retrieval)}
    graph_rows = read(options.graphverb)
    if any(row.get("graph_verbal") == "(No graph information available)" for row in graph_rows):
        raise ValueError("GraphVerb artifact contains placeholder rows; rerun Step 14.05 with the fail-fast v2 adapter.")
    if any(row.get("graphverb_version") != "joern_neo4jcsv_fail_fast_v2" for row in graph_rows):
        raise ValueError("GraphVerb artifact is not the v2 Joern/Neo4j-CSV artifact.")
    graphs = {row["execution_unit_id"]: row["graph_verbal"] for row in graph_rows}
    if set(retrieval) != {row["execution_unit_id"] for row in units} or set(graphs) != set(retrieval):
        raise ValueError("External units, retrieval and GraphVerb coverage differs.")
    requests = []
    for unit in units:
        item = retrieval[unit["execution_unit_id"]]
        demos = [{**demo, "code": code_by_record[demo["record_id"]]} for demo in item["demos"]]
        rendered = prompt(unit["code"], graphs[unit["execution_unit_id"]], demos)
        prompt_hash = hashlib.sha256(rendered.encode()).hexdigest()
        cache_key = hashlib.sha256(f"{unit['code_hash']}|{version}|{item['retrieval_pool_id']}|{prompt_hash}".encode()).hexdigest()
        request_id = hashlib.sha256(f"{unit['code_hash']}|{item['retrieval_pool_id']}|{prompt_hash}".encode()).hexdigest()
        requests.append({"request_id": request_id, "execution_unit_id": unit["execution_unit_id"], "code_hash": unit["code_hash"], "prompt": rendered, "prompt_sha256": prompt_hash, "retrieval_pool_id": item["retrieval_pool_id"], "grace_version": version, "execution_contract_sha256": contract_hash, "cache_key": cache_key})
    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output / options.requests_filename, sorted(requests, key=lambda row: row["request_id"]))
    manifest = {"artifact_version": "step_14_07_external_llm_requests_v1", "input_sha256": hashes, "rows": len(requests), "requests_filename": options.requests_filename, "grace_version": version, "execution_contract_sha256": contract_hash, "test_labels_used": False}
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
