"""Audit immutable inputs and exercise the shared response parser."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import CONTRACT_ROOT, EVALUATION_CONTRACT, contract_path, contract_provenance, load_evaluation_contract, parquet_columns, write_json, write_jsonl  # noqa: E402


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_parser(path: Path):
    spec = importlib.util.spec_from_file_location("contract_parser", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load parser: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    args = parser.parse_args()
    evaluation_contract = load_evaluation_contract()
    required = [
        CONTRACT_ROOT / "datasets" / "dataset_manifest.json",
        CONTRACT_ROOT / "datasets" / "canonical_schema.yaml",
        CONTRACT_ROOT / "schemas" / "canonical_record.schema.json",
        CONTRACT_ROOT / "schemas" / "llm_response.schema.json",
        CONTRACT_ROOT / "prompt" / "prompt_template.txt",
        CONTRACT_ROOT / "parser" / "parse_prediction.py",
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit(f"Contract incomplete: {missing}")
    parser_path = contract_path(evaluation_contract["inference_config"]["parser"].split("::", 1)[0])
    if parser_path.resolve() != (CONTRACT_ROOT / "parser" / "parse_prediction.py").resolve():
        raise SystemExit("Pipeline parser does not match evaluation_contract.yaml")
    manifest = json.loads((CONTRACT_ROOT / "datasets" / "dataset_manifest.json").read_text(encoding="utf-8"))
    parquet_reports = []
    for entry in manifest["files"]:
        path = CONTRACT_ROOT / "datasets" / entry["path"]
        parquet_reports.append({
            "dataset": entry["dataset"],
            "split": entry["split"],
            "path": str(path),
            "exists": path.is_file(),
            "columns": sorted(parquet_columns(path)),
        })
    parser_module = load_parser(CONTRACT_ROOT / "parser" / "parse_prediction.py")
    parse = getattr(parser_module, "parse_prediction")
    cases = [
        "1", "0", "FINAL_LABEL: 1\n1", "FINAL_LABEL: 0\n0",
        "Vulnerable", "Non-vulnerable", "Non-vulnerable (0)", "Label: Non-vulnerable (0)",
        "", "malformed verdict", "The answer is 1 but final is 0\n0",
    ]
    parsed = []
    for content in cases:
        try:
            result = parse(content)
            parsed.append({"content": content, "prediction": result.prediction, "parse_status": result.parse_status, "parse_method": result.parse_method, "raised": False})
        except Exception as exc:  # The audit must record parser failures, not hide them.
            parsed.append({"content": content, "result": None, "raised": True, "error": repr(exc)})
    write_jsonl(args.output_dir / "parser_cases.jsonl", parsed)
    write_json(args.output_dir / "contract_audit.json", {
        "contract_root": str(CONTRACT_ROOT),
        "files": [{"path": str(path.relative_to(CONTRACT_ROOT)), "sha256": digest(path)} for path in required],
        "parquet": parquet_reports,
        "parser_case_count": len(parsed),
        "parser_failures": sum(item["raised"] for item in parsed),
        "evaluation_contract": str(EVALUATION_CONTRACT),
        "contract_provenance": contract_provenance(),
    })


if __name__ == "__main__":
    main()
