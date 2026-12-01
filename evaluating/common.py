"""Shared code for the one-comparison-per-file evaluation scripts in this folder.

Every script here compares two models A and B on the Devign and ReVeal test splits and reports
    delta_M(A, B) = M(A) - M(B)   for M in AP, AUROC, MCC
with a 95% CI from a paired group bootstrap (5,000 draws, seed 20261117, groups = commit / file),
as in the test-split comparison and the RQ2-RQ4 analysis of the Ext20 report. MCC of each model is taken at its own
validation-selected threshold: LAVE (P_post), its variants and PQVE (P_pre) use the MCC maximiser on their own
validation OOF probabilities (stored with the model / in the step 8 lock); B2 and B0 use the thresholds locked in
GRACE/benchmarking/thresholds.json. No model borrows another model's threshold.

Inputs are the label-free predictions frozen by LAVE step 7 (P_post, B2, B0), step 8 (one folder per RQ2/RQ3
variant) and PQVE step 7 (P_pre, with the MCC threshold from the PQVE weights). The predictions' SHA-256 is checked against the step lock before any test label is
read. With --report-docx the numbers are compared with the report's tables at the report's precision.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, matthews_corrcoef, roc_auc_score

REPO = Path(__file__).resolve().parents[1]
DATASETS = ("devign", "reveal")
METRICS = ("AP", "AUROC", "MCC")
DRAWS, SEED = 5000, 20261117
LABELS = REPO / "GRACE/output/frozen_inputs/inputs.parquet"
REGISTRY = REPO / "GRACE/benchmarking/thresholds.json"
SUP_DIR = REPO / "LAVE/output/sup_predictions"   # LAVE step 1: the 8 SUP columns; column 1 is SUP-LR
NUM = re.compile(r"[+\-−≈]?\d+,\d+")


@dataclass(frozen=True)
class Comparison:
    name: str                 # file/result name, e.g. "lave_vs_pqve"
    title: str                # human title
    a: tuple[str, str]        # (source, column) of model A; source: "step7", "step8" or "pqve"
    b: tuple[str, str]        # (source, column) of model B
    section: str = ""          # "model_comparison" or "ablation_rq2_rq4": which report table and which results sub-folder
    row: str | None = None    # row label of this comparison in that report table
    step8_dir: str | None = None    # default --step8-dir (repo-relative); default LAVE/output/rq23
    results_dir: str | None = None  # default --output-dir (repo-relative); default evaluating/results/pen1/<section>


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


# ------------------------------------------------------------------ statistics
def metrics(y, s, tau) -> dict:
    return {"AP": float(average_precision_score(y, s)), "AUROC": float(roc_auc_score(y, s)),
            "MCC": float(matthews_corrcoef(y, s >= tau))}


def group_draws(groups, draws, seed):
    unique, inverse = np.unique(groups, return_inverse=True)
    rng = np.random.default_rng(seed)
    return np.asarray([np.bincount(rng.integers(0, len(unique), len(unique)), minlength=len(unique))[inverse]
                       for _ in range(draws)], dtype=np.int32)


def paired_delta(y, g, sa, sb, tau_a, tau_b) -> dict:
    point_a, point_b = metrics(y, sa, tau_a), metrics(y, sb, tau_b)
    boot = {k: [] for k in METRICS}
    for w in group_draws(g, DRAWS, SEED):
        ix = np.repeat(np.arange(len(w)), w)
        if len(ix) == 0 or np.unique(y[ix]).size < 2:
            continue
        ma, mb = metrics(y[ix], sa[ix], tau_a), metrics(y[ix], sb[ix], tau_b)
        for k in METRICS:
            boot[k].append(ma[k] - mb[k])
    return {"A": point_a, "B": point_b, "valid_bootstrap_draws": len(boot["AP"]),
            "delta": {k: {"value": point_a[k] - point_b[k],
                          "ci95": np.percentile(boot[k], [2.5, 97.5]).tolist()} for k in METRICS}}


# ------------------------------------------------------------------ report (docx) tables
def num(token: str) -> float:
    token = token.replace("≈", "").replace("−", "-").replace(",", ".").replace("+", "")
    return float(token)


def decimals(token: str) -> int:
    return len(token.split(",")[1])


def docx_tables(path: Path):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    for tbl in root.iter(f"{{{ns['w']}}}tbl"):
        yield [["".join(t.text or "" for t in tc.iter(f"{{{ns['w']}}}t")).strip() for tc in tr.findall("w:tc", ns)]
               for tr in tbl.findall("w:tr", ns)]


def report_tables(path: Path) -> dict:
    """metrics[(ds, model)] -> {AP, AUROC, MCC}; model_comparison[(ds, 'A − B')] and ablation_rq2_rq4[(ds, label)] -> {metric: (delta, lo, hi, dec)}."""
    out = {"metrics": {}, "model_comparison": {}, "ablation_rq2_rq4": {}}

    def triple(cells):
        res = {}
        for k, c in zip(METRICS, cells):
            toks = NUM.findall(c)
            res[k] = (num(toks[0]), num(toks[1]), num(toks[2]), decimals(toks[0]))
        return res

    for rows in docx_tables(path):
        head = rows[0] if rows else []
        if head == ["Tập", "Mô hình", "AP", "AUROC", "MCC"] and not out["metrics"]:
            for r in rows[1:]:
                out["metrics"][(r[0].lower(), r[1])] = {k: (num(c), decimals(c)) for k, c in zip(METRICS, r[2:5])}
        elif head[:2] == ["Tập", "So sánh"] and not out["model_comparison"]:
            for r in rows[1:]:
                out["model_comparison"][(r[0].lower(), re.sub(r"\s+", " ", r[1]))] = triple(r[2:5])
        elif head[:2] == ["RQ / tập", "Mô hình B trong Δ(A,B)"] and not out["ablation_rq2_rq4"]:
            for r in rows[1:]:
                out["ablation_rq2_rq4"][(r[0].split("·")[1].strip().lower(), r[1])] = triple(r[2:5])
    return out


def compare_with_report(spec: Comparison, results: dict, tables: dict) -> list[dict]:
    rows = []

    def add(item, exp, got, dec):
        rows.append({"item": item, "report": exp, "computed": round(got, dec), "decimals": dec,
                     "match": round(got, dec) == round(exp, dec)})

    for ds in DATASETS:
        r = results[ds]
        for side, label in (("A", spec.a[1]), ("B", spec.b[1])):
            model = {"P_post": "P_post", "P_pre": "P_pre", "B2": "B2", "B0": "B0"}.get(label)
            if model and (ds, model) in tables["metrics"]:
                for k in METRICS:
                    exp, dec = tables["metrics"][(ds, model)][k]
                    add(f"{ds} {model} {k}", exp, r[side][k], dec)
        if spec.row and (ds, spec.row) in tables[spec.section]:
            for k in METRICS:
                d, lo, hi, dec = tables[spec.section][(ds, spec.row)][k]
                add(f"{ds} [{spec.section}] {k} delta", d, r["delta"][k]["value"], dec)
                add(f"{ds} [{spec.section}] {k} CI low", lo, r["delta"][k]["ci95"][0], dec)
                add(f"{ds} [{spec.section}] {k} CI high", hi, r["delta"][k]["ci95"][1], dec)
    return rows


# ------------------------------------------------------------------ SUP-LR (column 1 of the LAVE SUP columns)
def _threshold(y, p) -> float:
    """MCC-maximising threshold on 0.01..0.99 (ties: closest to 0.5, then the smaller), as in PQVE and LAVE."""
    ts = np.round(np.arange(0.01, 1, 0.01), 2)
    return float(max(ts, key=lambda t: (matthews_corrcoef(y, p >= t), -abs(t - 0.5), -t)))


def load_sup_lr(labels: Path):
    """SUP-LR test scores and its own threshold. SUP-LR is the logistic regression on frozen CodeT5 embeddings,
    fitted on the donor bank: column 1 (logit_semantic_lr) of LAVE step 1. The threshold is chosen on validation."""
    frames, taus = [], {}
    for ds in DATASETS:
        d = SUP_DIR / ds
        manifest = json.loads((d / "step1_manifest.json").read_text(encoding="utf-8"))["splits"]
        for split in ("validation", "test"):
            if sha256(d / f"sup_{split}.npz") != manifest[split]["sha256"]:
                raise RuntimeError(f"{ds}: sup_{split}.npz changed since LAVE step 1; refusing to read test labels")
        with np.load(d / "sup_validation.npz", allow_pickle=False) as z:
            ids_v, x_v, names = z["ids"].astype(str), z["X"][:, 0].astype(np.float64), z["feature_names"].astype(str)
        if names[0] != "logit_semantic_lr":
            raise ValueError(f"{ds}: first SUP column is {names[0]}, expected logit_semantic_lr")
        truth = pd.read_parquet(labels, columns=["id", "dataset", "split", "target_label"],
                                filters=[("split", "==", "validation"), ("dataset", "==", ds)]).set_index("id")
        taus[ds] = _threshold(truth.loc[ids_v, "target_label"].to_numpy(int), 1.0 / (1.0 + np.exp(-x_v)))
        with np.load(d / "sup_test.npz", allow_pickle=False) as z:
            ids_t, x_t = z["ids"].astype(str), z["X"][:, 0].astype(np.float64)
        frames.append(pd.DataFrame({"dataset": ds, "id": ids_t, "SUP_LR": 1.0 / (1.0 + np.exp(-x_t))}))
    return pd.concat(frames, ignore_index=True), taus


# ------------------------------------------------------------------ run one comparison
def load_scores(spec: Comparison, step7: Path, step8: Path | None, pqve: Path, pqve_weights: Path, labels: Path = LABELS):
    """Predictions of A and B per dataset, plus tau, after checking the frozen-prediction hashes."""
    lock7 = json.loads((step7 / "score_lock.json").read_text(encoding="utf-8"))
    p7 = step7 / "frozen_test_predictions.csv"
    if sha256(p7) != lock7["predictions_sha256"]:
        raise RuntimeError("LAVE step 7 predictions changed since they were frozen; refusing to read test labels")
    frames = {"step7": pd.read_csv(p7, dtype={"id": str})}

    lock_pqve = json.loads((pqve / "score_lock.json").read_text(encoding="utf-8"))
    p_pqve = pqve / "frozen_test_predictions.csv"
    if sha256(p_pqve) != lock_pqve["predictions_sha256"] or sha256(pqve_weights) != lock_pqve["weights_sha256"]:
        raise RuntimeError("PQVE predictions or weights changed since they were frozen; refusing to read test labels")
    frames["pqve"] = pd.read_csv(p_pqve, dtype={"id": str})
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))["thresholds"]
    lave_weights = REPO / lock7["weights"]
    if sha256(lave_weights) != lock7["weights_sha256"]:
        raise RuntimeError("LAVE weights changed since step 7; refusing to read test labels")
    taus = {}   # (source, column) -> {dataset: own threshold}
    with np.load(pqve_weights, allow_pickle=False) as w:
        taus[("pqve", "P_pre")] = {ds: float(w[f"{ds}_threshold"]) for ds in DATASETS}
    with np.load(lave_weights, allow_pickle=False) as w:
        taus[("step7", "P_post")] = {ds: float(w[f"{ds}_threshold"]) for ds in DATASETS}
    for column in ("B2", "B0"):
        taus[("step7", column)] = {ds: float(registry[f"{ds}|{column}|42"]["tau"]) for ds in DATASETS}

    for source, column in (spec.a, spec.b):
        if source != "step8" or f"step8:{column}" in frames:
            continue
        if step8 is None:
            raise ValueError("this comparison needs --step8-dir")
        lock8 = json.loads((step8 / column / "score_lock.json").read_text(encoding="utf-8"))
        p8 = step8 / column / "frozen_predictions.csv"
        if sha256(p8) != lock8["predictions_sha256"] or lock8.get("step7_predictions_sha256") != lock7["predictions_sha256"]:
            raise RuntimeError(f"step 8 predictions of {column} or their link to step 7 changed; refusing to read test labels")
        frames[f"step8:{column}"] = pd.read_csv(p8, dtype={"id": str})
        taus[("step8", column)] = {ds: float(lock8["datasets"][ds].get("variant", lock8["datasets"][ds])["threshold_MCC_from_OOF"])
                                   for ds in DATASETS}
    if "sup" in (spec.a[0], spec.b[0]):
        frames["sup"], taus[("sup", "SUP_LR")] = load_sup_lr(labels)
    return frames, taus, lock7, lock_pqve


def run(spec: Comparison) -> int:
    ap = argparse.ArgumentParser(description=f"{spec.title}: delta AP, AUROC, MCC with paired group-bootstrap CI")
    ap.add_argument("--step7-dir", type=Path, default=REPO / "LAVE/output/test", help="LAVE step 7 output")
    ap.add_argument("--pqve-dir", type=Path, default=REPO / "PQVE/output/test", help="PQVE step 7 output (P_pre)")
    ap.add_argument("--pqve-weights", type=Path, default=REPO / "PQVE/output/model/pqve_weights.npz", help="PQVE step 6 weights (MCC threshold)")
    ap.add_argument("--step8-dir", type=Path, default=REPO / (spec.step8_dir or "LAVE/output/rq23"), help="folder with one sub-folder per variant (LAVE step 8)")
    ap.add_argument("--labels", type=Path, default=LABELS, help="frozen inputs.parquet (test labels and groups)")
    ap.add_argument("--report-docx", type=Path, help="optional report .docx whose tables are compared")
    ap.add_argument("--output-dir", type=Path, default=REPO / spec.results_dir if spec.results_dir else Path(__file__).resolve().parent / "results" / "pen1" / spec.section)
    args = ap.parse_args()

    frames, taus, lock7, lock_pqve = load_scores(spec, args.step7_dir.resolve(), args.step8_dir.resolve(),
                                                 args.pqve_dir.resolve(), args.pqve_weights.resolve(), args.labels.resolve())
    results = {}
    for ds in DATASETS:
        truth = pd.read_parquet(args.labels, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        z = truth[["id", "target_label", "group_id"]]
        cols = {}
        for tag, (source, col) in (("A", spec.a), ("B", spec.b)):
            f = frames[source if source in ("step7", "pqve", "sup") else f"step8:{col}"]
            f = f[f.dataset == ds][["id", col]].rename(columns={col: tag})
            z = z.merge(f, on="id", validate="one_to_one")
        z = z.sort_values("id")
        if len(z) != len(truth):
            raise ValueError(f"{ds}: test truth/prediction ID mismatch")
        y, g = z.target_label.to_numpy(np.int8), z.group_id.astype(str).to_numpy()
        tau_a, tau_b = taus[spec.a][ds], taus[spec.b][ds]
        res = paired_delta(y, g, z.A.to_numpy(float), z.B.to_numpy(float), tau_a, tau_b)
        res.update({"n": int(len(y)), "groups": int(len(set(g))), "tau": {"A": tau_a, "B": tau_b}})
        results[ds] = res
        print(f"{ds}: n={len(y)}  " + "  ".join(
            f"d{k} {res['delta'][k]['value']:+.4f} [{res['delta'][k]['ci95'][0]:+.4f}, {res['delta'][k]['ci95'][1]:+.4f}]"
            for k in METRICS), flush=True)

    out = {"comparison": spec.name, "title": spec.title, "A": spec.a[1], "B": spec.b[1],
           "definition": "delta = M(A) - M(B); MCC of each model at its own validation-selected threshold",
           "bootstrap": {"draws": DRAWS, "seed": SEED, "unit": "commit (Devign) / file (ReVeal), paired"},
           "step7_dir": str(args.step7_dir), "predictions_sha256": lock7["predictions_sha256"],
           "pqve_predictions_sha256": lock_pqve["predictions_sha256"], "datasets": results}
    exit_code = 0
    if args.report_docx:
        rows = compare_with_report(spec, results, report_tables(args.report_docx.resolve()))
        out["report_comparison"] = {"docx": str(args.report_docx), "compared": len(rows),
                                    "matching": sum(r["match"] for r in rows), "rows": rows}
        print(f"report: {out['report_comparison']['matching']}/{len(rows)} values match at the report's precision")
        exit_code = 0 if all(r["match"] for r in rows) else 1
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / f"{spec.name}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return exit_code
