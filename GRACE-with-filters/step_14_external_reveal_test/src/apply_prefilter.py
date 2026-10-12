"""Step 14.02: apply the frozen Step 04/05 pre-filter to external features."""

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
import scipy.sparse as sparse
import sklearn


EXPECTED_SKLEARN = "1.5.2"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-inputs", type=Path, required=True)
    parser.add_argument("--external-bge", type=Path, required=True)
    parser.add_argument("--external-simsbt", type=Path, required=True)
    parser.add_argument("--external-static", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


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


def main() -> int:
    options = parse_args()
    inputs = (options.external_inputs, options.external_bge, options.external_simsbt, options.external_static, options.bundle, options.policy)
    if any(not path.is_file() for path in inputs):
        raise FileNotFoundError("One or more pre-filter inputs are missing.")
    if sklearn.__version__ != EXPECTED_SKLEARN:
        raise RuntimeError(f"Prefilter bundle requires scikit-learn {EXPECTED_SKLEARN}; found {sklearn.__version__}.")
    output = options.output_dir.resolve()
    manifest_path = output / "step_14_02_prefilter_manifest.json"
    hashes = {path.name: sha256(path) for path in inputs}
    if output.exists():
        if not options.resume or not manifest_path.is_file():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("input_sha256") != hashes:
            raise ValueError("Resume refused: inputs changed.")
        print(json.dumps({"resumed": True, "output_dir": str(output), "rows": old["rows"]}, indent=2))
        return 0
    rows = read_jsonl(options.external_inputs)
    sim = {row["record_id"]: row["simsbt"] for row in read_jsonl(options.external_simsbt)}
    static = {row["record_id"]: row["static_features"] for row in read_jsonl(options.external_static)}
    vectors = np.load(options.external_bge, mmap_mode="r")
    if len(rows) != len(vectors) or any(row["record_id"] not in sim or row["record_id"] not in static for row in rows):
        raise ValueError("External feature artifacts do not cover every input row.")
    policy = json.loads(options.policy.read_text(encoding="utf-8"))
    if policy.get("artifact_version") != "prefilter_routing_policy_v1" or policy.get("selected_on") != "validation_only":
        raise ValueError("Expected a validation-frozen Step 05 routing policy.")
    tau = float(policy["tau_skip"])
    bundle = joblib.load(options.bundle)
    feature_objects = bundle.get("feature_objects", {})
    feature_order = bundle.get("feature_order", {})
    keys = list(feature_order.get("static_keys", []))
    if not keys or feature_order.get("bge_dimension") != vectors.shape[1]:
        raise ValueError("External feature schema does not match the prefilter bundle.")
    bge = feature_objects["bge_scaler"].transform(np.asarray(vectors, dtype=np.float32))
    lexical = np.asarray([[float(static[row["record_id"]][key]) for key in keys] for row in rows], dtype=np.float32)
    static_matrix = feature_objects["static_scaler"].transform(lexical)
    sim_matrix = feature_objects["simsbt_vectorizer"].transform([str(sim[row["record_id"]]) for row in rows])
    matrix = sparse.hstack((sparse.csr_matrix(bge), sparse.csr_matrix(static_matrix), sim_matrix), format="csr", dtype=np.float32)
    probability = bundle["probability_model"].predict_proba(matrix)[:, 1]
    result = [
        {"record_id": row["record_id"], "code_hash": row["code_hash"], "split": "external_test", "p_vulnerable": float(p), "route_to_grace": bool(p > tau), "prefilter_tau_skip": tau}
        for row, p in zip(rows, probability)
    ]
    output.mkdir(parents=True, exist_ok=False)
    atomic_jsonl(output / "step_14_02_prefilter_predictions.jsonl", result)
    manifest = {"artifact_version": "step_14_02_prefilter_inference_v1", "input_sha256": hashes, "rows": len(result), "tau_skip": tau, "routed_to_grace": sum(row["route_to_grace"] for row in result), "skipped_as_non_vulnerable": sum(not row["route_to_grace"] for row in result), "test_labels_used": False}
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
