"""Create LAVE's 149-column design; scaling is fit on validation only."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE_WIDTH, FAMILY_WIDTH, SIGNAL_WIDTH = 34, 10, 3
RAW_WIDTH, DESIGN_WIDTH = 47, 149
EPS = 1e-6
DATASETS = ("devign", "reveal")
SPLITS = ("validation", "test")
SIGNAL_NAMES = ("B2_logodds", "B2_minus_flip_logodds", "B2_minus_nolabel_logodds")
FAMILY_NAMES = ("B0", "B1", "B1-full", "B2", "B2-flip",
                "B2-labelonly", "B2-nolabel", "B3",
                "mean_B1-shuf_42_43_44", "mean_B2-rand_42_43_44")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_sup(path: Path):
    with np.load(path, allow_pickle=False) as z:
        ids = z["ids"].astype(str)
        x = np.asarray(z["X"], dtype=np.float64)
        names = z["feature_names"].astype(str).tolist()
    if x.shape != (len(ids), 8) or len(names) != 8 or names[5] != "p_gate":
        raise ValueError(f"SUP output schema mismatch in {path}: {x.shape}")
    if len(set(ids)) != len(ids) or not np.isfinite(x).all():
        raise ValueError(f"H3-B IDs/values invalid in {path}")
    return ids, x, names


def align(frame: pd.DataFrame, ids: np.ndarray, path: Path, columns: tuple[str, ...]):
    frame = frame.set_index("id", verify_integrity=True)
    missing = pd.Index(ids).difference(frame.index)
    if len(missing):
        raise ValueError(f"{path} missing {len(missing)} required IDs")
    frame = frame.reindex(ids)
    values = frame.loc[:, list(columns)].to_numpy(dtype=np.float64)
    if not np.isfinite(values).all():
        raise ValueError(f"Nonfinite values in {path}")
    return values


def logit(p):
    p = np.clip(np.asarray(p, dtype=np.float64), EPS, 1.0 - EPS)
    return np.log(p) - np.log1p(-p)


def standardize(train: np.ndarray, other: np.ndarray):
    mean = train.mean(axis=0)
    scale = train.std(axis=0)
    scale = np.where(scale > 1e-12, scale, 1.0)
    return (train - mean) / scale, (other - mean) / scale, mean, scale


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sup-dir", type=Path, required=True,
                    help="Step 1 output root containing 8-column SUP predictions")
    ap.add_argument("--llm-dir", type=Path, required=True,
                    help="Output directory from step3_aggregate_llm_scores.py (10 features)")
    ap.add_argument("--metrics-dir", type=Path, required=True,
                    help="Output directory from step2_compute_source_metrics.py")
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()
    sup_root, llmdir, out = args.sup_dir.resolve(), args.llm_dir.resolve(), args.output_dir.resolve()
    metrics_root = args.metrics_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "lave_design_v2", "base_width": BASE_WIDTH,
                "llm_family_width": FAMILY_WIDTH, "prompt_signal_width": SIGNAL_WIDTH,
                "raw_width": RAW_WIDTH, "interaction_width": BASE_WIDTH * SIGNAL_WIDTH,
                "design_width": DESIGN_WIDTH,
                "scale_fit_split": "validation only", "files": {}}

    for dataset in DATASETS:
        raw_by_split, ids_by_split = {}, {}
        h3_names_by_dataset = None
        family_by_split = {}
        for split in SPLITS:
            sup_path = sup_root / dataset / f"sup_{split}.npz"
            ids, sup_x, sup_names = read_sup(sup_path)
            family_path = llmdir / f"{dataset}_{split}_llm_10.csv"
            family_frame = pd.read_csv(family_path, dtype={"id": str})
            family = align(family_frame, ids, family_path, FAMILY_NAMES)
            if family.shape != (len(ids), FAMILY_WIDTH) or np.any((family < 0) | (family > 1)):
                raise ValueError(f"Invalid 10-feature LLM probability matrix in {family_path}")
            family_by_split[split] = family
            b2 = logit(family[:, FAMILY_NAMES.index("B2")])
            b2_flip = logit(family[:, FAMILY_NAMES.index("B2-flip")])
            b2_nolabel = logit(family[:, FAMILY_NAMES.index("B2-nolabel")])
            signals = np.column_stack((b2, b2 - b2_flip, b2 - b2_nolabel))
            metrics_path = metrics_root / f"{dataset}_{split}_static_metrics.csv"
            metric_frame = pd.read_csv(metrics_path, dtype={"id": str})
            metric_names = [n for n in metric_frame.columns if n not in ("id", "code_sha256")]
            if len(metric_names) != 26:
                raise ValueError(f"Expected 26 static metrics in {metrics_path}, got {len(metric_names)}")
            # H3-B stores its final 34-column matrix as float32; restore that
            # dtype boundary so the split SUP/static assembly is bit-exact.
            static = align(metric_frame, ids, metrics_path, tuple(metric_names)).astype(np.float32).astype(np.float64)
            h3_names = sup_names + metric_names
            expected_h3_names = [
                "logit_semantic_lr", "logit_semantic_lr_balanced", "logit_semantic_mlp",
                "logit_lexical", "logit_numeric", "p_gate", "abs_p_gate_minus_half",
                "abs_semantic_mlp_minus_lexical", "log_bytes", "log_lines", "log_tokens",
                "if", "else", "for", "while", "switch", "case", "return", "goto",
                "break", "sizeof", "null", "star", "arrow", "bracket", "compare",
                "logical", "arithmetic", "allocation", "release", "copy", "input",
                "error", "assert",
            ]
            if h3_names != expected_h3_names:
                raise ValueError(f"Combined H3-B feature order differs from report schema: {dataset}/{split}")
            x = np.column_stack((sup_x, static))
            if h3_names_by_dataset is None:
                h3_names_by_dataset = h3_names
            elif h3_names != h3_names_by_dataset:
                raise ValueError(f"H3-B feature order changed between splits: {dataset}")
            ids_by_split[split] = ids
            raw_by_split[split] = np.column_stack((x, family, signals))
            if raw_by_split[split].shape != (len(ids), RAW_WIDTH):
                raise AssertionError("Expected 34 + 10 + 3 = 47 raw columns")

        val = raw_by_split["validation"]
        test = raw_by_split["test"]
        hv, ht, hmean, hscale = standardize(val[:, :BASE_WIDTH], test[:, :BASE_WIDTH])
        av, at, amean, ascale = standardize(val[:, BASE_WIDTH:BASE_WIDTH + FAMILY_WIDTH],
                                             test[:, BASE_WIDTH:BASE_WIDTH + FAMILY_WIDTH])
        qv, qt, qmean, qscale = standardize(val[:, BASE_WIDTH + FAMILY_WIDTH:],
                                             test[:, BASE_WIDTH + FAMILY_WIDTH:])
        raw_interactions_val = np.einsum("ni,nj->nij", hv, qv).reshape(len(val), BASE_WIDTH * SIGNAL_WIDTH)
        raw_interactions_test = np.einsum("ni,nj->nij", ht, qt).reshape(len(test), BASE_WIDTH * SIGNAL_WIDTH)
        imean = raw_interactions_val.mean(axis=0)
        iscale = raw_interactions_val.std(axis=0)
        iscale = np.where(iscale > 1e-12, iscale, 1.0)
        iv = (raw_interactions_val - imean) / iscale
        it = (raw_interactions_test - imean) / iscale
        designs = {
            "validation": np.column_stack((hv, av, qv, iv)),
            "test": np.column_stack((ht, at, qt, it)),
        }
        if any(d.shape[1] != DESIGN_WIDTH or not np.isfinite(d).all() for d in designs.values()):
            raise ValueError("LAVE design must be finite with 149 columns")
        h3_feature_names = [f"H3B:{n}" for n in h3_names_by_dataset]
        family_feature_names = [f"LLM:{n}" for n in FAMILY_NAMES]
        signal_feature_names = [f"Qwen:{n}" for n in SIGNAL_NAMES]
        interaction_feature_names = [f"H3B:{h}*Qwen:{q}" for h in h3_names for q in SIGNAL_NAMES]
        names149 = h3_feature_names + family_feature_names + signal_feature_names + interaction_feature_names
        if len(names149) != DESIGN_WIDTH:
            raise AssertionError("Wrong 149-column feature-name registry")
        scalers = {"h3_mean": hmean.tolist(), "h3_scale": hscale.tolist(),
                   "family_mean": amean.tolist(), "family_scale": ascale.tolist(),
                   "signal_mean": qmean.tolist(), "signal_scale": qscale.tolist(),
                   "interaction_mean": imean.tolist(), "interaction_scale": iscale.tolist(),
                   "fit_ids_sha256": hashlib.sha256("\n".join(ids_by_split["validation"]).encode()).hexdigest()}
        for split, x in designs.items():
            ids = ids_by_split[split]
            target = out / f"{dataset}_{split}_lave_149.npz"
            np.savez_compressed(target, ids=ids, X=x.astype(np.float64), feature_names=np.asarray(names149))
            raw_path = out / f"{dataset}_{split}_lave_raw47.npz"
            np.savez_compressed(raw_path, ids=ids, X=raw_by_split[split].astype(np.float64),
                                feature_names=np.asarray(h3_names_by_dataset + list(FAMILY_NAMES) + list(SIGNAL_NAMES)))
            manifest["files"][f"{dataset}/{split}"] = {
                "design": target.name, "design_sha256": sha(target), "rows": len(ids),
                "raw47": raw_path.name, "raw47_sha256": sha(raw_path),
                "ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest(),
            }
        (out / f"{dataset}_validation_scalers.json").write_text(
            json.dumps(scalers, indent=2) + "\n", encoding="utf-8")
        print(f"{dataset}: validation/test matrices built (47 raw inputs, 149 scaled design columns)")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

