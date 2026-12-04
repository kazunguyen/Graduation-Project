"""Does the frozen CodeT5 geometry already group functions of the same commit? (Devign, no labels used for the geometry.)

For every test function whose commit also occurs in train: cosine nearest neighbour in train over the frozen CodeT5
vectors (the vectors SUP-LR is trained on); report how often that neighbour has the same commit, against the chance
rate (random train function), and how well 'label of the nearest neighbour' ranks test labels. Also report the same
quantities with the neighbour restricted to train functions of a different commit.
Run (WSL, repo root): python LAVE_vs_SUP/embedding_geometry.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

REPO = Path(__file__).resolve().parents[1]
CACHE = REPO / "GRACE/output/local_full/devign/embedding_cache"
FREEZE = REPO / "GRACE/output/research_freeze_20261101/devign"


def load(split):
    man = json.loads((CACHE / split / "manifest.json").read_text(encoding="utf-8"))["rows"]
    v = np.load(CACHE / split / "vectors.npy").astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    meta = pd.read_json(FREEZE / f"{split}_manifest.jsonl", lines=True).set_index("id")
    ids = [r["id"] for r in man]
    return v, meta.loc[ids, ["commit_id", "label"]].reset_index(drop=True)


vt, mt = load("train")
vs, ms = load("test")
sim = vs @ vt.T
seen = ms.commit_id.isin(set(mt.commit_id)).to_numpy()
same = (mt.commit_id.to_numpy()[None, :] == ms.commit_id.to_numpy()[:, None])
nn = sim.argmax(1)
nn_same = same[np.arange(len(ms)), nn]
chance = same[seen].mean()   # share of train rows with the same commit, per seen test row (average)
print("test rows with commit seen in train:", int(seen.sum()), "of", len(ms))
print("1-NN has the SAME commit: seen rows %.3f  (chance per random train row %.5f)" % (nn_same[seen].mean(), chance))
y = ms.label.to_numpy()
nn_label = mt.label.to_numpy()[nn]
print("AUROC of 1-NN label  seen: %.3f  unseen: %.3f" % (roc_auc_score(y[seen], nn_label[seen]), roc_auc_score(y[~seen], nn_label[~seen])))
# neighbour from a different commit only
sim_d = np.where(same, -np.inf, sim)
nn_d = sim_d.argmax(1)
nl_d = mt.label.to_numpy()[nn_d]
print("AUROC of 1-NN label with SAME-commit rows masked out  seen: %.3f  unseen: %.3f" % (roc_auc_score(y[seen], nl_d[seen]), roc_auc_score(y[~seen], nl_d[~seen])))
# mean cosine to same-commit train rows vs to other train rows
sm = np.array([sim[i][same[i]].mean() for i in np.where(seen)[0]])
om = np.array([sim[i][~same[i]].mean() for i in np.where(seen)[0]])
print("mean cosine to same-commit train rows %.3f vs to other train rows %.3f" % (sm.mean(), om.mean()))
