"""Collect the per-comparison JSON files of one configuration into summary.md (+ summary.json) per report section.

    python evaluating/summarize.py --results-dir evaluating/results/pen1
writes results/pen1/model_comparison/summary.md and results/pen1/ablation_rq2_rq4/summary.md (+ .json).
"""
import argparse
import json
from pathlib import Path

ORDER = {
    "model_comparison": ["lave_vs_pqve", "lave_vs_b2", "lave_vs_b0", "pqve_vs_b2", "pqve_vs_b0", "b2_vs_b0", "sup_lr_vs_b2", "lave_vs_sup_lr"],
    "ablation_rq2_rq4": ["rq2_lave_vs_no_b2_flip", "rq2_lave_vs_no_b2_nolabel", "rq2_lave_vs_no_b2_rand",
                 "rq3_lave_vs_b2_nocpg", "rq4_lave_vs_pqve"],
}
TITLE = {"model_comparison": "model comparison on the test split",
         "ablation_rq2_rq4": "RQ2-RQ4 additional analysis (components removed from LAVE)"}
METRICS = ("AP", "AUROC", "MCC")
NL = chr(10)


def fmt(d):
    lo, hi = d["ci95"]
    return f"{d['value']:+.4f} [{lo:+.4f}; {hi:+.4f}]"


def summarize(d: Path, section: str, config: str):
    data = {n: json.loads((d / f"{n}.json").read_text(encoding="utf-8")) for n in ORDER[section] if (d / f"{n}.json").is_file()}
    if not data:
        return 0
    lines = [f"# Evaluation summary: report {TITLE[section]} ({config})", "",
             "delta = M(A) - M(B); 95% CI from a paired group bootstrap (5,000 draws, seed 20261117); MCC of each model at its own threshold.", "",
             "## Model metrics on the test split (AP / AUROC / MCC)", "", "| Dataset | Model | AP | AUROC | MCC |", "|---|---|---|---|---|"]
    models = {}
    for o in data.values():
        for ds, r in o["datasets"].items():
            models.setdefault((ds, o["A"]), r["A"])
            models.setdefault((ds, o["B"]), r["B"])
    for (ds, m), v in sorted(models.items()):
        lines.append(f"| {ds} | {m} | {v['AP']:.5f} | {v['AUROC']:.5f} | {v['MCC']:.5f} |")
    lines += ["", "## Comparisons", "", "| Comparison (A - B) | Dataset | dAP [95% CI] | dAUROC [95% CI] | dMCC [95% CI] | Report match |", "|---|---|---|---|---|---|"]
    for n, o in data.items():
        rc = o.get("report_comparison")
        match = f"{rc['matching']}/{rc['compared']}" if rc else "-"
        for ds, r in o["datasets"].items():
            lines.append(f"| {o['title']} | {ds} | " + " | ".join(fmt(r["delta"][k]) for k in METRICS) + f" | {match} |")
    (d / "summary.md").write_text(NL.join(lines) + NL, encoding="utf-8")
    (d / "summary.json").write_text(json.dumps({n: {ds: r["delta"] for ds, r in o["datasets"].items()}
                                                for n, o in data.items()}, indent=2) + NL, encoding="utf-8")
    print(f"wrote {d / 'summary.md'} ({len(data)} comparisons)")
    return len(data)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results-dir", type=Path, required=True, help="configuration folder, e.g. evaluating/results/pen1")
    args = ap.parse_args()
    root = args.results_dir.resolve()
    for section in ORDER:
        if (root / section).is_dir():
            summarize(root / section, section, root.name)


if __name__ == "__main__":
    main()
