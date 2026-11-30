"""Verify LAVE's rebuilt features using only local inputs and GRACE benchmark output."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from step3_aggregate_llm_scores import BENCHMARK_SOURCE_LABEL, FAMILY_NAMES, extract_benchmark_family

DATASETS = ("devign", "reveal")
SPLITS = ("validation", "test")
SIGNAL_NAMES = ("B2_logodds", "B2_minus_flip_logodds", "B2_minus_nolabel_logodds")
SUP_NAMES = ["logit_semantic_lr", "logit_semantic_lr_balanced", "logit_semantic_mlp",
             "logit_lexical", "logit_numeric", "p_gate", "abs_p_gate_minus_half",
             "abs_semantic_mlp_minus_lexical"]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def logit(p):
    p = np.clip(np.asarray(p, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    return np.log(p) - np.log1p(-p)


def verify_split(ds: str, split: str, sup_root: Path, metrics_root: Path,
                 llm_root: Path, matrix_root: Path, benchmark: dict):
    sup_path = sup_root / ds / f"sup_{split}.npz"
    with np.load(sup_path, allow_pickle=False) as z:
        ids = z["ids"].astype(str)
        sup_x = np.asarray(z["X"], dtype=np.float32)
        sup_names = z["feature_names"].astype(str).tolist()
        if set(z.files) != {"ids", "X", "feature_names"}:
            raise ValueError(f"Unexpected SUP fields in {sup_path}")
    if sup_x.shape != (len(ids), 8) or sup_names != SUP_NAMES or len(set(ids)) != len(ids):
        raise ValueError(f"SUP schema/ID error in {sup_path}")
    if not np.isfinite(sup_x).all():
        raise ValueError(f"Nonfinite SUP values in {sup_path}")

    metrics_path = metrics_root / f"{ds}_{split}_static_metrics.csv"
    metrics = pd.read_csv(metrics_path, dtype={"id": str}).set_index("id", verify_integrity=True)
    metric_names = [c for c in metrics.columns if c != "code_sha256"]
    if len(metric_names) != 26 or not pd.Index(ids).difference(metrics.index).empty:
        raise ValueError(f"Static metric schema/ID coverage error in {metrics_path}")
    static = metrics.reindex(ids)[metric_names].to_numpy(dtype=np.float32)
    h3 = np.column_stack((sup_x, static)).astype(np.float64)
    h3_names = sup_names + metric_names

    expected_family, _ = extract_benchmark_family(benchmark, ds, split)
    expected_family = expected_family.set_index("id").reindex(ids)
    if expected_family.isna().any().any():
        raise ValueError(f"Benchmark score ID coverage error for {ds}/{split}")
    family_path = llm_root / f"{ds}_{split}_llm_10.csv"
    family_frame = pd.read_csv(family_path, dtype={"id": str}).set_index("id", verify_integrity=True)
    if list(family_frame.columns) != list(FAMILY_NAMES) or not family_frame.index.equals(pd.Index(ids)):
        family_frame = family_frame.reindex(ids)
    if list(family_frame.columns) != list(FAMILY_NAMES) or family_frame.isna().any().any():
        raise ValueError(f"LAVE 10-feature file schema/ID coverage error for {ds}/{split}")
    family = family_frame.to_numpy(dtype=np.float64)
    expected_values = expected_family.loc[:, list(FAMILY_NAMES)].to_numpy(dtype=np.float64)
    if not np.allclose(family, expected_values, rtol=0, atol=1e-15):
        delta = float(np.max(np.abs(family - expected_values)))
        raise ValueError(f"LAVE arm scores do not match GRACE benchmark output: {ds}/{split}; max_abs={delta}")

    b2 = logit(family[:, FAMILY_NAMES.index("B2")])
    b2_flip = logit(family[:, FAMILY_NAMES.index("B2-flip")])
    b2_nolabel = logit(family[:, FAMILY_NAMES.index("B2-nolabel")])
    signals = np.column_stack((b2, b2 - b2_flip, b2 - b2_nolabel))
    raw_expected = np.column_stack((h3, family, signals))
    raw_path = matrix_root / f"{ds}_{split}_lave_raw47.npz"
    with np.load(raw_path, allow_pickle=False) as z:
        raw_ids, raw = z["ids"].astype(str), np.asarray(z["X"], dtype=np.float64)
        raw_names = z["feature_names"].astype(str).tolist()
    names47 = h3_names + list(FAMILY_NAMES) + list(SIGNAL_NAMES)
    if not np.array_equal(raw_ids, ids) or raw.shape != (len(ids), 47) or raw_names != names47:
        raise ValueError(f"Raw 47-column matrix schema/IDs differ for {ds}/{split}")
    if not np.array_equal(raw, raw_expected):
        delta = float(np.max(np.abs(raw - raw_expected)))
        raise ValueError(f"Raw LAVE matrix differs from separate source files for {ds}/{split}: {delta}")

    design_path = matrix_root / f"{ds}_{split}_lave_149.npz"
    with np.load(design_path, allow_pickle=False) as z:
        design_ids, design = z["ids"].astype(str), np.asarray(z["X"], dtype=np.float64)
        names149 = z["feature_names"].astype(str).tolist()
    expected_names149 = ([f"H3B:{n}" for n in h3_names]
                         + [f"LLM:{n}" for n in FAMILY_NAMES]
                         + [f"Qwen:{n}" for n in SIGNAL_NAMES]
                         + [f"H3B:{h}*Qwen:{q}" for h in h3_names for q in SIGNAL_NAMES])
    if (not np.array_equal(design_ids, ids) or design.shape != (len(ids), 149)
            or names149 != expected_names149):
        raise ValueError(f"149-column matrix schema/IDs differ for {ds}/{split}")
    if not np.isfinite(design).all():
        raise ValueError(f"Nonfinite design matrix in {design_path}")
    scalers_path = matrix_root / f"{ds}_validation_scalers.json"
    scalers = json.loads(scalers_path.read_text(encoding="utf-8"))
    h = (raw[:, :34] - scalers["h3_mean"]) / scalers["h3_scale"]
    a = (raw[:, 34:44] - scalers["family_mean"]) / scalers["family_scale"]
    q = (raw[:, 44:47] - scalers["signal_mean"]) / scalers["signal_scale"]
    interaction_raw = np.einsum("ni,nj->nij", h, q).reshape(len(ids), 102)
    interaction = (interaction_raw - scalers["interaction_mean"]) / scalers["interaction_scale"]
    rebuilt = np.column_stack((h, a, q, interaction))
    design_error = float(np.max(np.abs(rebuilt - design)))
    if design_error > 2e-12:
        raise ValueError(f"149-column design differs from saved validation scalers for {ds}/{split}: {design_error}")
    if split == "validation":
        for key, block in (("h3", raw[:, :34]), ("family", raw[:, 34:44]),
                           ("signal", raw[:, 44:47])):
            mean, scale = block.mean(axis=0), block.std(axis=0)
            scale = np.where(scale > 1e-12, scale, 1.0)
            if not np.allclose(mean, scalers[f"{key}_mean"], rtol=0, atol=1e-12):
                raise ValueError(f"{key} scaler mean was not fit on validation for {ds}")
            if not np.allclose(scale, scalers[f"{key}_scale"], rtol=0, atol=1e-12):
                raise ValueError(f"{key} scaler scale was not fit on validation for {ds}")
        h_val = (raw[:, :34] - scalers["h3_mean"]) / scalers["h3_scale"]
        q_val = (raw[:, 44:47] - scalers["signal_mean"]) / scalers["signal_scale"]
        inter_val = np.einsum("ni,nj->nij", h_val, q_val).reshape(len(ids), 102)
        im, isc = inter_val.mean(axis=0), inter_val.std(axis=0)
        isc = np.where(isc > 1e-12, isc, 1.0)
        if not np.allclose(im, scalers["interaction_mean"], rtol=0, atol=1e-12):
            raise ValueError(f"Interaction scaler mean was not fit on validation for {ds}")
        if not np.allclose(isc, scalers["interaction_scale"], rtol=0, atol=1e-12):
            raise ValueError(f"Interaction scaler scale was not fit on validation for {ds}")
    return {"rows": len(ids), "sup_columns": int(sup_x.shape[1]),
            "static_columns": int(static.shape[1]), "llm_columns": int(family.shape[1]),
            "prompt_signal_columns": int(signals.shape[1]), "interaction_columns": 102,
            "raw47_matches_sources_exactly": True, "design_columns": int(design.shape[1]),
            "design_max_abs_error_vs_saved_scalers": design_error,
            "benchmark_scores_match_exactly": True}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sup-dir", type=Path, required=True)
    ap.add_argument("--metrics-dir", type=Path, required=True)
    ap.add_argument("--llm-dir", type=Path, required=True)
    ap.add_argument("--benchmark-results", type=Path, required=True)
    ap.add_argument("--matrix-dir", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    benchmark_path = args.benchmark_results.resolve()
    benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
    manifest = json.loads((args.llm_dir.resolve() / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("benchmark_sha256") != sha(benchmark_path):
        raise ValueError("LLM feature manifest does not point to this benchmark output hash")
    if manifest.get("source") != BENCHMARK_SOURCE_LABEL:
        raise ValueError("LLM feature manifest has an unexpected source")
    report = {"schema": "lave_source_verification_v2",
              "benchmark_output": benchmark_path.relative_to(Path(__file__).resolve().parents[1]).as_posix(),
              "benchmark_sha256": sha(benchmark_path),
              "benchmark_schema": benchmark.get("schema_version"),
              "threshold_registry": benchmark.get("threshold_registry"),
              "checks": {}, "datasets": {}}
    for ds in DATASETS:
        report["datasets"][ds] = {}
        for split in SPLITS:
            summary = verify_split(ds, split, args.sup_dir.resolve(), args.metrics_dir.resolve(),
                                   args.llm_dir.resolve(), args.matrix_dir.resolve(), benchmark)
            report["datasets"][ds][split] = summary
            print(f"{ds}/{split}: SUP + static + benchmark scores reproduce raw47; design has 149 columns")
    report["checks"] = {
        "llm_features_read_from_grace_benchmark_output": True,
        "benchmark_test_labels_redacted": benchmark.get("release_policy") == "test-label-redacted",
        "benchmark_scores_match_llm_files": True,
        "raw47_matches_separate_source_files": True,
        "all_design_matrices_have_149_columns": True,
    }
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

