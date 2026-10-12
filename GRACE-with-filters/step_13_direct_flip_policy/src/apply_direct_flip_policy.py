"""Apply a frozen direct-flip policy to sealed test features.

This command does not select or re-tune a threshold.  It loads the reliability
model fitted in Step 09 and the policy frozen on validation in Step 13, then
produces test predictions.  It is CPU-only and makes no LLM/API calls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="Step 09 reliability_bundle.joblib")
    parser.add_argument("--test-features", type=Path, required=True, help="Sealed test feature JSONL")
    parser.add_argument("--policy", type=Path, required=True, help="Frozen Step 13 direct_flip_policy.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--predictions-filename", default="test_final_predictions.jsonl", help="Output JSONL filename; defaults to the original Step 13 name.")
    parser.add_argument("--manifest-filename", default="run_manifest.json", help="Output manifest filename; defaults to the original Step 13 name.")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{number}") from exc
    return rows


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def atomic_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def matrix(rows: list[dict[str, Any]], features: list[str]) -> np.ndarray:
    return np.asarray(
        [[float(row[name]) if row.get(name) is not None else np.nan for name in features] for row in rows],
        dtype=float,
    )


def main() -> int:
    options = parse_args()
    for path in (options.bundle, options.test_features, options.policy):
        if not path.is_file():
            raise FileNotFoundError(path)

    # reliability_run_v3 was serialized with sklearn 1.5.2.  Loading a
    # HistGradientBoosting pickle under 1.6.x can fail (or, worse, change
    # behavior), so stop before unpickling rather than silently evaluating a
    # different model artifact.
    expected_sklearn = "1.5.2"
    if sklearn.__version__ != expected_sklearn:
        raise RuntimeError(
            f"This bundle was serialized with scikit-learn {expected_sklearn}, "
            f"but the current environment has {sklearn.__version__}. "
            f"Install scikit-learn=={expected_sklearn} in the active venv "
            "or rebuild the model and reselect the validation threshold."
        )

    bundle = joblib.load(options.bundle)
    features = list(bundle.get("features", []))
    estimator = bundle.get("estimator")
    if not features or estimator is None:
        raise ValueError("Bundle is missing features or estimator.")
    policy = json.loads(options.policy.read_text(encoding="utf-8"))
    if policy.get("policy_version") != "direct_flip_policy_v1":
        raise ValueError("Unsupported direct-flip policy version.")
    tau = float(policy.get("tau_flip", 0.0))
    direct_flip = bool(policy.get("direct_flip", False))
    if not 0.0 <= tau <= 1.0:
        raise ValueError("Policy tau_flip must be in [0, 1].")

    rows = read_jsonl(options.test_features)
    if not rows:
        raise ValueError("Test feature file is empty.")
    required = {"record_id", "grace_prediction", *features}
    missing = required - set(rows[0])
    if missing:
        raise ValueError(f"Test features are missing fields: {sorted(missing)}")
    if any("target" in row or "grace_correct" in row for row in rows):
        raise ValueError("Test feature input must not contain target or grace_correct.")
    # External Step 14 inference intentionally uses ``external_test`` to
    # distinguish Reveal from Devign's ordinary ``test`` split.  It is still
    # label-free test-time input and must use the same frozen policy.
    if any(row.get("split") not in (None, "test", "external_test") for row in rows):
        raise ValueError("Test feature input contains a non-test split.")

    input_hashes = {
        "bundle": sha256(options.bundle),
        "test_features": sha256(options.test_features),
        "policy": sha256(options.policy),
    }
    output = options.output_dir.resolve()
    if Path(options.predictions_filename).name != options.predictions_filename or Path(options.manifest_filename).name != options.manifest_filename:
        raise ValueError("Output filenames must be simple filenames, not paths.")
    manifest_path = output / options.manifest_filename
    output_path = output / options.predictions_filename
    config = {"tau_flip": tau, "direct_flip": direct_flip, "features": features}
    if output.exists():
        if not options.resume or not manifest_path.is_file() or not output_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != input_hashes or old.get("config") != config:
            raise ValueError("Resume refused: input hashes or policy configuration changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0

    probabilities = estimator.predict_proba(matrix(rows, features))[:, 1]
    grace = np.asarray([int(row["grace_prediction"]) for row in rows], dtype=int)
    flipped = (probabilities < tau) & direct_flip
    final = np.where(flipped, 1 - grace, grace)
    output_rows = []
    for row, probability, prediction, was_flipped in zip(rows, probabilities, final, flipped):
        output_rows.append(
            {
                **row,
                "reliability_probability": float(probability),
                "final_prediction": int(prediction),
                "direct_flip_applied": bool(was_flipped),
                "frozen_tau_flip": tau,
            }
        )

    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output_path, output_rows)
    manifest = {
        "artifact_version": "direct_flip_test_predictions_v1",
        "input_sha256": input_hashes,
        "config": config,
        "rows": len(output_rows),
        "flipped_count": int(np.sum(flipped)),
        "flip_rate": float(np.mean(flipped)),
        "test_used": True,
        "threshold_selected_on": "outer_validation",
        "metrics_computed": False,
    }
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
