"""Train a leakage-safe, calibrated pre-filter from Step 03 artifacts."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from scipy import sparse
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_fscore_support, roc_auc_score
from sklearn.preprocessing import StandardScaler


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    temporary.replace(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feature-index", type=Path, required=True)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-simsbt-features", type=int, default=20_000)
    parser.add_argument("--max-skipped-vulnerabilities", type=int, default=0)
    parser.add_argument("--random-state", type=int, default=42)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def ece(y_true: np.ndarray, probabilities: np.ndarray, bins: int = 15) -> float:
    boundaries = np.linspace(0.0, 1.0, bins + 1)
    result = 0.0
    for lower, upper in zip(boundaries[:-1], boundaries[1:]):
        mask = (probabilities >= lower) & ((probabilities < upper) if upper < 1 else (probabilities <= upper))
        if mask.any():
            result += float(mask.mean()) * abs(float(y_true[mask].mean()) - float(probabilities[mask].mean()))
    return result


def predictive_metrics(y_true: np.ndarray, probabilities: np.ndarray) -> dict[str, float]:
    labels = (probabilities >= 0.5).astype(np.int8)
    precision, recall, f1, _ = precision_recall_fscore_support(y_true, labels, average="binary", zero_division=0)
    return {
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "average_precision": float(average_precision_score(y_true, probabilities)),
        "brier": float(brier_score_loss(y_true, probabilities)),
        "ece_15": ece(y_true, probabilities),
        "precision_at_0_5": float(precision),
        "recall_at_0_5": float(recall),
        "f1_at_0_5": float(f1),
    }


def routing_metrics(y_true: np.ndarray, probabilities: np.ndarray, tau: float) -> dict[str, Any]:
    skipped = probabilities <= tau
    missed = int(y_true[skipped].sum())
    return {
        "tau_skip": float(tau), "records": int(len(y_true)), "skipped_records": int(skipped.sum()),
        "routed_to_grace": int((~skipped).sum()), "skip_rate": float(skipped.mean()),
        "skipped_vulnerable": missed, "skipped_safe": int(skipped.sum()) - missed,
        "vulnerable_skip_rate": float(missed / max(1, int(y_true.sum()))),
    }


def choose_tau(y_true: np.ndarray, probabilities: np.ndarray, maximum_missed: int) -> tuple[float, dict[str, Any]]:
    if maximum_missed < 0:
        raise ValueError("--max-skipped-vulnerabilities must be non-negative.")
    best_tau, best = 0.0, routing_metrics(y_true, probabilities, 0.0)
    for candidate in np.unique(np.concatenate((np.asarray([0.0]), probabilities))):
        metrics = routing_metrics(y_true, probabilities, float(candidate))
        if metrics["skipped_vulnerable"] <= maximum_missed and metrics["skipped_records"] >= best["skipped_records"]:
            best_tau, best = float(candidate), metrics
    return best_tau, best


def canonical_split(value: str) -> str:
    """Accept the manifest's explicit `validation` spelling and the short form."""
    aliases = {"train": "train", "val": "val", "validation": "val", "test": "test"}
    try:
        return aliases[value]
    except KeyError as error:
        raise ValueError(f"Unsupported split name {value!r}; expected train, val/validation, or test.") from error


def load_rows(index_path: Path, artifacts_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    index = {row["record_id"]: row for row in read_jsonl(index_path)}
    order = read_jsonl(artifacts_dir / "manifest_order.jsonl")
    sbt = {row["record_id"]: row for row in read_jsonl(artifacts_dir / "simsbt.jsonl")}
    if not order:
        raise ValueError("Empty Step 03 manifest order.")
    first_index = index.get(order[0]["record_id"])
    if first_index is None:
        raise ValueError("Feature index does not contain the first canonical record.")
    static_keys = sorted(first_index["static_features"])
    rows: list[dict[str, Any]] = []
    for position, order_row in enumerate(order):
        record_id = order_row["record_id"]
        index_row, sbt_row = index.get(record_id), sbt.get(record_id)
        if index_row is None or sbt_row is None:
            raise ValueError(f"Missing feature record: {record_id}")
        if index_row["code_hash"] != order_row["code_hash"] or sbt_row["code_hash"] != order_row["code_hash"]:
            raise ValueError(f"code_hash mismatch: {record_id}")
        if sorted(index_row["static_features"]) != static_keys:
            raise ValueError(f"Static schema mismatch: {record_id}")
        rows.append({
            "position": position, "record_id": record_id, "code_hash": order_row["code_hash"],
            "split": canonical_split(str(order_row["split"])), "target": int(order_row["target"]),
            "static": [float(index_row["static_features"][key]) for key in static_keys],
            "simsbt": str(sbt_row.get("simsbt", "")),
        })
    return rows, static_keys


def make_features(rows: list[dict[str, Any]], bge: np.ndarray, positions: dict[str, np.ndarray], max_simsbt_features: int) -> tuple[dict[str, sparse.csr_matrix], dict[str, Any]]:
    train = positions["train"]
    static = np.asarray([row["static"] for row in rows], dtype=np.float32)
    bge_scaler = StandardScaler().fit(np.asarray(bge[train], dtype=np.float32))
    static_scaler = StandardScaler().fit(static[train])
    sequences = [row["simsbt"] for row in rows]
    vectorizer = TfidfVectorizer(analyzer="word", tokenizer=str.split, preprocessor=None, token_pattern=None, ngram_range=(1, 2), min_df=2, max_features=max_simsbt_features, sublinear_tf=True, dtype=np.float32)
    vectorizer.fit([sequences[position] for position in train])
    matrices: dict[str, sparse.csr_matrix] = {}
    for split, split_positions in positions.items():
        bge_part = sparse.csr_matrix(bge_scaler.transform(np.asarray(bge[split_positions], dtype=np.float32)))
        static_part = sparse.csr_matrix(static_scaler.transform(static[split_positions]))
        sbt_part = vectorizer.transform([sequences[position] for position in split_positions])
        matrices[split] = sparse.hstack((bge_part, static_part, sbt_part), format="csr", dtype=np.float32)
    return matrices, {"bge_scaler": bge_scaler, "static_scaler": static_scaler, "simsbt_vectorizer": vectorizer}


def main() -> int:
    args = parse_args()
    artifacts_dir, index_path, output_dir = args.artifacts_dir.resolve(), args.feature_index.resolve(), args.output_dir.resolve()
    required = [index_path, artifacts_dir / "manifest_order.jsonl", artifacts_dir / "bge_vectors.npy", artifacts_dir / "simsbt.jsonl"]
    for path in required:
        if not path.is_file():
            raise FileNotFoundError(f"Missing required input: {path}")
    if output_dir.exists() and any(output_dir.iterdir()):
        if not args.overwrite:
            raise FileExistsError(f"Output exists: {output_dir}; use --overwrite.")
        shutil.rmtree(output_dir)
    rows, static_keys = load_rows(index_path, artifacts_dir)
    bge = np.load(artifacts_dir / "bge_vectors.npy", mmap_mode="r")
    if bge.ndim != 2 or bge.shape != (len(rows), 1536):
        raise ValueError(f"Expected BGE matrix ({len(rows)}, 1536); got {bge.shape}.")
    positions = {split: np.asarray([row["position"] for row in rows if row["split"] == split], dtype=np.int64) for split in ("train", "val", "test")}
    if any(len(value) == 0 for value in positions.values()):
        raise ValueError(f"Empty split: { {key: len(value) for key, value in positions.items()} }")
    targets = np.asarray([row["target"] for row in rows], dtype=np.int8)
    print(f"Loaded {len(rows)} records; splits={ {key: len(value) for key, value in positions.items()} }", flush=True)
    print("Fitting train-only scalers and SimSBT TF-IDF vocabulary...", flush=True)
    matrices, feature_objects = make_features(rows, bge, positions, args.max_simsbt_features)
    print(f"Fitting logistic prefilter on {len(positions['train'])} train records...", flush=True)
    base_model = LogisticRegression(solver="saga", penalty="l2", class_weight="balanced", max_iter=1000, random_state=args.random_state, n_jobs=-1).fit(matrices["train"], targets[positions["train"]])
    val_y = targets[positions["val"]]
    candidates: dict[str, Any] = {"none": base_model}
    for method in ("sigmoid", "isotonic"):
        print(f"Calibrating validation probabilities with {method}...", flush=True)
        calibrator = CalibratedClassifierCV(estimator=base_model, method=method, cv="prefit")
        calibrator.fit(matrices["val"], val_y)
        candidates[method] = calibrator
    comparison = {name: predictive_metrics(val_y, model.predict_proba(matrices["val"])[:, 1]) for name, model in candidates.items()}
    calibration = min(comparison, key=lambda name: (comparison[name]["brier"], comparison[name]["ece_15"]))
    probability_model = candidates[calibration]
    val_probabilities = probability_model.predict_proba(matrices["val"])[:, 1]
    tau_skip, val_routing = choose_tau(val_y, val_probabilities, args.max_skipped_vulnerabilities)
    print(f"Selected calibration={calibration}; tau_skip={tau_skip:.8f}", flush=True)
    test_y = targets[positions["test"]]
    test_probabilities = probability_model.predict_proba(matrices["test"])[:, 1]
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "models").mkdir(parents=True, exist_ok=True)
    joblib.dump({
        "artifact_version": "prefilter_v1", "feature_order": {"bge_dimension": 1536, "static_keys": static_keys, "simsbt": "word_tfidf_1_2gram"},
        "feature_objects": feature_objects, "base_model": base_model, "probability_model": probability_model,
        "calibration": calibration, "tau_skip": tau_skip,
        "routing_rule": "skip_as_non_vulnerable_when_p_vulnerable_lte_tau_skip",
    }, output_dir / "models" / "prefilter_bundle.joblib")
    config = {"records": len(rows), "split_sizes": {key: int(len(value)) for key, value in positions.items()}, "bge_dimension": 1536, "static_feature_keys": static_keys, "simsbt_features_learned": int(len(feature_objects["simsbt_vectorizer"].vocabulary_)), "max_simsbt_features": args.max_simsbt_features, "random_state": args.random_state, "max_skipped_vulnerabilities_on_validation": args.max_skipped_vulnerabilities}
    write_json(output_dir / "reports" / "training_config.json", config)
    write_json(output_dir / "reports" / "validation_selection.json", {"calibration_comparison": comparison, "selected_calibration": calibration, "routing": val_routing})
    write_json(output_dir / "reports" / "test_metrics.json", {"predictive": predictive_metrics(test_y, test_probabilities), "routing": routing_metrics(test_y, test_probabilities, tau_skip)})
    all_probabilities = np.empty(len(rows), dtype=np.float64)
    for split, split_positions in positions.items():
        all_probabilities[split_positions] = probability_model.predict_proba(matrices[split])[:, 1]
    write_jsonl(output_dir / "predictions" / "prefilter_predictions.jsonl", [{"record_id": row["record_id"], "code_hash": row["code_hash"], "split": row["split"], "target": row["target"], "p_vulnerable": float(all_probabilities[row["position"]]), "route_to_grace": bool(all_probabilities[row["position"]] > tau_skip)} for row in rows])
    print(json.dumps({"selected_calibration": calibration, "tau_skip": tau_skip, "validation_routing": val_routing, "test_routing": routing_metrics(test_y, test_probabilities, tau_skip)}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
