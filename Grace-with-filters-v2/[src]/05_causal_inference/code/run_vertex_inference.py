"""Run frozen prompts with the exact Vertex AI backbone in evaluation_contract."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import contract_provenance, load_evaluation_contract, read_jsonl, write_json, write_jsonl  # noqa: E402


def retry_values(policy: str) -> tuple[int, float, float]:
    match = re.fullmatch(r"max_attempts=(\d+); exponential_backoff=(\d+)s\.\.(\d+)s; exhausted_request=invalid", policy)
    if not match:
        raise ValueError(f"Unsupported retry policy: {policy}")
    return int(match.group(1)), float(match.group(2)), float(match.group(3))


def load_checkpoint(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    rows: dict[str, dict] = {}
    with path.open("rb+") as stream:
        data = stream.read()
        if data and not data.endswith(b"\n"):
            last = data.rfind(b"\n")
            stream.truncate(last + 1 if last >= 0 else 0)
            data = data[: last + 1] if last >= 0 else b""
    for line in data.splitlines():
        row = json.loads(line)
        rows[row["record_id"]] = row
    return rows


def append_checkpoint(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as stream:
        stream.write((json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
        stream.flush(); os.fsync(stream.fileno())


def usage_metadata(response: object) -> dict[str, int | None]:
    usage = getattr(response, "usage_metadata", None)
    return {
        "prompt_tokens": getattr(usage, "prompt_token_count", None),
        "output_tokens": getattr(usage, "candidates_token_count", None),
        "total_tokens": getattr(usage, "total_token_count", None),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompts", type=Path, default=HERE.parents[1] / "output" / "prompts.jsonl")
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    parser.add_argument("--project", required=True, help="Vertex AI project; credentials are supplied by ADC.")
    parser.add_argument("--location", required=True, help="Vertex AI location for the contract backbone.")
    parser.add_argument("--limit", type=int, default=None, help="Smoke-test target subset only; retrieval pool remains full.")
    args = parser.parse_args()
    contract = load_evaluation_contract()
    backbone, config = contract["backbone_llm"], contract["inference_config"]
    if backbone["provider"] != "Vertex AI":
        raise SystemExit(f"Contract provider is not supported by this runner: {backbone['provider']}")
    attempts, initial_backoff, max_backoff = retry_values(config["retry_policy"])
    fingerprint = hashlib.sha256((args.prompts.read_bytes() + json.dumps({"contract": contract, "project": args.project, "location": args.location}, sort_keys=True).encode("utf-8"))).hexdigest()
    checkpoint_path = args.output_dir / f"raw_responses.checkpoint.{fingerprint[:16]}.jsonl"
    checkpoint = load_checkpoint(checkpoint_path)
    usage_totals = {"prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "records_with_usage": 0}
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise SystemExit("Install google-genai from requirements-cpu.txt in the inference environment.") from exc
    client = genai.Client(vertexai=True, project=args.project, location=args.location)
    generation = types.GenerateContentConfig(temperature=float(config["temperature"]), seed=int(config["seed"]), max_output_tokens=int(config["max_tokens"]))

    def infer():
        for index, item in enumerate(read_jsonl(args.prompts)):
            if item["record_id"] in checkpoint:
                yield checkpoint[item["record_id"]]
                continue
            response_text, error, used_attempts = "", None, 0
            usage = {"prompt_tokens": None, "output_tokens": None, "total_tokens": None}
            for attempt in range(1, attempts + 1):
                used_attempts = attempt
                try:
                    response = client.models.generate_content(model=backbone["model"], contents=item["prompt"], config=generation)
                    response_text = response.text or ""
                    usage = usage_metadata(response)
                    error = None
                    break
                except Exception as exc:  # exhausted requests remain invalid for the strict parser
                    error = repr(exc)
                    if attempt < attempts:
                        time.sleep(min(initial_backoff * (2 ** (attempt - 1)), max_backoff))
            row = {**item, "raw_response": response_text, "request_status": "ok" if error is None else "invalid_exhausted", "request_error": error, "request_attempts": used_attempts, "model": backbone["model"], "provider": backbone["provider"], "temperature": config["temperature"], "seed": config["seed"], "max_tokens": config["max_tokens"], "token_usage": usage, "checkpoint_fingerprint": fingerprint}
            append_checkpoint(checkpoint_path, row); checkpoint[row["record_id"]] = row
            if usage["total_tokens"] is not None:
                usage_totals["records_with_usage"] += 1
                for key in ("prompt_tokens", "output_tokens", "total_tokens"):
                    usage_totals[key] += int(usage[key] or 0)
            yield row
            if args.limit is not None and index + 1 >= args.limit:
                return

    count = write_jsonl(args.output_dir / "raw_responses.jsonl", infer())
    write_json(args.output_dir / "inference_manifest.json", {
        "count": count, "backbone_llm": backbone, "inference_config": config,
        "project": args.project, "location": args.location, "checkpoint_file": str(checkpoint_path), "checkpoint_fingerprint": fingerprint,
        "token_usage": usage_totals, "cost": {"status": "not_priced", "reason": "No price schedule is specified in the evaluation contract."}, "contract_provenance": contract_provenance(),
    })
    provenance = contract_provenance()
    ledger = {"run_id": f"delta_grace:{fingerprint[:16]}", "git_commit": provenance["git_commit_sha"], "contract_hash": provenance["contract_sha256"], "target_ids_path": str(args.prompts), "raw_responses_path": str(args.output_dir / "raw_responses.jsonl"), "model_provider": backbone["provider"], "model_revision": backbone["model"], "temperature": config["temperature"], "max_tokens": config["max_tokens"], "seed": config["seed"], "cost": "not_priced; token_usage=inference_manifest.json"}
    with (args.output_dir / "run_ledger.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ledger)); writer.writeheader(); writer.writerow(ledger)


if __name__ == "__main__":
    main()
