"""Collect the descriptive numbers quoted in the thesis that are not produced by another evaluation script.

Every value is recomputed from files of the repository (or from the frozen local inputs that the pipelines use) and
written to evaluating/results/pen1/report_facts.json, so that each number in the report can be traced to one file:

  dataset_splits      size and positive count of each split, before and after cleaning the train split (Table 3.1),
                      and the number of commit / file groups of the validation split.
  b3_pool             construction and review counts of the contrastive pair pool of B3 (Table 3.4).
  positive_rate_at_0_5  share of test functions predicted vulnerable at threshold 0.5 by B1, B2 and B3 (RQ4, RQ5).
  sup_validation      AUROC of the five SUP base models and of p_gate on validation, mean probability of the plain and
                      the balanced CodeT5 logistic regressions, and which candidate the gate selected (Section 4.3.1).
  example_function    the input values and the LAVE / PQVE outputs of devign:test:21385 (Figure 4.1, Section 4.2).
  locked_models       C, threshold and OOF AP of LAVE and PQVE locked on validation (Section 4.3.2).

Run from the repository root:
    python evaluating/report_facts.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

REPO = Path(__file__).resolve().parents[1]
LABELS = REPO / "GRACE/output/frozen_inputs/inputs.parquet"
FREEZE = REPO / "GRACE/output/research_freeze_20261101"
B3 = REPO / "GRACE/B3v2/evidence"
OUT = REPO / "evaluating/results/pen1/report_facts.json"
DATASETS = ("devign", "reveal")
EXAMPLE = "devign:test:21385"


def jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.asarray(x, dtype=np.float64)))


def dataset_splits() -> dict:
    labels = pd.read_parquet(LABELS, columns=["dataset", "split", "target_label", "group_id"])
    out = {}
    for ds in DATASETS:
        train = jsonl(FREEZE / ds / "train_manifest.jsonl")
        kept = [r for r in train if r["keep_in_bank"]]
        res = {"train": {"original": len(train), "original_positive": sum(r["label"] for r in train),
                         "cleaned": len(kept), "cleaned_positive": sum(r["label"] for r in kept)}}
        for split in ("validation", "test"):
            t = labels[(labels.dataset == ds) & (labels.split == split)]
            res[split] = {"n": int(len(t)), "positive": int(t.target_label.sum()),
                          "positive_rate": float(t.target_label.mean()), "groups": int(t.group_id.nunique())}
        out[ds] = res
    return out


def b3_pool() -> dict:
    out = {}
    for ds in DATASETS:
        reviewed = jsonl(B3 / "pairs" / f"reviewed_{ds}.jsonl")
        approve = {"sim-reviewer-A": 0, "sim-reviewer-B": 0}
        both = 0
        for r in reviewed:
            ok = {v["reviewer"]: v["decision"] == "approve" for v in r["reviews"]}
            for k in approve:
                approve[k] += int(ok.get(k, False))
            both += int(all(ok.get(k, False) for k in approve))
        summary = json.loads((B3 / "prompt_summaries" / f"summary_{ds}_test.json").read_text(encoding="utf-8"))
        res = {"candidate_pairs": len(jsonl(B3 / "pairs" / f"{ds}_pairs.jsonl")), "reviewed": len(reviewed),
               "approved_reviewer_A": approve["sim-reviewer-A"], "approved_reviewer_B": approve["sim-reviewer-B"],
               "approved_both": both, "accepted_after_dedup": len(jsonl(B3 / "pairs" / f"accepted_{ds}.jsonl")),
               "feasible_after_length_filter": summary["feasible_pairs"]}
        recovery = REPO / "GRACE/output/b3v2/recovery/devign_patched_review_pairs.jsonl"
        if ds == "devign" and recovery.exists():
            with recovery.open(encoding="utf-8") as f:
                res["patched_version_reconstructed"] = sum(1 for line in f if line.strip())
        out[ds] = res
    return out


def positive_rate_at_0_5() -> dict:
    bench = json.loads((REPO / "GRACE/benchmarking/output/benchmark_results.json").read_text(encoding="utf-8"))
    out = {ds: {} for ds in DATASETS}
    for arm in ("B1", "B2"):
        for run in bench["arms"][arm]:
            if run["split"] == "test" and run["seed"] == 42:
                s = np.array([p["score"] for p in run["predictions"]])
                out[run["dataset"]][arm] = {"n": int(len(s)), "rate": float((s >= 0.5).mean())}
    for ds in DATASETS:
        recs = jsonl(B3 / "results/B3/test" / ds / "output/seed_42" / ds / "test/records.jsonl")
        s = np.array([r["s"] for r in recs])
        out[ds]["B3"] = {"n": int(len(s)), "rate": float((s >= 0.5).mean())}
    return out


def sup_validation() -> dict:
    labels = pd.read_parquet(LABELS, columns=["id", "dataset", "split", "target_label"])
    labels = labels[labels.split == "validation"].set_index("id")
    out = {}
    for ds in DATASETS:
        z = np.load(REPO / f"LAVE/output/sup_predictions/{ds}/sup_validation.npz", allow_pickle=False)
        ids, X, names = z["ids"].astype(str), z["X"].astype(np.float64), list(z["feature_names"].astype(str))
        y = labels.loc[ids, "target_label"].to_numpy(int)
        res = {"n": int(len(y)), "positive_rate": float(y.mean()),
               "auroc": {names[j]: float(roc_auc_score(y, X[:, j])) for j in range(6)},
               "mean_probability": {"semantic_lr": float(sigmoid(X[:, 0]).mean()),
                                    "semantic_lr_balanced": float(sigmoid(X[:, 1]).mean())}}
        gate = X[:, names.index("p_gate")]
        logit_gate = np.log(gate / (1 - gate))
        # Which of the six H3-B candidates the gate is: a single base model, or a logistic fusion of base logits.
        single = {n: float(np.abs(sigmoid(X[:, names.index(n)]) - gate).max())
                  for n in ("logit_semantic_lr", "logit_semantic_lr_balanced", "logit_semantic_mlp", "logit_lexical")}
        fusion_all = [names.index(n) for n in ("logit_semantic_lr", "logit_semantic_mlp", "logit_lexical", "logit_numeric")]
        A = np.c_[np.ones(len(X)), X[:, fusion_all]]
        coef = np.linalg.lstsq(A, logit_gate, rcond=None)[0]
        res["gate"] = {"max_abs_diff_to_single_model": single,
                       "fusion_all_max_abs_logit_residual": float(np.abs(A @ coef - logit_gate).max()),
                       "selected": min(single, key=single.get) if min(single.values()) < 1e-6 else
                       ("fusion_all (logistic fusion of logit_semantic_lr, logit_semantic_mlp, logit_lexical, logit_numeric)"
                        if np.abs(A @ coef - logit_gate).max() < 1e-4 else "unidentified")}
        out[ds] = res
    return out


def example_function() -> dict:
    ds = EXAMPLE.split(":")[0]
    z = np.load(REPO / f"LAVE/output/matrices/{ds}_test_lave_raw47.npz", allow_pickle=False)
    ids, X, names = list(z["ids"].astype(str)), z["X"].astype(np.float64), list(z["feature_names"].astype(str))
    row = dict(zip(names, X[ids.index(EXAMPLE)].tolist()))
    post = pd.read_csv(REPO / "LAVE/output/test/frozen_test_predictions.csv", dtype={"id": str}).set_index("id")
    pre = pd.read_csv(REPO / "PQVE/output/test/frozen_test_predictions.csv", dtype={"id": str}).set_index("id")
    return {"id": EXAMPLE, "raw47": row,
            "size_counts": {k: int(round(np.expm1(row[f"log_{k}"]))) for k in ("bytes", "lines", "tokens")},
            "base_model_probability": {n[len("logit_"):]: float(sigmoid(row[n])) for n in names[:5]},
            "P_post_LAVE": float(post.loc[EXAMPLE, "P_post"]), "P_pre_PQVE": float(pre.loc[EXAMPLE, "P_pre"])}


def locked_models() -> dict:
    lave = json.loads((REPO / "LAVE/output/model/lave_weights.json").read_text(encoding="utf-8"))["datasets"]
    with np.load(REPO / "PQVE/output/model/pqve_weights.npz", allow_pickle=False) as w:
        pqve = json.loads(str(w["metadata_json"]))["datasets"]
    keep = ("n_validation", "positives", "groups", "C_grid", "OOF_AP_by_C", "selected_C", "threshold_MCC_from_OOF")
    return {"LAVE": {ds: {k: lave[ds][k] for k in keep} for ds in DATASETS},
            "PQVE": {ds: {k: pqve[ds][k] for k in keep} for ds in DATASETS}}


def main() -> int:
    facts = {"schema": "report_facts_v1", "dataset_splits": dataset_splits(), "b3_pool": b3_pool(),
             "positive_rate_at_0_5": positive_rate_at_0_5(), "sup_validation": sup_validation(),
             "example_function": example_function(), "locked_models": locked_models()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(facts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(facts, indent=1, ensure_ascii=False)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
