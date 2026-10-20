"""Read saved artifacts for the 36 runs in ket-qua-so-sanh.md; no LLM calls."""
from pathlib import Path
from collections import Counter
import hashlib
import json

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def main():
    runs = []
    baseline_ids = {}
    for dataset in ("devign", "reveal"):
        p = ROOT / "Reproduced-Code-Based" / dataset / "test/evaluation/predictions.jsonl"
        baseline_ids[dataset] = {r["record_id"] for r in rows(p)}
    directories = [ROOT / profile / ds / "test"
                   for profile in ("Reproduced-Code-Based", "Reproduced-Paper-Based")
                   for ds in ("devign", "reveal")]
    directories += sorted(ROOT.glob("*/Ablations/*/test_v2"))
    for directory in directories:
        prediction_path = directory / "evaluation/predictions.jsonl"
        if not prediction_path.exists():
            continue
        manifest = read(directory / "run_manifest.json")
        metrics = read(directory / "evaluation/evaluation.json")
        predictions = list(rows(prediction_path))
        dataset = manifest.get("dataset", manifest.get("config", {}).get("dataset"))
        methods, labels, changed_by_label = Counter(), Counter(), Counter()
        ids = [r["record_id"] for r in predictions]
        changes = 0
        for row in predictions:
            raw = row.get("raw_response")
            lines = [line.strip() for line in raw.splitlines() if line.strip()] if isinstance(raw, str) else []
            pred = int(lines[-1]) if lines and lines[-1] in ("0", "1") else None
            method = "exact_last_line_binary" if pred is not None else ("empty_response" if not lines else "last_line_not_exact_binary")
            methods[method] += 1
            labels[str(row["sealed_label"])] += 1
            if pred != row.get("prediction"):
                changes += 1
                changed_by_label[str(row["sealed_label"])] += 1
        raw_path = directory / "inference/raw_responses.jsonl"
        raw_ids, models, budgets = set(), Counter(), Counter()
        raw_mismatches = 0
        by_id = {r["record_id"]: r for r in predictions}
        for row in rows(raw_path):
            rid = row["record_id"]
            raw_ids.add(rid)
            models[str(row.get("model", "missing"))] += 1
            budgets[str(row.get("prompt_truncation", {}).get("context_limit", "missing"))] += 1
            if rid not in by_id or row.get("raw_response") != by_id[rid].get("raw_response"):
                raw_mismatches += 1
        freeze = read(directory / "freeze.json")
        train_files = {k: v for k, v in freeze.get("files", {}).items() if "train" in k.lower() and "canonical" in k.lower()}
        runs.append({
            "run_id": directory.relative_to(ROOT).as_posix(), "dataset": dataset,
            "n": len(predictions), "class_counts": dict(labels),
            "duplicate_prediction_ids": len(ids) - len(set(ids)),
            "same_target_ids_as_code_baseline": set(ids) == baseline_ids[dataset],
            "parse_method_counts_recomputed": dict(methods),
            "stored_prediction_changes_under_current_strict_rule": changes,
            "changes_by_true_label": dict(changed_by_label),
            "raw_prediction_text_mismatches": raw_mismatches,
            "same_raw_and_prediction_id_sets": raw_ids == set(ids),
            "models_in_raw": dict(models), "context_limits_in_raw": dict(budgets),
            "commit": manifest.get("commit", "missing_in_run_manifest"),
            "contract_sha256": manifest.get("contract_sha256"),
            "contract_revision": manifest.get("contract_revision", "missing_in_run_manifest"),
            "target_identity": manifest.get("target_identity"), "train_identity": manifest.get("train_identity"),
            "candidate_identity": manifest.get("candidate_identity"), "frozen_train_files": train_files,
            "prediction_path": str(prediction_path), "raw_response_path": str(raw_path),
            "saved_metric_keys": sorted(metrics),
            "saved_two_trivial_baselines": "always_vulnerable" in metrics and "always_non_vulnerable" in metrics,
            "saved_prediction_parse_method": all("parse_method" in r for r in predictions),
            "note": "Reparse consistency check, not a reconstruction of the historical buggy parser; provider must be traced to frozen configuration."
        })
    contract = ROOT.parent / "STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml"
    payload = {"audit_date": "2026-10-20", "scope": "36 reported runs (reproduce test and ablation test_v2); excludes older test ablations and newer test_v3",
               "current_contract_sha256": hashlib.sha256(contract.read_bytes()).hexdigest(), "runs": runs}
    out = ROOT / "round1_status_audit_2026-10-20"
    out.mkdir(exist_ok=True)
    (out / "artifact_checks.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"runs": len(runs), "responses": sum(r["n"] for r in runs),
        "reparse_changes": sum(r["stored_prediction_changes_under_current_strict_rule"] for r in runs),
        "raw_text_mismatches": sum(r["raw_prediction_text_mismatches"] for r in runs),
        "same_target_ids": sum(r["same_target_ids_as_code_baseline"] for r in runs),
        "saved_baselines": sum(r["saved_two_trivial_baselines"] for r in runs),
        "parse_methods": dict(sum((Counter(r["parse_method_counts_recomputed"]) for r in runs), Counter())),
        "train_identities": {ds: sorted({str(r["train_identity"]) for r in runs if r["dataset"] == ds}) for ds in baseline_ids},
        "class_counts": {ds: [r["class_counts"] for r in runs if r["dataset"] == ds][:1] for ds in baseline_ids},
        "output": str(out)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
