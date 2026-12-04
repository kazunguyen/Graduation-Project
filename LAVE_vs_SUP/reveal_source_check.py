"""ReVeal counterpart of the Devign commit analysis. ReVeal has no commit_id, but every function has a source_id,
which equals the bootstrap group (file) used in the evaluation. Run (WSL, repo root):
    python LAVE_vs_SUP/reveal_source_check.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

REPO = Path(__file__).resolve().parents[1]
F = REPO / "GRACE/output/research_freeze_20261101/reveal"
C = REPO / "GRACE/output/local_full/reveal/embedding_cache"


def raw(split):
    return pd.read_json(F / f"{split}_raw.jsonl", lines=True, dtype={"source_id": str}).set_index("id")[["source_id", "target"]]


def vec(split):
    ids = [r["id"] for r in json.loads((C / split / "manifest.json").read_text(encoding="utf-8"))["rows"]]
    v = np.load(C / split / "vectors.npy").astype(np.float32)
    return ids, v / np.linalg.norm(v, axis=1, keepdims=True)


ids_t, vt = vec("train")
ids_s, vs = vec("test")
tr, te = raw("train").loc[ids_t].reset_index(drop=True), raw("test").loc[ids_s].reset_index(drop=True)
y = te.target.to_numpy(int)
rate = tr.groupby("source_id").target.agg(["mean", "size"])
print("train sources:", len(rate), " test rows whose source is in train: %.3f" % te.source_id.isin(rate.index).mean())
print("rows per source (train): median %d, max %d" % (rate["size"].median(), rate["size"].max()))
seen = te.source_id.isin(rate.index).to_numpy()
prior = te.source_id.map(rate["mean"]).to_numpy(float)
print("AUROC of the train positive rate of the function's own source: %.3f (rows seen: %d)" % (roc_auc_score(y[seen], prior[seen]), seen.sum()))
sim = vs @ vt.T
same = tr.source_id.to_numpy()[None, :] == te.source_id.to_numpy()[:, None]
nn = sim.argmax(1)
nl = tr.target.to_numpy()[nn]
print("1-NN has the SAME source: %.3f (chance per random train row %.4f)" % (same[np.arange(len(te)), nn].mean(), same.mean()))
print("AUROC of 1-NN label: %.3f" % roc_auc_score(y, nl))
nl_d = tr.target.to_numpy()[np.where(same, -np.inf, sim).argmax(1)]
print("AUROC of 1-NN label with same-source rows masked out: %.3f" % roc_auc_score(y, nl_d))
print("mean cosine to same-source train rows %.3f vs others %.3f" % (
    np.mean([sim[i][same[i]].mean() for i in range(len(te)) if same[i].any()]),
    np.mean([sim[i][~same[i]].mean() for i in range(len(te)) if same[i].any()])))
