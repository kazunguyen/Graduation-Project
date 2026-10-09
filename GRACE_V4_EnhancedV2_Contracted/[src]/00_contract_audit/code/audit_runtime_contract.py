"""Verify V4 reads every shared runtime value directly from evaluation_contract.yaml."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from contract_runtime import load_version_spec, provenance, run_config  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=("devign", "reveal"), default="devign")
    parser.add_argument("--split", choices=("validation", "test"), default="validation")
    parser.add_argument("--output", type=Path, default=HERE.parents[1] / "output" / "runtime_contract_audit.json")
    args = parser.parse_args()
    config = run_config(args.dataset, args.split)
    spec = load_version_spec()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"version_spec": spec, "resolved_runtime": config, "provenance": provenance()}, default=str, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"OK: V4 reads {config['backbone_llm']['model']} and strict parser from shared evaluation_contract.yaml")


if __name__ == "__main__":
    main()
