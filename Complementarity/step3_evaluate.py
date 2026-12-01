"""Evaluation on the test split: supervised anchors vs B2 (H5.1), PQVE-B2 vs PQVE (H5.2), repair/harm table with
constant and random experts, routing by LLM-call budget (H5.3) and cost.

Reads the frozen scores of step1/step2 (their SHA-256 is checked against the locks before any test label is read) and the
test labels. Every model is thresholded at its own validation-selected threshold; B2 at its locked threshold in
GRACE/benchmarking/thresholds.json. Deltas are M(A) - M(B) with a 95% CI from a paired group bootstrap (5,000 draws,
seed 20261117, groups = commit / file).

Run (WSL, from the repository root):

    python Complementarity/step3_evaluate.py [--anchors-dir DIR] [--pqve-b2-dir DIR] [--output-dir DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import utils as U  # noqa: E402

ARMS = ("SUP-LR", "SUP-MLP", "SUP-METRIC")
SEEDS = (42, 43, 44)
H51_MCC, H51_AUROC = 0.15, 0.68          # H5.1: delta MCC(SUP-LR - B2) >= 0.15 with CI above 0; AUROC(SUP-LR) >= 0.68
H52_MARGIN = 0.02                        # H5.2: upper CI of delta MCC(PQVE-B2 - PQVE) < 0.02
H53_BA = 0.01                            # H5.3: upper CI of delta BA(benefit - random) at q = 10% < 0.01
H53_CONF = 0.02                          # H5.3: upper CI of delta BA and delta MCC (benefit - confidence) at q = 10% < 0.02
HISTORY = U.REPO / "GRACE/history"


def logit(p):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def verdict(delta, lo, hi, margin):
    if lo > 0 and delta >= margin:
        return "benefit"
    if hi < 0:
        return "harm"
    if hi < margin:
        return "no_meaningful_benefit"
    return "inconclusive"


def check_lock(directory: Path, files: dict):
    lock = json.loads((directory / "score_lock.json").read_text(encoding="utf-8"))
    for key, name in files.items():
        if U.sha256(directory / name) != lock[key]:
            raise RuntimeError(f"{directory / name} changed since it was frozen; refusing to read test labels")
    return lock


# ------------------------------------------------------------------ repair / harm and reference experts
def repair_harm(y, h, g, valid):
    out = {}
    for cls in (0, 1):
        m = (y == cls) & valid
        out[f"y={cls}"] = {"n": int(m.sum()), "repair": int((m & (h != y) & (g == y)).sum()),
                           "harm": int((m & (h == y) & (g != y)).sum()),
                           "both_right": int((m & (h == y) & (g == y)).sum()),
                           "both_wrong": int((m & (h != y) & (g != y)).sum())}
    out["total"] = {k: out["y=0"][k] + out["y=1"][k] for k in out["y=0"]}
    out["total"]["invalid_expert"] = int((~valid).sum())
    return out


def oracle_accuracy(y, h, g, valid):
    return float(((h == y) | ((g == y) & valid)).mean())


def reference_experts(y, h, rate, valid):
    """Constant experts (ALL-0, ALL-1) and random experts with the same positive rate (20 draws, seed 42)."""
    out = {}
    for name, g in (("ALL-0", np.zeros_like(y)), ("ALL-1", np.ones_like(y))):
        r = repair_harm(y, h, g, valid)["total"]
        out[name] = {"repair": r["repair"], "harm": r["harm"], "oracle_accuracy": oracle_accuracy(y, h, g, valid)}
    rng = np.random.default_rng(U.RANDOM_SEED)
    rep, harm, orc = [], [], []
    for _ in range(U.N_RANDOM):
        g = (rng.random(len(y)) < rate).astype(int)
        r = repair_harm(y, h, g, valid)["total"]
        rep.append(r["repair"]); harm.append(r["harm"]); orc.append(oracle_accuracy(y, h, g, valid))
    stat = lambda v: {"mean": float(np.mean(v)), "q2.5": float(np.percentile(v, 2.5)), "q95": float(np.percentile(v, 95)),
                      "q97.5": float(np.percentile(v, 97.5))}
    out[f"RANDOM(rate={rate:.4f})"] = {"repair": stat(rep), "harm": stat(harm), "oracle_accuracy_mean": float(np.mean(orc)),
                                        "n_random": U.N_RANDOM, "seed": U.RANDOM_SEED}
    return out


# ------------------------------------------------------------------ routing
def route(h, g, valid, rank, q, tie):
    n = len(h)
    order = np.lexsort((tie, -np.asarray(rank, float)))
    mask = np.zeros(n, bool)
    mask[order[:int(np.ceil(q * n))]] = True
    return np.where(mask & valid, g, h).astype(int), mask


def routing(base, ds_data, W):
    """Budget curve of one baseline. base = (p_val, p_test, tau); the expert is B2 at its locked threshold."""
    p_v, p_t, tau = base
    d = ds_data
    y, g, valid, tie = d["y"], d["g"], d["valid"], d["tie"]
    h = (p_t >= tau).astype(int)
    h_v = (p_v >= tau).astype(int)
    ok = d["valid_val"]
    target = ((h_v != d["y_val"]) & (d["g_val"] == d["y_val"])).astype(float) - ((h_v == d["y_val"]) & (d["g_val"] != d["y_val"])).astype(float)
    router = make_pipeline(StandardScaler(), Ridge(alpha=10.0)).fit(d["X_val"][ok], target[ok])
    benefit = router.predict(d["X_test"])
    conf = -np.abs(logit(p_t) - logit(np.full(len(y), tau)))
    oracle_score = ((h != y) & (g == y) & valid).astype(float)
    rng = np.random.default_rng(U.RANDOM_SEED)
    rows, contrasts = [], []

    def point(final):
        m = U.metrics_of(y, final)
        r = repair_harm(y, h, final, np.ones(len(y), bool))["total"]
        return {"mcc": m["mcc"], "balanced_accuracy": m["ba"], "f1": m["f1"], "repair": r["repair"], "harm": r["harm"]}

    rows.append({"policy": "gate_only", "q": 0.0, "queries": 0, **point(h)})
    rows.append({"policy": "full_expert_with_fallback", "q": 1.0, "queries": int(len(y)), **point(np.where(valid, g, h))})
    for q in U.BUDGETS:
        finals = {}
        finals["benefit"], m_b = route(h, g, valid, benefit, q, tie)
        finals["confidence"], m_c = route(h, g, valid, conf, q, tie)
        _, m_o = route(h, g, valid, oracle_score, q, tie)
        finals["oracle"] = np.where(m_o & (oracle_score > 0), g, h).astype(int)
        masks = {"benefit": m_b, "confidence": m_c, "oracle": m_o}
        for name in ("confidence", "benefit", "oracle"):
            rows.append({"policy": name, "q": q, "queries": int(masks[name].sum()), **point(finals[name])})
        rand_final = [route(h, g, valid, rng.random(len(y)), q, tie)[0] for _ in range(U.N_RANDOM)]
        pts = [point(f) for f in rand_final]
        row = {"policy": "random", "q": q, "queries": int(np.ceil(q * len(y))), "n_random": U.N_RANDOM, "seed": U.RANDOM_SEED}
        for k in ("mcc", "balanced_accuracy", "f1", "repair", "harm"):
            v = np.array([p[k] for p in pts], float)
            row[k] = float(np.nanmean(v)); row[k + "_q2.5"] = float(np.nanpercentile(v, 2.5)); row[k + "_q97.5"] = float(np.nanpercentile(v, 97.5))
        rows.append(row)
        # paired group bootstrap of benefit - random and benefit - confidence
        F = np.column_stack([finals["benefit"], finals["confidence"]] + rand_final).astype(float)
        tp, fp, fn, tn = U.boot_counts(W, y, F)
        bm = U.from_counts(tp, fp, fn, tn)
        pm = U.from_counts(*U.counts(y, finals["benefit"]))
        rand_ba = np.mean([p["balanced_accuracy"] for p in pts]); rand_mcc = np.nanmean([p["mcc"] for p in pts])
        conf_pt = point(finals["confidence"])
        for metric, key in (("balanced_accuracy", "ba"), ("mcc", "mcc")):
            d_rand = bm[key][:, 0] - np.nanmean(bm[key][:, 2:], axis=1)
            d_conf = bm[key][:, 0] - bm[key][:, 1]
            b_point = float(pm[key])
            contrasts.append({"q": q, "metric": metric, "benefit_minus_random": {"value": b_point - (rand_ba if key == "ba" else rand_mcc), "ci95": U.ci(d_rand)},
                              "benefit_minus_confidence": {"value": b_point - conf_pt[metric], "ci95": U.ci(d_conf)}})
    return {"gate_threshold": tau, "rows": rows, "contrasts": contrasts}


# ------------------------------------------------------------------ main
def b2_gpu_seconds():
    out = {}
    for ds in U.DATASETS:
        for split in ("validation", "test"):
            path = HISTORY / ds / split / "B2" / "42" / "records.jsonl"
            if path.is_file():
                el = [json.loads(line)["elapsed_s"] for line in path.open(encoding="utf-8") if line.strip()]
                out[f"{ds}/{split}"] = {"rows": len(el), "mean_seconds_per_prompt": float(np.mean(el)),
                                        "seconds_per_1000_samples": float(np.mean(el) * 1000)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    here = Path(__file__).resolve().parent
    ap.add_argument("--anchors-dir", type=Path, default=here / "output/anchors")
    ap.add_argument("--pqve-b2-dir", type=Path, default=here / "output/pqve_b2")
    ap.add_argument("--output-dir", type=Path, default=here / "results")
    args = ap.parse_args()
    lock_a = check_lock(args.anchors_dir, {"predictions_sha256": "anchor_scores.csv", "summary_sha256": "anchor_summary.json"})
    lock_p = check_lock(args.pqve_b2_dir, {"predictions_sha256": "pqve_b2_scores.csv", "summary_sha256": "pqve_b2_summary.json"})
    anchors = pd.read_csv(args.anchors_dir / "anchor_scores.csv", dtype={"id": str})
    pqve_scores = pd.read_csv(args.pqve_b2_dir / "pqve_b2_scores.csv", dtype={"id": str})
    a_sum = json.loads((args.anchors_dir / "anchor_summary.json").read_text(encoding="utf-8"))
    p_sum = json.loads((args.pqve_b2_dir / "pqve_b2_summary.json").read_text(encoding="utf-8"))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    names = ("anchors_vs_b2", "pqve_b2", "repair_harm", "routing", "cost")
    if any((args.output_dir / f"{n}.json").exists() for n in names):
        raise FileExistsError(f"results already exist in {args.output_dir}; use a new folder")

    res = {k: {} for k in names[:-1]}
    for ds in U.DATASETS:
        ids, y, grp = U.labels(ds, "test")                  # the only place test labels are read
        ids_v, y_v, _ = U.labels(ds, "validation")
        b2, b2_v, tau_b2 = U.b2_scores(ds, "test", ids), U.b2_scores(ds, "validation", ids_v), U.b2_tau(ds)
        valid, valid_v = np.isfinite(b2), np.isfinite(b2_v)
        W = U.ev.group_draws(grp, U.ev.DRAWS, U.ev.SEED).astype(np.float64)

        def score(frame, column, split, order, **where):
            f = frame[(frame.dataset == ds) & (frame.split == split)]
            for k, v in where.items():
                f = f[f[k] == v]
            return f.set_index("id")[column].reindex(order).to_numpy(float)

        # --- anchors vs B2 (H5.1)
        arms = {}
        for arm in ARMS:
            per_seed, first = {}, None
            for seed in SEEDS:
                s_t = score(anchors, "score", "test", ids, arm=arm, seed=seed)
                tau = a_sum[ds]["arms"][f"{arm}|{seed}"]["tau"]
                if first is not None and np.array_equal(s_t, first[0]) and tau == first[1]:
                    per_seed[str(seed)] = {"same_scores_as_seed": SEEDS[0]}
                    continue
                r = U.ev.paired_delta(y, grp, s_t, b2, tau, tau_b2)
                per_seed[str(seed)] = {"tau": tau, **r}
                first = first or (s_t, tau)
            mean = {k: float(np.mean([per_seed[s]["delta"][k]["value"] for s in per_seed if "delta" in per_seed[s]]))
                    for k in U.ev.METRICS}
            arms[arm] = {"seeds": per_seed, "mean_delta_over_distinct_runs": mean}
        lr = arms["SUP-LR"]["seeds"]["42"]
        d_mcc = lr["delta"]["MCC"]
        arms["H5.1"] = {"delta_MCC": d_mcc["value"], "delta_MCC_ci95": d_mcc["ci95"], "AUROC_SUP_LR": lr["A"]["AUROC"],
                        "criteria": {f"delta_MCC >= {H51_MCC} and CI above 0": bool(d_mcc["value"] >= H51_MCC and d_mcc["ci95"][0] > 0),
                                     f"AUROC(SUP-LR) >= {H51_AUROC}": bool(lr["A"]["AUROC"] >= H51_AUROC)}}
        res["anchors_vs_b2"][ds] = {"B2_tau": tau_b2, "arms": arms}

        # --- PQVE-B2 vs PQVE (H5.2)
        pre, post = score(pqve_scores, "PQVE", "test", ids), score(pqve_scores, "PQVE-B2", "test", ids)
        t_pre, t_post = p_sum[ds]["PQVE"]["tau"], p_sum[ds]["PQVE-B2"]["tau"]
        r = U.ev.paired_delta(y, grp, post, pre, t_post, t_pre)
        lo, hi = r["delta"]["MCC"]["ci95"]
        shared = U.ev.paired_delta(y, grp, post, pre, t_pre, t_pre)      # sensitivity: both models at PQVE's threshold (registered H5.2 says "same threshold")
        res["pqve_b2"][ds] = {"A": "PQVE-B2", "B": "PQVE", "tau_A": t_post, "tau_B": t_pre, **r,
                               "sensitivity_shared_threshold": {"tau": t_pre, "delta_MCC": shared["delta"]["MCC"],
                                                                "MCC_PQVE_B2": shared["A"]["MCC"], "MCC_PQVE": shared["B"]["MCC"]},
                               "verdict_MCC": verdict(r["delta"]["MCC"]["value"], lo, hi, H52_MARGIN),
                               f"H5.2 (upper CI of delta MCC < {H52_MARGIN})": bool(hi < H52_MARGIN)}

        # --- baselines: SUP-GATE (p_gate column), SUP-LR (seed 42), PQVE
        (ids_xv, X_v), (ids_xt, X_t) = U.x34(ds, "validation"), U.x34(ds, "test")
        if not (np.array_equal(ids_xv, ids_v) and np.array_equal(ids_xt, ids)):
            raise ValueError(f"{ds}: SRC-34 IDs differ from the frozen label table")
        p_gate_v, p_gate_t = X_v[:, U.P_GATE_COLUMN], X_t[:, U.P_GATE_COLUMN]
        base = {"SUP-GATE": (p_gate_v, p_gate_t, U.pq.threshold(y_v, p_gate_v)),
                "SUP-LR": (score(anchors, "score", "validation", ids_v, arm="SUP-LR", seed=42),
                           score(anchors, "score", "test", ids, arm="SUP-LR", seed=42), a_sum[ds]["arms"]["SUP-LR|42"]["tau"]),
                "PQVE": (score(pqve_scores, "PQVE", "validation", ids_v), pre, t_pre)}
        g_hat = np.where(valid, (b2 >= tau_b2).astype(int), 0)
        g_val = np.where(valid_v, (b2_v >= tau_b2).astype(int), 0)
        tie = np.array([int(hashlib.sha256(i.encode()).hexdigest()[:8], 16) for i in ids])
        data = {"y": y, "g": g_hat, "valid": valid, "tie": tie, "X_val": X_v, "X_test": X_t, "y_val": y_v, "g_val": g_val, "valid_val": valid_v}
        rate = float(g_hat[valid].mean())
        g_05 = np.where(valid, (b2 >= 0.5).astype(int), 0)     # sensitivity: B2 read at 0.5 as in the earlier Step 6 run
        rate_05 = float(g_05[valid].mean())
        res["repair_harm"][ds], res["routing"][ds] = {}, {}
        for name, (p_v, p_t, tau) in base.items():
            h = (p_t >= tau).astype(int)
            table = repair_harm(y, h, g_hat, valid)
            ref = reference_experts(y, h, rate, valid)
            rand = ref[f"RANDOM(rate={rate:.4f})"]["repair"]
            res["repair_harm"][ds][name] = {
                "classifier": {"tau": tau, "accuracy": float((h == y).mean()), "positive_rate": float(h.mean())},
                "expert": {"model": "B2", "tau": tau_b2, "positive_rate": rate, "accuracy": float((g_hat[valid] == y[valid]).mean())},
                "repair_harm": table, "oracle_ceiling": oracle_accuracy(y, h, g_hat, valid), "reference_experts": ref,
                "criterion_repair_le_random_q95": {"repairs": table["total"]["repair"], "random_q95": rand["q95"],
                                                   "holds": bool(table["total"]["repair"] <= rand["q95"])},
                "sensitivity_expert_at_0_5": {
                    "expert_positive_rate": rate_05, "repair_harm": repair_harm(y, h, g_05, valid)["total"],
                    "random_expert_repair": reference_experts(y, h, rate_05, valid)[f"RANDOM(rate={rate_05:.4f})"]["repair"]}}
            res["routing"][ds][name] = routing((p_v, p_t, tau), data, W)
        r = res["routing"][ds]["SUP-GATE"]
        c10 = [c for c in r["contrasts"] if c["q"] == 0.10 and c["metric"] == "balanced_accuracy"][0]
        m10 = [c for c in r["contrasts"] if c["q"] == 0.10 and c["metric"] == "mcc"][0]
        rand_ba, conf_ba, conf_mcc = c10["benefit_minus_random"], c10["benefit_minus_confidence"], m10["benefit_minus_confidence"]
        res["routing"][ds]["H5.3"] = {
            "baseline": "SUP-GATE", "budget": 0.10,
            "delta_BA_benefit_minus_random_at_10pct": rand_ba["value"], "ci95": rand_ba["ci95"],
            "delta_BA_benefit_minus_confidence": conf_ba, "delta_MCC_benefit_minus_confidence": conf_mcc,
            "criteria": {f"upper CI of delta BA(benefit - confidence) < {H53_CONF}": bool(conf_ba["ci95"][1] < H53_CONF),
                         f"upper CI of delta MCC(benefit - confidence) < {H53_CONF}": bool(conf_mcc["ci95"][1] < H53_CONF),
                         f"upper CI of delta BA(benefit - random) < {H53_BA}": bool(rand_ba["ci95"][1] < H53_BA),
                         "LLM repairs <= q95 of the random expert": res["repair_harm"][ds]["SUP-GATE"]["criterion_repair_le_random_q95"]["holds"]}}
        print(f"{ds}: done", flush=True)

    cost = {"B2": {"hardware": "Kaggle GPU run of the benchmark (llama.cpp, Q4_K_M); wall seconds per prompt from the records",
                   **b2_gpu_seconds()},
            "CPU": {"hardware": "this machine, CPU seconds of the process (all threads)",
                    "anchors": {ds: {"static_metrics_1000_cpu_seconds": a_sum[ds]["static_metrics_1000_cpu_seconds"],
                                     **{k: {x: v[x] for x in ("fit_cpu_seconds", "predict_1000_cpu_seconds")} for k, v in a_sum[ds]["arms"].items()}}
                                for ds in U.DATASETS},
                    "pqve_b2": {ds: {m: {x: p_sum[ds][m][x] for x in ("fit_cpu_seconds", "predict_1000_cpu_seconds")} for m in ("PQVE", "PQVE-B2")}
                                 for ds in U.DATASETS}},
            "note": "CodeT5 embeddings are cached and not recomputed; their cost is not included. SUP-METRIC and the 34 SRC-34 columns "
                    "need the static code metrics (static_metrics_1000_cpu_seconds)."}
    res["cost"] = cost
    meta = {"locks": {"anchors": lock_a["predictions_sha256"], "pqve_b2": lock_p["predictions_sha256"]},
            "bootstrap": {"draws": U.ev.DRAWS, "seed": U.ev.SEED, "unit": "commit (Devign) / file (ReVeal), paired"},
            "definition": "delta = M(A) - M(B); every model at its own validation-selected threshold, B2 at its locked threshold"}
    for name, body in res.items():
        (args.output_dir / f"{name}.json").write_text(json.dumps({"meta": meta, **({"results": body} if name != "cost" else body)},
                                                               indent=2, default=float) + "\n", encoding="utf-8")
    print(f"Wrote {', '.join(res)} to {args.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
