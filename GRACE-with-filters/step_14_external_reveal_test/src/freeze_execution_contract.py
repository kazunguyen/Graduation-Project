"""Step 14.05: freeze external-cascade GRACE identity before request creation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--llm-model", default="publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas")
    parser.add_argument("--grace-version", default="grace_external_reveal_bge_bm25_simsbt_graphverb_v2")
    parser.add_argument("--contract-filename", default="step_14_06_grace_execution_contract.json")
    options = parser.parse_args()
    output = options.output_dir.resolve()
    if output.exists():
        raise FileExistsError(f"Contract output exists: {output}; use a new versioned directory.")
    stage14 = Path(__file__).resolve().parent
    stage07 = stage14.parents[1] / "step_07_grace_staged" / "src"
    sources = {
        "prepare_grace_units.py": stage14 / "prepare_grace_units.py",
        "build_external_retrieval.py": stage14 / "build_external_retrieval.py",
        "build_external_llm_requests.py": stage14 / "build_external_llm_requests.py",
        "materialize_external_reliability_features.py": stage14 / "materialize_external_reliability_features.py",
        "run_graphverb.py": stage14 / "run_graphverb.py",
        "graphverb_joern.py": stage14 / "graphverb_joern.py",
        "run_llm_parallel.py": stage14 / "run_llm_parallel.py",
        "write_execution_traces.py": stage14 / "write_execution_traces.py",
        "grace_v2_core.py": stage07 / "grace_v2_core.py",
        "retrieval_core.py": stage07 / "retrieval_core.py",
        "extract_graphverb_parallel.py": stage07 / "extract_graphverb_parallel.py",
        "run_llm_requests.py": stage07 / "run_llm_requests.py",
        "run_llm_parallel.py": stage07 / "run_llm_parallel.py",
    }
    missing = [str(path) for path in sources.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Freeze only after all required scripts exist: " + ", ".join(missing))
    output.mkdir(parents=True)
    frozen = {}
    for name, source in sources.items():
        target = output / "source_snapshot" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        frozen[name] = {"sha256": digest(source), "snapshot": str(target.relative_to(output))}
    fingerprint = hashlib.sha256("\n".join(f"{name}:{item['sha256']}" for name, item in sorted(frozen.items())).encode()).hexdigest()
    contract = {
        "contract_version": "grace_staged_execution_contract_v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "frozen_before_stage": "step_14_07_llm_request_creation",
        "grace_version": options.grace_version,
        "implementation_source_fingerprint": fingerprint,
        "sources": frozen,
        "implementation": {"graph_representation": "GraphVerb", "retrieval_top_k": 4, "retrieval_pool": "devign_outer_train_only"},
        "llm": {"provider": "Vertex AI", "location": "global", "model": options.llm_model, "temperature": 0.0, "max_output_tokens": 1500},
        "cache": {"canonical_string": "{code_hash}|{grace_version}|{retrieval_pool_id}|{prompt_hash}", "hash_algorithm": "sha256"},
    }
    atomic_json(output / options.contract_filename, contract)
    print(json.dumps({"output_dir": str(output), "grace_version": options.grace_version, "source_fingerprint": fingerprint}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
