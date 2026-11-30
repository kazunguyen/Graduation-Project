"""Step 7: score the test split with the trained LAVE, evaluate, and compare with the Ext20 report.

Two phases, in the order the report's protocol requires:

  1. Label-free scoring. PQVE (P_pre: StandardScaler + L2 logistic regression on the 34 SRC-34
     columns, C by pooled grouped 3-fold OOF AP, MCC threshold from the OOF predictions) is fitted on the
     validation split; LAVE (P_post) is the weights file from step 6; B2 and B0 test scores come from
     the benchmark JSON. The predictions are written to a CSV and hashed.
  2. After the hash is re-checked, test labels and groups are read, and AP / AUROC / MCC (threshold =
     the validation-locked PQVE threshold for every model) plus paired group-bootstrap deltas
     (5,000 draws, seed 20261117, 95% percentile CI) are computed.

The numbers are then compared with the tables of the Word report (Section 6): the four-model metric
table and the six-pair delta table. A value "matches" when it equals the report's value at the
report's precision (5 decimals). The exit status is 0 only if every compared value matches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, matthews_corrcoef, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step6_train_lave as s6  # noqa: E402  (shared loader/constants)

DATASETS = ("devign", "reveal")
MODELS = ("P_pre", "P_post", "B2", "B0")
PAIRS = (("P_post", "P_pre"), ("P_post", "B2"), ("P_post", "B0"), ("P_pre", "B2"), ("P_pre", "B0"), ("B2", "B0"))
METRICS = ("AP", "AUROC", "MCC")
BOOT_DRAWS, BOOT_SEED = 5000, 20261117


def sha256(path: Path) -> str:
    return s6.sha256(path)


# ------------------------------------------------------------------ phase 1: label-free scoring
def threshold(y, p):
    ts = np.arange(0.01, 1, 0.01)
    return float(max(ts, key=lambda t: (matthews_corrcoef(y, p >= t), -abs(t - 0.5), -t)))


def fit_pqve(X, y, groups, seed):
    """P_pre: grouped-OOF C (ties to smaller C), OOF MCC threshold, final fit on all validation rows."""
    def est(c):
        return make_pipeline(StandardScaler(), LogisticRegression(C=float(c), solver="lbfgs", max_iter=3000, penalty="l2"))
    folds = list(StratifiedGroupKFold(3, shuffle=True, random_state=int(seed)).split(np.zeros(len(y)), y, groups))
    oof = {c: np.full(len(y), np.nan) for c in s6.CS}
    for tr, va in folds:
        for c in s6.CS:
            oof[c][va] = est(c).fit(X[tr], y[tr]).predict_proba(X[va])[:, 1]
    ap = {c: float(average_precision_score(y, oof[c])) for c in s6.CS}
    chosen = max(s6.CS, key=lambda c: (ap[c], -c))
    return {"C": chosen, "tau": threshold(y, oof[chosen]), "model": est(chosen).fit(X, y), "AP_by_C": ap}


def lave_scores(weights, ds, X):
    h = (X[:, :s6.BASE_W] - weights[f"{ds}_h3_mean"]) / weights[f"{ds}_h3_scale"]
    f = (X[:, s6.BASE_W:s6.BASE_W + s6.FAMILY_W] - weights[f"{ds}_family_mean"]) / weights[f"{ds}_family_scale"]
    s = (X[:, s6.BASE_W + s6.FAMILY_W:] - weights[f"{ds}_signal_mean"]) / weights[f"{ds}_signal_scale"]
    inter = (np.einsum("ni,nj->nij", h, s).reshape(len(X), s6.INTER_W) - weights[f"{ds}_interaction_mean"]) \
        / weights[f"{ds}_interaction_scale"]
    z = np.column_stack([h, f, s, inter])
    eta = weights[f"{ds}_intercept"][0] + z @ weights[f"{ds}_coef"]
    return 1.0 / (1.0 + np.exp(-eta))


def benchmark_scores(bench, arm, ds, ids):
    entries = [e for e in bench["arms"][arm] if e["dataset"] == ds and e["split"] == "test" and int(e["seed"]) == 42]
    if len(entries) != 1:
        raise ValueError(f"expected one benchmark entry for {arm}/{ds}/test/42")
    table = {str(r["id"]): float(r["score"]) for r in entries[0]["predictions"]}
    if set(table) != set(ids):
        raise ValueError(f"{arm}/{ds}: benchmark IDs differ from the test matrix IDs")
    return np.array([table[i] for i in ids])


def score_phase(args, out: Path):
    bench = json.loads(args.benchmark_results.read_text(encoding="utf-8"))
    weights = np.load(args.weights, allow_pickle=False)
    frames, locks = [], {}
    for ds in DATASETS:
        ids_v, Xv, _, yv, gv, _ = s6.load_validation(args.matrix_dir, args.labels, ds)
        pre = fit_pqve(Xv[:, :s6.BASE_W], yv, gv, args.cv_seed)
        path = args.matrix_dir / f"{ds}_test_lave_raw47.npz"
        with np.load(path, allow_pickle=False) as z:
            ids, X = z["ids"].astype(str), np.asarray(z["X"], np.float64)
        order = np.argsort(ids, kind="stable")
        ids, X = ids[order], X[order]
        frames.append(pd.DataFrame({
            "dataset": ds, "id": ids,
            "P_pre": pre["model"].predict_proba(X[:, :s6.BASE_W])[:, 1],
            "P_post": lave_scores(weights, ds, X),
            "B2": benchmark_scores(bench, "B2", ds, ids), "B0": benchmark_scores(bench, "B0", ds, ids)}))
        locks[ds] = {"P_pre_C": pre["C"], "P_pre_tau": pre["tau"], "P_pre_AP_by_C": {str(k): v for k, v in pre["AP_by_C"].items()},
                     "P_post_C": float(weights[f"{ds}_C"]), "test_matrix_sha256": sha256(path)}
        print(f"{ds}: P_pre C={pre['C']} tau={pre['tau']:.2f}; P_post C={locks[ds]['P_post_C']}", flush=True)
    pred = pd.concat(frames, ignore_index=True)
    if {"label", "target_label", "group_id"} & set(pred.columns):
        raise AssertionError("labels entered the frozen predictions")
    pred_path = out / "frozen_test_predictions.csv"
    pred.to_csv(pred_path, index=False, float_format="%.17g")
    lock = {"phase": "scored_without_test_labels", "predictions_sha256": sha256(pred_path),
            "weights": s6.rel(args.weights), "weights_sha256": sha256(args.weights), "datasets": locks}
    (out / "score_lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    return pred_path, lock


# ------------------------------------------------------------------ phase 2: evaluation
def metrics(y, s, tau):
    return {"AP": float(average_precision_score(y, s)), "AUROC": float(roc_auc_score(y, s)),
            "MCC": float(matthews_corrcoef(y, s >= tau))}


def group_draws(g, B, seed):
    unique, inv = np.unique(g, return_inverse=True)
    rng = np.random.default_rng(seed)
    return np.asarray([np.bincount(rng.integers(0, len(unique), len(unique)), minlength=len(unique))[inv]
                       for _ in range(B)], dtype=np.int32)


def evaluate_phase(args, pred_path: Path, lock: dict):
    if sha256(pred_path) != lock["predictions_sha256"]:
        raise RuntimeError("prediction hash changed; refusing to read test labels")
    pred = pd.read_csv(pred_path, dtype={"id": str})
    results = {}
    for ds in DATASETS:
        truth = pd.read_parquet(args.labels, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        z = truth.merge(pred[pred.dataset == ds], on=["dataset", "id"], validate="one_to_one").sort_values("id")
        if len(z) != len(truth):
            raise ValueError(f"{ds}: test truth/prediction ID mismatch")
        y, g = z.target_label.to_numpy(np.int8), z.group_id.astype(str).to_numpy()
        tau = lock["datasets"][ds]["P_pre_tau"]
        scores = {m: z[m].to_numpy(float) for m in MODELS}
        point = {m: metrics(y, scores[m], tau) for m in MODELS}
        deltas = {f"{a}-{b}": {k: [] for k in METRICS} for a, b in PAIRS}
        valid = 0
        for w in group_draws(g, BOOT_DRAWS, BOOT_SEED):
            ix = np.repeat(np.arange(len(w)), w)
            if len(ix) == 0 or np.unique(y[ix]).size < 2:
                continue
            valid += 1
            draw = {m: metrics(y[ix], scores[m][ix], tau) for m in MODELS}
            for a, b in PAIRS:
                for k in METRICS:
                    deltas[f"{a}-{b}"][k].append(draw[a][k] - draw[b][k])
        pair_out = {}
        for a, b in PAIRS:
            pair_out[f"{a}-{b}"] = {k: {"delta": point[a][k] - point[b][k],
                                        "ci95": np.percentile(deltas[f"{a}-{b}"][k], [2.5, 97.5]).tolist()}
                                    for k in METRICS}
        results[ds] = {"n": int(len(y)), "groups": int(len(set(g))), "tau": tau, "metrics": point,
                       "deltas": pair_out, "valid_bootstrap_draws": valid}
        print(f"{ds}: evaluated n={len(y)}", flush=True)
    return results


# ------------------------------------------------------------------ report (docx) tables
NUM = re.compile(r"[+\-−]?\d+,\d+")


def num(text: str) -> float:
    return float(text.replace("−", "-").replace(",", ".").replace("+", ""))


def docx_tables(path: Path):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    for tbl in root.iter(f"{{{ns['w']}}}tbl"):
        rows = []
        for tr in tbl.findall("w:tr", ns):
            rows.append(["".join(t.text or "" for t in tc.iter(f"{{{ns['w']}}}t")).strip() for tc in tr.findall("w:tc", ns)])
        yield rows


def report_values(path: Path):
    """Section 5-6 tables of the report: locked C/threshold, four-model metrics, six-pair deltas."""
    locks_exp, metrics_exp, deltas_exp = {}, {}, {}
    seen = set()
    for rows in docx_tables(path):
        head = rows[0] if rows else []
        if head[:4] == ["Tập", "C_pre cuối", "C_post cuối", "Ngưỡng MCC"] and "locks" not in seen:
            seen.add("locks")
            for r in rows[1:]:
                locks_exp[r[0].lower()] = {"P_pre_C": num(r[1]), "P_post_C": num(r[2]), "tau": num(r[3])}
        elif head == ["Tập", "Mô hình", "AP", "AUROC", "MCC"] and "metrics" not in seen:
            seen.add("metrics")
            for r in rows[1:]:
                for k, c in zip(METRICS, r[2:]):
                    metrics_exp[(r[0].lower(), r[1], k)] = num(c)
        elif head[:2] == ["Tập", "So sánh"] and "deltas" not in seen:
            seen.add("deltas")
            for r in rows[1:]:
                a, b = [t.strip() for t in r[1].split("−")]
                for k, c in zip(METRICS, r[2:]):
                    d, lo, hi = (num(x) for x in NUM.findall(c))
                    deltas_exp[(r[0].lower(), f"{a}-{b}", k)] = (d, lo, hi)
    return locks_exp, metrics_exp, deltas_exp


def compare(results, lock, locks_exp, metrics_exp, deltas_exp):
    rows = []

    def add(item, exp, got):
        rows.append({"item": item, "report": exp, "computed": round(got, 5), "diff": round(got - exp, 5),
                     "match": round(got, 5) == round(exp, 5)})

    for ds, exp in sorted(locks_exp.items()):
        add(f"{ds} C_pre", exp["P_pre_C"], lock["datasets"][ds]["P_pre_C"])
        add(f"{ds} C_post", exp["P_post_C"], lock["datasets"][ds]["P_post_C"])
        add(f"{ds} MCC threshold", exp["tau"], lock["datasets"][ds]["P_pre_tau"])
    for (ds, model, k), exp in sorted(metrics_exp.items()):
        add(f"{ds} {model} {k}", exp, results[ds]["metrics"][model][k])
    for (ds, pair, k), (d, lo, hi) in sorted(deltas_exp.items()):
        got = results[ds]["deltas"][pair][k]
        add(f"{ds} {pair} {k} delta", d, got["delta"])
        add(f"{ds} {pair} {k} CI low", lo, got["ci95"][0])
        add(f"{ds} {pair} {k} CI high", hi, got["ci95"][1])
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--weights", type=Path, required=True, help="step 6 lave_weights.npz")
    ap.add_argument("--matrix-dir", type=Path, required=True, help="step 4 output")
    ap.add_argument("--benchmark-results", type=Path, required=True)
    ap.add_argument("--labels", type=Path, required=True, help="frozen inputs.parquet")
    ap.add_argument("--report-docx", type=Path,
                    help="optional: Ext20 report .docx whose Section 5-6 tables are compared with the computed values")
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    ap.add_argument("--cv-seed", type=int, default=s6.CV_SEED)
    args = ap.parse_args()
    for name in ("weights", "matrix_dir", "benchmark_results", "labels", "report_docx", "output_dir"):
        if getattr(args, name) is not None:
            setattr(args, name, getattr(args, name).resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if any(args.output_dir.iterdir()):
        raise FileExistsError(f"output directory must be empty: {args.output_dir}")

    pred_path, lock = score_phase(args, args.output_dir)
    results = evaluate_phase(args, pred_path, lock)
    (args.output_dir / "test_metrics.json").write_text(json.dumps({"lock": lock, "results": results}, indent=2) + "\n", encoding="utf-8")
    if args.report_docx is None:
        print(f"Wrote {args.output_dir / 'test_metrics.json'} (no --report-docx given, report comparison skipped)")
        return 0
    locks_exp, metrics_exp, deltas_exp = report_values(args.report_docx)
    if len(locks_exp) != 2 or len(metrics_exp) != 24 or len(deltas_exp) != 36:
        raise ValueError(f"could not read the report tables (locks {len(locks_exp)}/2, metrics "
                         f"{len(metrics_exp)}/24, deltas {len(deltas_exp)}/36)")
    rows = compare(results, lock, locks_exp, metrics_exp, deltas_exp)
    n_match = sum(r["match"] for r in rows)
    (args.output_dir / "report_comparison.json").write_text(json.dumps(
        {"report_docx": args.report_docx.name, "report_docx_sha256": sha256(args.report_docx), "compared": len(rows), "matching_at_5_decimals": n_match, "rows": rows},
        indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("\nLocked values and model metrics, computed vs report (Sections 5-6):")
    for r in rows:
        if " delta" in r["item"] or " CI " in r["item"]:
            continue
        print(f"  {r['item']:<24} report {r['report']:.5f}  computed {r['computed']:.5f}  diff {r['diff']:+.5f}  "
              f"{'OK' if r['match'] else 'DIFF'}")
    worst = max(rows, key=lambda r: abs(r["diff"]))
    print(f"\n{n_match}/{len(rows)} values match the report at 5 decimals; largest |diff| = {abs(worst['diff']):.5f} ({worst['item']})")
    return 0 if n_match == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
