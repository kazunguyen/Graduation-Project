"""Sweep and freeze a pre-filter skip threshold using validation data only."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


VALIDATION_SPLITS = {"val", "validation"}
POLICY_ORDER = (
    "strict_zero_missed",
    "at_most_1_missed",
    "at_most_0_5pct_vulnerable",
    "target_10pct_skip",
    "target_25pct_skip",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True, help="Step 04 prefilter_predictions.jsonl")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--freeze-policy", choices=POLICY_ORDER)
    parser.add_argument("--prefilter-bundle", type=Path, help="Step 04 models/prefilter_bundle.joblib; required when freezing")
    parser.add_argument("--training-config", type=Path, help="Step 04 reports/training_config.json; required when freezing")
    parser.add_argument("--allow-unsafe-cost-policy", action="store_true", help="Required to freeze target_* policies, which have no safety constraint")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> dict[str, float]:
    """Two-sided 95% Wilson interval for a binomial proportion."""
    if trials == 0:
        return {"low": 0.0, "high": 0.0}
    proportion = successes / trials
    denominator = 1.0 + z * z / trials
    centre = (proportion + z * z / (2.0 * trials)) / denominator
    radius = z * math.sqrt((proportion * (1.0 - proportion) + z * z / (4.0 * trials)) / trials) / denominator
    return {"low": max(0.0, centre - radius), "high": min(1.0, centre + radius)}


def load_validation(path: Path) -> tuple[list[tuple[float, int]], dict[str, int]]:
    validation: list[tuple[float, int]] = []
    split_counts: dict[str, int] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            split = str(row.get("split", ""))
            split_counts[split] = split_counts.get(split, 0) + 1
            if split not in VALIDATION_SPLITS:
                continue
            try:
                probability = float(row["p_vulnerable"])
                target = int(row["target"])
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"Invalid validation prediction at line {line_number}.") from error
            if not 0.0 <= probability <= 1.0 or target not in (0, 1):
                raise ValueError(f"Invalid validation probability or target at line {line_number}.")
            validation.append((probability, target))
    if not validation:
        raise ValueError("No validation records found; accepted split names are val and validation.")
    return validation, split_counts


def metrics(validation: list[tuple[float, int]], threshold: float) -> dict[str, Any]:
    skipped = [(probability, target) for probability, target in validation if probability <= threshold]
    skipped_vulnerable = sum(target for _, target in skipped)
    total_vulnerable = sum(target for _, target in validation)
    return {
        "tau_skip": float(threshold),
        "validation_records": len(validation),
        "skipped_records": len(skipped),
        "routed_to_grace": len(validation) - len(skipped),
        "skip_rate": len(skipped) / len(validation),
        "skip_rate_ci95": wilson_interval(len(skipped), len(validation)),
        "skipped_safe": len(skipped) - skipped_vulnerable,
        "skipped_vulnerable": skipped_vulnerable,
        "validation_vulnerable_records": total_vulnerable,
        "vulnerable_skip_rate": skipped_vulnerable / total_vulnerable if total_vulnerable else 0.0,
        "vulnerable_skip_rate_ci95": wilson_interval(skipped_vulnerable, total_vulnerable),
        "expected_grace_calls_validation": len(validation) - len(skipped),
        "expected_llm_calls_validation_assuming_one_per_grace": len(validation) - len(skipped),
    }


def largest_safe_threshold(validation: list[tuple[float, int]], maximum_missed: int) -> dict[str, Any]:
    if maximum_missed < 0:
        raise ValueError("maximum_missed must be non-negative")
    candidates = sorted({0.0, *(probability for probability, _ in validation)})
    best = metrics(validation, 0.0)
    for candidate in candidates:
        result = metrics(validation, candidate)
        if result["skipped_vulnerable"] <= maximum_missed and result["skipped_records"] >= best["skipped_records"]:
            best = result
    return best


def threshold_for_minimum_skip(validation: list[tuple[float, int]], target_rate: float) -> dict[str, Any]:
    required = math.ceil(len(validation) * target_rate)
    candidates = sorted({0.0, *(probability for probability, _ in validation)})
    for candidate in candidates:
        result = metrics(validation, candidate)
        if result["skipped_records"] >= required:
            return result
    return metrics(validation, 1.0)


def build_policies(validation: list[tuple[float, int]]) -> dict[str, dict[str, Any]]:
    vulnerable_count = sum(target for _, target in validation)
    allowed_half_percent = math.floor(vulnerable_count * 0.005)
    return {
        "strict_zero_missed": {"selection_rule": "max skipped records subject to zero skipped vulnerable validation records", **largest_safe_threshold(validation, 0)},
        "at_most_1_missed": {"selection_rule": "max skipped records subject to at most one skipped vulnerable validation record", **largest_safe_threshold(validation, 1)},
        "at_most_0_5pct_vulnerable": {"selection_rule": f"max skipped records subject to <= {allowed_half_percent} skipped vulnerable validation records (0.5%)", **largest_safe_threshold(validation, allowed_half_percent)},
        "target_10pct_skip": {"selection_rule": "smallest threshold that skips at least 10% of validation records; descriptive, not safety constrained", **threshold_for_minimum_skip(validation, 0.10)},
        "target_25pct_skip": {"selection_rule": "smallest threshold that skips at least 25% of validation records; descriptive, not safety constrained", **threshold_for_minimum_skip(validation, 0.25)},
    }


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, policies: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "policy_id", "tau_skip", "skip_rate", "skip_rate_ci95_low", "skip_rate_ci95_high", "skipped_records",
        "routed_to_grace", "expected_grace_calls_validation", "expected_llm_calls_validation_assuming_one_per_grace",
        "skipped_safe", "skipped_vulnerable", "vulnerable_skip_rate", "vulnerable_skip_rate_ci95_low",
        "vulnerable_skip_rate_ci95_high", "selection_rule",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for policy_id in POLICY_ORDER:
            policy = policies[policy_id]
            writer.writerow({
                "policy_id": policy_id,
                "tau_skip": policy["tau_skip"], "skip_rate": policy["skip_rate"],
                "skip_rate_ci95_low": policy["skip_rate_ci95"]["low"], "skip_rate_ci95_high": policy["skip_rate_ci95"]["high"],
                "skipped_records": policy["skipped_records"], "routed_to_grace": policy["routed_to_grace"],
                "expected_grace_calls_validation": policy["expected_grace_calls_validation"],
                "expected_llm_calls_validation_assuming_one_per_grace": policy["expected_llm_calls_validation_assuming_one_per_grace"],
                "skipped_safe": policy["skipped_safe"], "skipped_vulnerable": policy["skipped_vulnerable"],
                "vulnerable_skip_rate": policy["vulnerable_skip_rate"],
                "vulnerable_skip_rate_ci95_low": policy["vulnerable_skip_rate_ci95"]["low"],
                "vulnerable_skip_rate_ci95_high": policy["vulnerable_skip_rate_ci95"]["high"],
                "selection_rule": policy["selection_rule"],
            })


def main() -> int:
    args = parse_args()
    prediction_path, output_dir = args.predictions.resolve(), args.output_dir.resolve()
    if not prediction_path.is_file():
        raise FileNotFoundError(prediction_path)
    if output_dir.exists() and any(output_dir.iterdir()):
        if not args.overwrite:
            raise FileExistsError(f"Output exists: {output_dir}; use --overwrite.")
        shutil.rmtree(output_dir)
    if args.freeze_policy:
        if args.freeze_policy.startswith("target_") and not args.allow_unsafe_cost_policy:
            raise ValueError("Refusing to freeze a target_* cost policy without --allow-unsafe-cost-policy.")
        if args.prefilter_bundle is None or args.training_config is None:
            raise ValueError("--prefilter-bundle and --training-config are required when freezing a policy.")
        for provenance_path in (args.prefilter_bundle, args.training_config):
            if not provenance_path.resolve().is_file():
                raise FileNotFoundError(f"Missing provenance artifact: {provenance_path}")
    validation, split_counts = load_validation(prediction_path)
    policies = build_policies(validation)
    source_hash = sha256(prediction_path)
    report = {
        "step": "step_05_threshold_policy",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_predictions_filename": prediction_path.name,
        "source_predictions_sha256": source_hash,
        "split_counts_seen": split_counts,
        "validation_only": True,
        "ignored_non_validation_splits": {name: count for name, count in split_counts.items() if name not in VALIDATION_SPLITS},
        "policies": policies,
    }
    write_json(output_dir / "reports" / "threshold_sweep.json", report)
    write_csv(output_dir / "reports" / "threshold_sweep.csv", policies)
    if args.freeze_policy:
        selected = policies[args.freeze_policy]
        policy = {
            "artifact_version": "prefilter_routing_policy_v1",
            "policy_id": args.freeze_policy,
            "tau_skip": selected["tau_skip"],
            "route_rule": "skip_as_non_vulnerable_when_p_vulnerable_lte_tau_skip; otherwise route_to_grace",
            "selected_on": "validation_only",
            "validation_evidence": selected,
            "source_predictions_sha256": source_hash,
            "prefilter_bundle_sha256": sha256(args.prefilter_bundle.resolve()),
            "training_config_sha256": sha256(args.training_config.resolve()),
            "unsafe_cost_policy_acknowledged": bool(args.allow_unsafe_cost_policy),
            "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        write_json(output_dir / "routing_policy.json", policy)
    print(json.dumps({"validation_records": len(validation), "policies": policies, "frozen_policy": args.freeze_policy}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
