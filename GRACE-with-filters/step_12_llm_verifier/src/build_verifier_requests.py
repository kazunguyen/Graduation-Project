"""Build optional Phase-F validation-only LLM verifier requests.

This is separate from the Step-09 reliability model and Step-10 mathematical
routing policy.  Only records routed to ``uncertain_review`` or
``low_confidence_review`` are included.  The prompt asks for an independent
security verdict and requires a binary final line so the existing resumable
Vertex runner can be reused.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


REVIEW_ROUTES = {"uncertain_review", "low_confidence_review"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=Path, required=True)
    parser.add_argument("--retrieval", type=Path, required=True)
    parser.add_argument("--graphverb", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True, help="Step 09 validation_predictions.jsonl")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verifier-version", default="grace_llm_verifier_v1")
    parser.add_argument("--limit", type=int, help="Optional validation-only smoke-test limit; never use this for final evaluation.")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def verifier_prompt(code: str, graph: str, demos: list[dict[str, Any]], grace_prediction: int, reliability_probability: float) -> str:
    text = """You are an independent senior C/C++ security verifier.

Re-evaluate the function below. The previous GRACE result and retrieval
examples are evidence only; they may be wrong. Do not simply copy the previous
label. Check externally controlled inputs, dangerous sinks, bounds, integer
overflow, null handling, lifetime, and error paths. Use the graph summary and
reference examples as supporting evidence, not as ground truth.

[Function]
""" + code[:5000] + "\n\n[Graph summary]\n" + graph[:2500]
    text += f"\n\n[Previous GRACE label]\n{grace_prediction}\n[Estimated GRACE reliability]\n{reliability_probability:.6f}\n\n[Reference examples]\n"
    for index, demo in enumerate(demos, 1):
        text += f"Example {index} ({demo['label']}, retrieval_score={float(demo['score']):.8f}):\n{demo['code'][:1600]}\n\n"
    return text + """[Required output]
Explain the decisive evidence briefly. On the final line output exactly one of:
Vulnerable
Non-vulnerable
"""


def main() -> int:
    options = parse_args()
    paths = [options.units, options.retrieval, options.graphverb, options.predictions]
    if any(not path.is_file() for path in paths):
        raise FileNotFoundError("All input JSONL files must exist.")
    if options.output.exists():
        if not options.resume:
            raise FileExistsError(f"Output exists: {options.output}; choose a new path or use --resume.")
        existing = read_jsonl(options.output)
        print(json.dumps({"resumed": True, "output": str(options.output), "requests": len(existing)}, indent=2))
        return 0
    units = {row["execution_unit_id"]: row for row in read_jsonl(options.units) if row.get("split") == "validation"}
    retrieval = {row["execution_unit_id"]: row for row in read_jsonl(options.retrieval)}
    graphverb = {row["execution_unit_id"]: row for row in read_jsonl(options.graphverb)}
    predictions = {row["record_id"]: row for row in read_jsonl(options.predictions)}
    code_by_record = {row["record_id"]: row["code"] for row in read_jsonl(options.units)}
    rows: list[dict[str, Any]] = []
    route_counts: dict[str, int] = {}
    for unit_id, unit in units.items():
        record_ids = unit.get("member_record_ids", [unit["record_id"]])
        if len(record_ids) != 1:
            raise ValueError(f"Validation execution unit must have one member: {unit_id}")
        record_id = record_ids[0]
        prediction = predictions.get(record_id)
        if prediction is None:
            raise ValueError(f"Missing reliability prediction for {record_id}")
        route = prediction["route"]
        route_counts[route] = route_counts.get(route, 0) + 1
        if route not in REVIEW_ROUTES:
            continue
        retrieval_row = retrieval.get(unit_id)
        graph_row = graphverb.get(unit_id)
        if retrieval_row is None or graph_row is None:
            raise ValueError(f"Missing retrieval/GraphVerb row for {unit_id}")
        demos = []
        for demo in retrieval_row["demos"]:
            if demo["record_id"] not in code_by_record:
                raise ValueError(f"Missing demo code {demo['record_id']}")
            demos.append({**demo, "code": code_by_record[demo["record_id"]]})
        prompt = verifier_prompt(unit["code"], graph_row.get("graph_verbal", ""), demos, int(prediction["grace_prediction"]), float(prediction["reliability_probability"]))
        prompt_hash = sha256_text(prompt)
        request_id = sha256_text(f"{unit['code_hash']}|{options.verifier_version}|{prompt_hash}")
        rows.append({
            "request_id": request_id,
            "execution_unit_id": unit_id,
            "record_id": record_id,
            "code_hash": unit["code_hash"],
            "route": route,
            "grace_prediction": int(prediction["grace_prediction"]),
            "reliability_probability": float(prediction["reliability_probability"]),
            "verifier_version": options.verifier_version,
            "prompt": prompt,
            "prompt_sha256": prompt_hash,
            "cache_key": sha256_text(f"{unit['code_hash']}|{options.verifier_version}|{prompt_hash}"),
        })
    rows.sort(key=lambda row: row["record_id"])
    if options.limit is not None:
        if options.limit < 1:
            raise ValueError("limit must be positive.")
        rows = rows[: options.limit]
    atomic_jsonl(options.output, rows)
    print(json.dumps({"resumed": False, "output": str(options.output), "requests": len(rows), "route_counts": route_counts, "api_calls_if_executed": len(rows), "verifier_version": options.verifier_version}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
