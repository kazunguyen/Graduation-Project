"""Evaluate frozen Delta-GRACE predictions with parser and coverage auditing."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "_shared"))
from delta_common import binary_metrics, contract_path, contract_provenance, load_evaluation_contract, read_jsonl  # noqa: E402


def load_parser():
    parser_spec = load_evaluation_contract()["inference_config"]["parser"]
    relative_path, function_name = parser_spec.split("::", 1)
    path = contract_path(relative_path)
    spec = importlib.util.spec_from_file_location("contract_parser", path)
    module = importlib.util.module_from_spec(spec); assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return getattr(module, function_name), path


def paired_bootstrap(rows: list[dict], baseline: dict[str, int], repeats: int, seed: int) -> dict:
    common = [row for row in rows if row["record_id"] in baseline]
    if not common:
        return {"n": 0}
    randomizer = random.Random(seed); f1_diff, mcc_diff = [], []
    for _ in range(repeats):
        sample = [randomizer.choice(common) for _ in common]
        current = binary_metrics(sample)
        base_rows = [{**row, "prediction": baseline[row["record_id"]]} for row in sample]
        base = binary_metrics(base_rows)
        if current["f1"] is not None and base["f1"] is not None: f1_diff.append(current["f1"] - base["f1"])
        if current["mcc"] is not None and base["mcc"] is not None: mcc_diff.append(current["mcc"] - base["mcc"])
    interval = lambda values: None if not values else [values[int(.025 * len(values))], values[int(.975 * len(values))]]
    f1_diff.sort(); mcc_diff.sort()
    return {"n": len(common), "repeats": repeats, "delta_f1_ci95": interval(f1_diff), "delta_mcc_ci95": interval(mcc_diff)}


def mcnemar_exact(rows: list[dict], baseline: dict[str, int]) -> dict:
    current_correct = [row["prediction"] == row["sealed_label"] for row in rows]
    baseline_correct = [baseline[row["record_id"]] == row["sealed_label"] for row in rows]
    current_only = sum(left and not right for left, right in zip(current_correct, baseline_correct))
    baseline_only = sum(right and not left for left, right in zip(current_correct, baseline_correct))
    discordant = current_only + baseline_only
    if not discordant:
        return {"current_only_correct": 0, "baseline_only_correct": 0, "exact_two_sided_p": 1.0}
    tail = sum(math.comb(discordant, index) for index in range(min(current_only, baseline_only) + 1)) / (2 ** discordant)
    return {"current_only_correct": current_only, "baseline_only_correct": baseline_only, "exact_two_sided_p": min(1.0, 2 * tail)}


def pairwise_causal(rows: list[dict]) -> dict | None:
    grouped: dict[str, dict[str, dict]] = {}
    for row in rows:
        if row.get("pair_id") and row.get("pair_side") in {"before", "after"}:
            grouped.setdefault(row["pair_id"], {})[row["pair_side"]] = row
    complete = [sides for sides in grouped.values() if {"before", "after"} <= sides.keys()]
    if not complete:
        return None
    correct = sum(sides["before"]["prediction"] == 1 and sides["after"]["prediction"] == 0 for sides in complete)
    return {"complete_pairs": len(complete), "correct_unsafe_to_fixed_orientation": correct, "pairwise_causal_accuracy": correct / len(complete)}


def load_prediction_checkpoint(path: Path) -> dict[str, dict]:
    """Load complete checkpoint rows and discard only a possibly torn final append."""
    if not path.exists():
        return {}
    with path.open("r+b") as stream:
        data = stream.read()
        if data and not data.endswith(b"\n"):
            last_newline = data.rfind(b"\n")
            stream.truncate(last_newline + 1 if last_newline >= 0 else 0)
            data = data[: last_newline + 1] if last_newline >= 0 else b""
    rows = {}
    for line_number, line in enumerate(data.splitlines(), start=1):
        try:
            row = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Corrupt prediction checkpoint {path}:{line_number}") from exc
        if not row.get("record_id"):
            raise ValueError(f"Prediction checkpoint row has no record_id: {path}:{line_number}")
        rows[row["record_id"]] = row
    return rows


def append_prediction_checkpoint(path: Path, row: dict, fingerprint: str, rows: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as stream:
        stream.write((json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    rows[row["record_id"]] = row
    progress = {"stage": "evaluation", "status": "running", "fingerprint": fingerprint, "record_count": len(rows), "checkpoint_file": str(path)}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, newline="\n") as stream:
        temp_path = Path(stream.name)
        json.dump(progress, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp_path, path.with_suffix(".progress.json"))


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, newline="\n") as stream:
        temp_path = Path(stream.name)
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp_path, path)


def atomic_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, newline="\n") as stream:
        temp_path = Path(stream.name)
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp_path, path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--responses", type=Path, default=HERE.parents[2] / "05_causal_inference" / "output" / "raw_responses.jsonl")
    parser.add_argument("--sealed-labels", type=Path, default=HERE.parents[2] / "00_target_manifest" / "output" / "sealed_labels.jsonl")
    parser.add_argument("--baseline", type=Path, default=None, help="JSONL with record_id and prediction for paired comparison")
    parser.add_argument("--output-dir", type=Path, default=HERE.parents[1] / "output")
    parser.add_argument("--bootstrap-repeats", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=20261007)
    parser.add_argument("--checkpoint-file", type=Path, default=None)
    parser.add_argument("--checkpoint-fingerprint", default=None)
    args = parser.parse_args()
    if args.checkpoint_file is None:
        digest = hashlib.sha256()
        _, parser_path = load_parser()
        for path in (args.responses, args.sealed_labels, *([args.baseline] if args.baseline else []), Path(__file__), parser_path):
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
        digest.update(f"{args.bootstrap_repeats}:{args.seed}".encode("ascii"))
        args.checkpoint_fingerprint = digest.hexdigest()
        args.checkpoint_file = args.output_dir / f"predictions.checkpoint.{args.checkpoint_fingerprint[:16]}.jsonl"
    elif args.checkpoint_fingerprint is None:
        raise ValueError("--checkpoint-fingerprint is required with --checkpoint-file")
    parse, _ = load_parser(); statuses = Counter(); prediction_rows = []
    labels = {row["record_id"]: int(row["sealed_label"]) for row in read_jsonl(args.sealed_labels) if row.get("sealed_label") in (0, 1)}
    checkpoint_rows = load_prediction_checkpoint(args.checkpoint_file)
    print(f"evaluation checkpoint: resuming {len(checkpoint_rows)} records; file={args.checkpoint_file}", flush=True)
    for row in read_jsonl(args.responses):
        record_id = row["record_id"]
        if record_id not in labels:
            raise ValueError(f"Missing sealed label for response record: {record_id}")
        prediction = checkpoint_rows.get(record_id)
        if prediction is None:
            result = parse(row.get("raw_response", ""))
            prediction = {"target_id": row.get("target_id", record_id), "record_id": record_id, "dataset": row["dataset"], "split": row["split"], "sealed_label": labels[record_id], "pair_id": row.get("pair_id"), "pair_side": row.get("pair_side"), "prediction": result.prediction, "parse_status": result.parse_status, "parse_method": result.parse_method, "selected_cards": row.get("selected_cards", []), "demonstration_ids": row.get("demonstration_ids", []), "prompt_sha256": row.get("prompt_sha256"), "raw_response": row.get("raw_response", "")}
            append_prediction_checkpoint(args.checkpoint_file, prediction, args.checkpoint_fingerprint, checkpoint_rows)
        statuses[prediction["parse_status"]] += 1
        prediction_rows.append(prediction)
        if len(prediction_rows) % 100 == 0:
            print(f"evaluation checkpoint: {len(prediction_rows)}", flush=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    atomic_jsonl(args.output_dir / "predictions.jsonl", prediction_rows)
    valid = [row for row in prediction_rows if row["prediction"] in (0, 1)]
    baseline_rows = [{**row, "prediction": 1} for row in valid]
    always_positive, always_negative = binary_metrics(baseline_rows), binary_metrics([{**row, "prediction": 0} for row in valid])
    invalid_rate = 0 if not prediction_rows else 1 - (len(valid) / len(prediction_rows))
    payload = {"input_rows": len(prediction_rows), "valid_rows": len(valid), "metric_population": "valid_predictions_only", "coverage": 0 if not prediction_rows else len(valid) / len(prediction_rows), "invalid_rate": invalid_rate, "parse_status_counts": dict(statuses), "delta_grace": binary_metrics(valid), "always_vulnerable": always_positive, "always_non_vulnerable": always_negative, "pairwise_causal": pairwise_causal(valid), "contract_provenance": contract_provenance()}
    if args.baseline:
        baseline = {row["record_id"]: int(row["prediction"]) for row in read_jsonl(args.baseline) if row.get("prediction") in (0, 1)}
        valid_ids = {row["record_id"] for row in valid}
        if set(baseline) != valid_ids:
            raise ValueError("Paired baseline must contain exactly the valid Delta-GRACE record IDs")
        payload["paired_bootstrap"] = paired_bootstrap(valid, baseline, args.bootstrap_repeats, args.seed)
        payload["mcnemar_exact"] = mcnemar_exact(valid, baseline)
    atomic_json(args.output_dir / "metrics.json", payload)
    progress = {"stage": "evaluation", "status": "complete", "fingerprint": args.checkpoint_fingerprint, "record_count": len(prediction_rows), "checkpoint_file": str(args.checkpoint_file)}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=args.checkpoint_file.parent, delete=False, newline="\n") as stream:
        temp_path = Path(stream.name)
        json.dump(progress, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp_path, args.checkpoint_file.with_suffix(".progress.json"))


if __name__ == "__main__":
    main()
