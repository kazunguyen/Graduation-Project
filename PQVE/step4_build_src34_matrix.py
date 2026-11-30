"""Step 4 (PQVE): assemble the 34-column SRC-34 matrix from the step 1 and step 2 outputs.

PQVE (P_pre) uses only the 34 source-code features: 8 SUP/gate columns (LAVE step 1) plus
26 static code metrics (LAVE step 2). No LLM score, prompt signal or interaction product is used.
The matrix is left unscaled: the StandardScaler is part of the model and is fitted inside each CV fold.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

DATASETS = ("devign", "reveal")
SPLITS = ("validation", "test")
SRC34_NAMES = [
    "logit_semantic_lr", "logit_semantic_lr_balanced", "logit_semantic_mlp",
    "logit_lexical", "logit_numeric", "p_gate", "abs_p_gate_minus_half",
    "abs_semantic_mlp_minus_lexical", "log_bytes", "log_lines", "log_tokens",
    "if", "else", "for", "while", "switch", "case", "return", "goto",
    "break", "sizeof", "null", "star", "arrow", "bracket", "compare",
    "logical", "arithmetic", "allocation", "release", "copy", "input",
    "error", "assert",
]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_sup(path: Path):
    with np.load(path, allow_pickle=False) as z:
        ids = z["ids"].astype(str)
        x = np.asarray(z["X"], dtype=np.float64)
        names = z["feature_names"].astype(str).tolist()
    if x.shape != (len(ids), 8) or len(names) != 8 or names[5] != "p_gate":
        raise ValueError(f"SUP schema mismatch in {path}: {x.shape}")
    if len(set(ids)) != len(ids) or not np.isfinite(x).all():
        raise ValueError(f"invalid IDs/values in {path}")
    return ids, x, names


def read_static(path: Path, ids: np.ndarray):
    frame = pd.read_csv(path, dtype={"id": str}).set_index("id", verify_integrity=True)
    names = [n for n in frame.columns if n != "code_sha256"]
    if len(names) != 26 or pd.Index(ids).difference(frame.index).size:
        raise ValueError(f"static metrics in {path} do not cover the SUP IDs with 26 columns")
    # H3-B keeps its 34-column matrix as float32; restore that dtype boundary (same as LAVE step 4).
    x = frame.reindex(ids)[names].to_numpy(dtype=np.float64).astype(np.float32).astype(np.float64)
    if not np.isfinite(x).all():
        raise ValueError(f"nonfinite static metrics in {path}")
    return x, names


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sup-dir", type=Path, required=True, help="LAVE step 1 output (sup_{split}.npz)")
    ap.add_argument("--metrics-dir", type=Path, required=True, help="LAVE step 2 output (static CSVs)")
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"output directory must be empty: {out}")
    manifest = {"schema": "pqve_src34_v1", "width": 34, "scaling": "none (scaler is fitted inside the model)",
                "feature_names": SRC34_NAMES, "files": {}}
    for ds in DATASETS:
        for split in SPLITS:
            sup_path = args.sup_dir.resolve() / ds / f"sup_{split}.npz"
            metrics_path = args.metrics_dir.resolve() / f"{ds}_{split}_static_metrics.csv"
            ids, sup_x, sup_names = read_sup(sup_path)
            static, static_names = read_static(metrics_path, ids)
            if sup_names + static_names != SRC34_NAMES:
                raise ValueError(f"{ds}/{split}: column order differs from the SRC-34 schema")
            x = np.column_stack([sup_x, static])
            target = out / f"{ds}_{split}_pqve_34.npz"
            np.savez_compressed(target, ids=ids, X=x, feature_names=np.asarray(SRC34_NAMES))
            manifest["files"][f"{ds}/{split}"] = {
                "file": target.name, "rows": len(ids), "sha256": sha(target),
                "sup_sha256": sha(sup_path), "static_sha256": sha(metrics_path)}
            print(f"{ds}/{split}: {len(ids)} rows x 34 columns", flush=True)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
