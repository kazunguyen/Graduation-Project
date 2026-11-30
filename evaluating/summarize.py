"""Collect the per-comparison JSON files of one results folder into summary.md (+ summary.json).

    python evaluating/summarize.py --results-dir evaluating/results/pen1
"""
import argparse
import json
from pathlib import Path

ORDER = ["lave_vs_pqve", "lave_vs_b2", "lave_vs_b0", "pqve_vs_b2", "pqve_vs_b0", "b2_vs_b0",
         "rq2_lave_vs_no_b2_flip", "rq2_lave_vs_no_b2_nolabel", "rq2_lave_vs_no_b2_rand", "rq3_lave_vs_b2_nocpg"]
METRICS = ("AP", "AUROC", "MCC")
NL = chr(10)


def fmt(d):
    lo, hi = d["ci95"]
    return f"{d['value']:+.4f} [{lo:+.4f}; {hi:+.4f}]"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results-dir", type=Path, required=True)
    args = ap.parse_args()
    d = args.results_dir.resolve()
    data = {n: json.loads((d / f"{n}.json").read_text(encoding="utf-8")) for n in ORDER if (d / f"{n}.json").is_file()}
    lines = [f"# Evaluation summary ({d.name})", "",
             "delta = M(A) - M(B); 95% CI from a paired group bootstrap (5,000 draws, seed 20261117); MCC at the PQVE threshold.", "",
             "## Model metrics on the test split (AP / AUROC / MCC)", "", "| Dataset | Model | AP | AUROC | MCC |", "|---|---|---|---|---|"]
    models = {}
    for n in ("lave_vs_pqve", "lave_vs_b2", "pqve_vs_b0"):
        if n in data:
            for ds, r in data[n]["datasets"].items():
                models.setdefault((ds, data[n]["A"]), r["A"])
                models.setdefault((ds, data[n]["B"]), r["B"])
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


if __name__ == "__main__":
    main()
