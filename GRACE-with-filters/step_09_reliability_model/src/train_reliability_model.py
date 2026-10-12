"""Fit and calibrate a split-safe GRACE reliability model.

The input train table must contain OOF GRACE predictions.  The outer
validation table is used only for model comparison and routing-policy
selection; it is never used to fit the estimator or its calibrator.

This command is CPU-only and does not call Vertex/LLM.  It writes a new
versioned output directory atomically and refuses to overwrite an existing
run unless ``--resume`` is given with the same input manifest and options.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


FEATURES = (
    "grace_prediction",
    "retrieval_demo_count",
    "retrieval_top1_score",
    "retrieval_top2_score",
    "retrieval_top1_top2_margin",
    "retrieval_score_mean",
    "retrieval_vulnerable_score_sum",
    "retrieval_nonvulnerable_score_sum",
    "retrieval_label_score_margin",
    "llm_latency_ms",
)


def args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--table-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--model", choices=("logistic", "histgb", "both"), default="both")
    p.add_argument("--calibration", choices=("sigmoid", "isotonic"), default="sigmoid")
    p.add_argument("--cv", type=int, default=5, help="Internal calibration folds on OOF train.")
    p.add_argument("--keep-precision-target", type=float, default=0.90)
    p.add_argument("--tau-review", type=float, default=0.50)
    p.add_argument("--allow-posthoc", action="store_true", help="Explicitly allow a post-hoc attested table; output remains exploratory.")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--random-state", type=int, default=20261001)
    return p.parse_args()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(value, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
        tmp = Path(f.name)
    os.replace(tmp, path)


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        tmp = Path(f.name)
    os.replace(tmp, path)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{number}") from exc
    return rows


def matrix(rows: list[dict[str, Any]]) -> np.ndarray:
    return np.asarray([[float(row.get(name)) if row.get(name) is not None else np.nan for name in FEATURES] for row in rows], dtype=float)


def estimator(name: str, random_state: int, calibration: str, cv: int) -> Any:
    if name == "logistic":
        base = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("classifier", LogisticRegression(max_iter=2000, class_weight="balanced", random_state=random_state)),
        ])
    else:
        base = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("classifier", HistGradientBoostingClassifier(max_iter=250, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=random_state)),
        ])
    return CalibratedClassifierCV(estimator=base, method=calibration, cv=cv)


def metrics(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    result = {"brier": float(brier_score_loss(y, p)), "log_loss": float(log_loss(y, np.clip(p, 1e-7, 1 - 1e-7))), "mean_probability": float(np.mean(p))}
    if len(np.unique(y)) == 2:
        result["roc_auc"] = float(roc_auc_score(y, p))
        result["average_precision"] = float(average_precision_score(y, p))
    return result


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & ((p <= hi) if hi == 1 else (p < hi))
        if np.any(mask):
            total += float(np.sum(mask)) / len(y) * abs(float(np.mean(p[mask])) - float(np.mean(y[mask])))
    return total


def choose_tau(p: np.ndarray, y: np.ndarray, target: float) -> tuple[float, dict[str, Any]]:
    candidates = sorted(set([0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95] + [round(float(x), 3) for x in np.quantile(p, np.linspace(0.5, 0.99, 50))]))
    eligible = []
    for tau in candidates:
        mask = p >= tau
        if not np.any(mask):
            continue
        precision = float(np.mean(y[mask]))
        eligible.append((precision >= target, -float(np.mean(mask)), tau, precision, int(np.sum(mask))))
    valid = [item for item in eligible if item[0]]
    if valid:
        _, _, tau, precision, count = sorted(valid, key=lambda x: (x[1], x[2]))[0]
        return float(tau), {"precision": precision, "coverage": count / len(y), "count": count, "target": target, "target_met": True}
    # No validation threshold met the safety target.  Do not silently relax
    # it: tau=1.0 means no sample is auto-kept and all cases need review.
    return 1.0, {"precision": None, "coverage": 0.0, "count": 0, "target": target, "target_met": False}


def main() -> int:
    cfg = args()
    table = cfg.table_dir.resolve()
    manifest_path = table / "artifact_manifest.json"
    train_path, val_path = table / "oof_train.jsonl", table / "outer_validation.jsonl"
    if not manifest_path.is_file() or not train_path.is_file() or not val_path.is_file():
        raise FileNotFoundError("table-dir must contain artifact_manifest.json, oof_train.jsonl and outer_validation.jsonl")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("test_labels_written"):
        raise ValueError("Refusing a table that writes test labels.")
    posthoc = bool(manifest.get("posthoc_attested")) and not bool(manifest.get("provenance_verified"))
    if posthoc and not cfg.allow_posthoc:
        raise ValueError("This table is post-hoc attested; pass --allow-posthoc explicitly. The result remains exploratory.")
    if not 0 < cfg.keep_precision_target <= 1 or not 0 <= cfg.tau_review < 1:
        raise ValueError("Invalid threshold arguments.")
    input_hashes = {"manifest": sha256(manifest_path), "train": sha256(train_path), "validation": sha256(val_path)}
    options = {"model": cfg.model, "calibration": cfg.calibration, "cv": cfg.cv, "keep_precision_target": cfg.keep_precision_target, "tau_review": cfg.tau_review, "random_state": cfg.random_state}
    out = cfg.output_dir.resolve()
    run_manifest = out / "run_manifest.json"
    if out.exists():
        if not cfg.resume or not run_manifest.is_file():
            raise FileExistsError(f"Output exists: {out}; choose another directory or use --resume.")
        old = json.loads(run_manifest.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes or old.get("options") != options:
            raise ValueError("Resume refused: input hashes or options changed.")
        print(json.dumps({"resumed": True, "output_dir": str(out), "selected_model": old.get("selected_model")}, indent=2))
        return 0
    train, validation = load_jsonl(train_path), load_jsonl(val_path)
    if not train or not validation:
        raise ValueError("Train/validation table is empty.")
    y_train, y_val = np.asarray([int(r["grace_correct"]) for r in train]), np.asarray([int(r["grace_correct"]) for r in validation])
    if len(np.unique(y_train)) < 2 or len(np.unique(y_val)) < 2:
        raise ValueError("Both splits need both reliability classes.")
    X_train, X_val = matrix(train), matrix(validation)
    names = ("logistic", "histgb") if cfg.model == "both" else (cfg.model,)
    fitted, comparison = {}, {}
    for name in names:
        model = estimator(name, cfg.random_state, cfg.calibration, cfg.cv)
        model.fit(X_train, y_train)
        p = model.predict_proba(X_val)[:, 1]
        item = metrics(y_val, p)
        item["ece"] = ece(y_val, p)
        comparison[name] = item
        fitted[name] = (model, p)
    selected = min(names, key=lambda name: (comparison[name]["brier"], comparison[name]["ece"], -comparison[name].get("average_precision", 0.0)))
    model, probabilities = fitted[selected]
    tau_keep, keep_stats = choose_tau(probabilities, y_val, cfg.keep_precision_target)
    routes = []
    for row, probability in zip(validation, probabilities):
        if keep_stats["target_met"] and probability >= tau_keep:
            route = "keep_grace"
        elif probability <= cfg.tau_review:
            route = "low_confidence_review"
        else:
            route = "uncertain_review"
        routes.append({"record_id": row["record_id"], "code_hash": row["code_hash"], "grace_prediction": row["grace_prediction"], "target": row["target"], "grace_correct": row["grace_correct"], "reliability_probability": float(probability), "route": route})
    out.mkdir(parents=True, exist_ok=False)
    bundle = {"artifact_version": "reliability_model_v1", "features": list(FEATURES), "selected_model": selected, "estimator": model, "tau_keep": tau_keep, "tau_review": cfg.tau_review, "direct_flip": False, "provenance_status": "posthoc_attested" if posthoc else "verified"}
    joblib.dump(bundle, out / "reliability_bundle.joblib", compress=3)
    atomic_json(out / "model_comparison.json", comparison)
    atomic_jsonl(out / "validation_predictions.jsonl", routes)
    policy = {"policy_version": "reliability_policy_v1", "selected_model": selected, "tau_keep": tau_keep, "tau_review": cfg.tau_review, "direct_flip": False, "keep_stats": keep_stats, "validation_metrics": comparison[selected], "note": "Low/uncertain confidence routes to verifier or review; direct flip is disabled."}
    atomic_json(out / "routing_policy.json", policy)
    report = {"artifact_version": "reliability_run_v1", "input_sha256": input_hashes, "options": options, "rows": {"train": len(train), "validation": len(validation)}, "selected_model": selected, "provenance_status": "posthoc_attested" if posthoc else "verified", "exploratory_only": posthoc, "test_used": False}
    atomic_json(run_manifest, report)
    print(json.dumps({"resumed": False, "output_dir": str(out), **report, "validation_metrics": comparison[selected], "tau_keep": tau_keep, "tau_review": cfg.tau_review}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
