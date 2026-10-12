#!/usr/bin/env python3
"""Offline, record-ID-paired comparison of GRACE prediction JSONL artifacts."""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Any


METRICS = ("f1", "mcc", "balanced_accuracy")


def load_run(spec: str) -> tuple[str, dict[str, dict[str, Any]]]:
    if "=" not in spec:
        raise ValueError(f"Expected NAME=PATH, got: {spec}")
    name, raw_path = spec.split("=", 1)
    path = Path(raw_path)
    rows: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON at {path}:{line_number}: {exc}") from exc
            record_id = row.get("record_id")
            if not record_id:
                raise ValueError(f"Missing record_id at {path}:{line_number}")
            if record_id in rows:
                raise ValueError(f"Duplicate record_id {record_id!r} in {path}")
            label = row.get("sealed_label", row.get("groundtruth"))
            if label not in (0, 1):
                raise ValueError(f"Missing binary sealed_label at {path}:{line_number}")
            prediction = row.get("prediction")
            if prediction not in (0, 1):
                prediction = None
            rows[str(record_id)] = {"y": int(label), "p": prediction}
    if not rows:
        raise ValueError(f"No prediction rows in {path}")
    return name, rows


def metrics(pairs: list[tuple[int, int]]) -> dict[str, Any]:
    tp = sum(y == 1 and p == 1 for y, p in pairs)
    tn = sum(y == 0 and p == 0 for y, p in pairs)
    fp = sum(y == 0 and p == 1 for y, p in pairs)
    fn = sum(y == 1 and p == 0 for y, p in pairs)
    n = len(pairs)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    specificity = tn / (tn + fp) if tn + fp else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    denom = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = ((tp * tn - fp * fn) / denom) if denom else 0.0
    return {
        "n": n,
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "mcc": mcc,
        "balanced_accuracy": (recall + specificity) / 2,
        "predicted_positive_rate": (tp + fp) / n if n else 0.0,
    }


def bootstrap_delta(
    labels: list[int], left: list[int], right: list[int], repeats: int, seed: int
) -> dict[str, Any]:
    rng = random.Random(seed)
    n = len(labels)
    observed: dict[str, float] = {}
    distributions = {metric: [] for metric in METRICS}
    for metric in METRICS:
        observed[metric] = metrics(list(zip(labels, left)))[metric] - metrics(
            list(zip(labels, right))
        )[metric]
    for _ in range(repeats):
        indices = [rng.randrange(n) for _ in range(n)]
        sample_labels = [labels[i] for i in indices]
        sample_left = [left[i] for i in indices]
        sample_right = [right[i] for i in indices]
        ml = metrics(list(zip(sample_labels, sample_left)))
        mr = metrics(list(zip(sample_labels, sample_right)))
        for metric in METRICS:
            distributions[metric].append(ml[metric] - mr[metric])
    intervals = {}
    for metric, values in distributions.items():
        values.sort()
        intervals[metric] = {
            "delta": observed[metric],
            "ci_95": [values[int(0.025 * repeats)], values[min(repeats - 1, int(0.975 * repeats))]],
        }
    return intervals


def mcnemar_exact(labels: list[int], left: list[int], right: list[int]) -> dict[str, Any]:
    left_correct = [a == y for y, a in zip(labels, left)]
    right_correct = [b == y for y, b in zip(labels, right)]
    left_only = sum(a and not b for a, b in zip(left_correct, right_correct))
    right_only = sum(b and not a for a, b in zip(left_correct, right_correct))
    discordant = left_only + right_only
    if discordant == 0:
        p_value = 1.0
    else:
        tail = sum(math.comb(discordant, k) for k in range(min(left_only, right_only) + 1)) / (2**discordant)
        p_value = min(1.0, 2 * tail)
    return {"left_only_correct": left_only, "right_only_correct": right_only, "discordant": discordant, "p_value_two_sided": p_value}


def compare_pair(
    left_name: str,
    left_rows: dict[str, dict[str, Any]],
    right_name: str,
    right_rows: dict[str, dict[str, Any]],
    repeats: int,
    seed: int,
) -> dict[str, Any]:
    common = sorted(set(left_rows) & set(right_rows))
    if not common:
        raise ValueError(f"No shared record IDs between {left_name} and {right_name}")
    for rid in common:
        if left_rows[rid]["y"] != right_rows[rid]["y"]:
            raise ValueError(f"Sealed-label mismatch for {rid} in paired runs")
    valid = [rid for rid in common if left_rows[rid]["p"] in (0, 1) and right_rows[rid]["p"] in (0, 1)]
    if not valid:
        raise ValueError(f"No common valid predictions between {left_name} and {right_name}")
    labels = [left_rows[rid]["y"] for rid in valid]
    left = [int(left_rows[rid]["p"]) for rid in valid]
    right = [int(right_rows[rid]["p"]) for rid in valid]
    return {
        "left": left_name,
        "right": right_name,
        "target_id_overlap": len(common),
        "common_valid_n": len(valid),
        "left_valid_n_on_overlap": sum(left_rows[rid]["p"] in (0, 1) for rid in common),
        "right_valid_n_on_overlap": sum(right_rows[rid]["p"] in (0, 1) for rid in common),
        "left_metrics_on_common_valid": metrics(list(zip(labels, left))),
        "right_metrics_on_common_valid": metrics(list(zip(labels, right))),
        "paired_bootstrap_delta_left_minus_right": bootstrap_delta(labels, left, right, repeats, seed),
        "mcnemar_exact": mcnemar_exact(labels, left, right),
        "common_valid_record_ids": valid,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", required=True, metavar="NAME=PATH")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap-repeats", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=20261007)
    args = parser.parse_args()
    if args.bootstrap_repeats < 100:
        parser.error("--bootstrap-repeats must be at least 100")
    runs = dict(load_run(spec) for spec in args.run)
    if len(runs) < 1:
        parser.error("At least one run is required")
    all_ids = set.intersection(*(set(rows) for rows in runs.values()))
    if not all_ids:
        raise ValueError("Runs have no common target IDs")
    labels_by_id: dict[str, int] = {}
    for name, rows in runs.items():
        for rid in all_ids:
            label = rows[rid]["y"]
            if rid in labels_by_id and labels_by_id[rid] != label:
                raise ValueError(f"Sealed-label mismatch for {rid} in run {name}")
            labels_by_id[rid] = label

    run_summary: dict[str, Any] = {}
    for name, rows in runs.items():
        ids = sorted(set(rows) & all_ids)
        valid_ids = [rid for rid in ids if rows[rid]["p"] in (0, 1)]
        valid_labels = [rows[rid]["y"] for rid in valid_ids]
        baseline0 = [0] * len(valid_ids)
        baseline1 = [1] * len(valid_ids)
        predictions = [int(rows[rid]["p"]) for rid in valid_ids]
        run_summary[name] = {
            "input_records": len(rows),
            "common_target_records": len(ids),
            "valid_records": len(valid_ids),
            "coverage": len(valid_ids) / len(ids) if ids else 0.0,
            "invalid_rate": 1 - (len(valid_ids) / len(ids)) if ids else 0.0,
            "metrics_on_valid_predictions": metrics(list(zip(valid_labels, predictions))) if valid_ids else None,
            "always_0_on_same_valid_ids": metrics(list(zip(valid_labels, baseline0))) if valid_ids else None,
            "always_1_on_same_valid_ids": metrics(list(zip(valid_labels, baseline1))) if valid_ids else None,
            "paired_vs_always_0": {
                "bootstrap_delta_model_minus_baseline": bootstrap_delta(valid_labels, predictions, baseline0, args.bootstrap_repeats, args.seed),
                "mcnemar_exact": mcnemar_exact(valid_labels, predictions, baseline0),
            } if valid_ids else None,
            "paired_vs_always_1": {
                "bootstrap_delta_model_minus_baseline": bootstrap_delta(valid_labels, predictions, baseline1, args.bootstrap_repeats, args.seed),
                "mcnemar_exact": mcnemar_exact(valid_labels, predictions, baseline1),
            } if valid_ids else None,
        }
    pairwise = []
    names = list(runs)
    for i, left_name in enumerate(names):
        for right_name in names[i + 1 :]:
            pairwise.append(compare_pair(left_name, runs[left_name], right_name, runs[right_name], args.bootstrap_repeats, args.seed))
    report = {
        "protocol": "grace_ablation_benchmark_v1",
        "warning": "This offline report does not establish causal attribution unless the pair differs in exactly one preregistered factor. Previously inspected test results are exploratory, not a fresh confirmatory evaluation.",
        "common_target_id_count_all_runs": len(all_ids),
        "run_metrics": run_summary,
        "pairwise_comparisons": pairwise,
        "bootstrap_repeats": args.bootstrap_repeats,
        "seed": args.seed,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "benchmark.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# GRACE ablation benchmark", "", report["warning"], "", f"Common target IDs across all supplied runs: **{len(all_ids)}**", "", "## Per-run results", "", "| Run | n IDs | Valid | Coverage | F1 | MCC | Balanced accuracy | Always-0 F1 | Always-1 F1 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, result in run_summary.items():
        m = result["metrics_on_valid_predictions"] or {}
        b0 = result["always_0_on_same_valid_ids"] or {}
        b1 = result["always_1_on_same_valid_ids"] or {}
        lines.append(f"| {name} | {result['common_target_records']} | {result['valid_records']} | {result['coverage']:.3f} | {m.get('f1', float('nan')):.4f} | {m.get('mcc', float('nan')):.4f} | {m.get('balanced_accuracy', float('nan')):.4f} | {b0.get('f1', float('nan')):.4f} | {b1.get('f1', float('nan')):.4f} |")
        for baseline_key, label in (("paired_vs_always_0", "always-0"), ("paired_vs_always_1", "always-1")):
            comparison = result[baseline_key]
            if comparison:
                f1_delta = comparison["bootstrap_delta_model_minus_baseline"]["f1"]
                lo, hi = f1_delta["ci_95"]
                p_value = comparison["mcnemar_exact"]["p_value_two_sided"]
                lines.append(f"  - vs {label}: paired ΔF1={f1_delta['delta']:.4f}, 95% CI [{lo:.4f}, {hi:.4f}], McNemar p={p_value:.6g}.")
    lines.extend(["", "## Paired comparisons", "", "Bootstrap intervals are percentile 95% intervals for metric deltas on the same record IDs. Model-vs-model comparisons use the intersection of valid predictions; trivial-baseline comparisons use each run's valid IDs. McNemar tests compare paired correctness disagreements.", ""])
    for result in pairwise:
        lines.append(f"### {result['left']} − {result['right']}")
        lines.append("")
        lines.append(f"Common valid n={result['common_valid_n']}; exact McNemar p={result['mcnemar_exact']['p_value_two_sided']:.6g}.")
        for metric, values in result["paired_bootstrap_delta_left_minus_right"].items():
            lo, hi = values["ci_95"]
            lines.append(f"- {metric}: Δ={values['delta']:.4f}, 95% bootstrap CI [{lo:.4f}, {hi:.4f}]")
        lines.append("")
    (args.output / "benchmark.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.output / 'benchmark.json'} and benchmark.md")


if __name__ == "__main__":
    main()
