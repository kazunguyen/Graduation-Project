"""Collect every evaluation of one configuration into a single benchmark.json.

Run it after the comparison scripts (run_all.sh does so at the end):
    python evaluating/export_benchmark.py                          # every configuration under evaluating/results/
    python evaluating/export_benchmark.py --config pen1            # one configuration
    python evaluating/export_benchmark.py --results-dir DIR --output FILE

For each evaluation (one comparison script = one entry) the file keeps the full record: the two models,
the Devign / ReVeal sample sizes, groups, each model's own threshold, the AP / AUROC / MCC of both models, the deltas
with their 95% paired group-bootstrap CI, the bootstrap settings, the SHA-256 of the frozen predictions,
and, when the comparison was run with --report-docx, every value compared with the report's tables.
Default output: <results-dir>/benchmark.json.
"""
import argparse
import hashlib
import json
from pathlib import Path

from summarize import ORDER

RESULTS = Path(__file__).resolve().parent / "results"
REPORT_PART = {"model_comparison": "So sánh trên tập kiểm thử",
                  "ablation_rq2_rq4": "Phân tích bổ sung RQ2–RQ4"}
DATASETS = ("devign", "reveal")
METRICS = ("AP", "AUROC", "MCC")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(config_dir: Path) -> dict:
    evaluations, models, missing, shas, pqve_shas = [], {ds: {} for ds in DATASETS}, [], set(), set()
    bootstrap = None
    for section, names in ORDER.items():
        for name in names:
            path = config_dir / section / f"{name}.json"
            if not path.is_file():
                missing.append(f"{section}/{name}")
                continue
            o = json.loads(path.read_text(encoding="utf-8"))
            bootstrap = bootstrap or o["bootstrap"]
            shas.add(o["predictions_sha256"])
            pqve_shas.add(o["pqve_predictions_sha256"])
            for ds in DATASETS:
                models[ds].setdefault(o["A"], {k: o["datasets"][ds]["A"][k] for k in METRICS})
                models[ds].setdefault(o["B"], {k: o["datasets"][ds]["B"][k] for k in METRICS})
            entry = {"id": f"{section}/{name}", "section": section, "report_part": REPORT_PART[section],
                     "script": f"evaluating/{section}/{name}.py", "title": o["title"],
                     "A": o["A"], "B": o["B"], "definition": o["definition"],
                     "datasets": {ds: {"n": o["datasets"][ds]["n"], "groups": o["datasets"][ds]["groups"],
                                       "tau": o["datasets"][ds]["tau"],
                                       "valid_bootstrap_draws": o["datasets"][ds]["valid_bootstrap_draws"],
                                       "A_metrics": o["datasets"][ds]["A"], "B_metrics": o["datasets"][ds]["B"],
                                       "delta": o["datasets"][ds]["delta"]} for ds in DATASETS},
                     "result_file": path.relative_to(config_dir).as_posix(), "result_sha256": sha256(path)}
            rc = o.get("report_comparison")
            if rc:
                entry["report_comparison"] = {"docx": Path(rc["docx"].replace("\\", "/")).name, "compared": rc["compared"],
                                              "matching": rc["matching"], "all_match": rc["matching"] == rc["compared"],
                                              "rows": rc["rows"]}
            evaluations.append(entry)
    if len(shas) > 1 or len(pqve_shas) > 1:
        raise RuntimeError(f"{config_dir.name}: evaluations were run on different frozen predictions: {sorted(shas)}")
    compared = [e for e in evaluations if "report_comparison" in e]
    return {"schema": "lave_evaluation_benchmark_v1", "configuration": config_dir.name,
            "delta_definition": "delta_M(A, B) = M(A) - M(B) for M in AP, AUROC, MCC; MCC of each model at its own validation-selected threshold",
            "bootstrap": bootstrap, "step7_predictions_sha256": next(iter(shas), None),
            "pqve_predictions_sha256": next(iter(pqve_shas), None),
            "evaluations_count": len(evaluations), "missing": missing,
            "models": models, "evaluations": evaluations,
            "report_comparison_total": {"evaluations_compared": len(compared),
                                        "compared": sum(e["report_comparison"]["compared"] for e in compared),
                                        "matching": sum(e["report_comparison"]["matching"] for e in compared)} if compared else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", action="append", help="configuration folder under evaluating/results (repeatable); default: all")
    ap.add_argument("--results-dir", type=Path, help="a configuration folder anywhere (overrides --config)")
    ap.add_argument("--output", type=Path, help="output file (only with a single configuration)")
    args = ap.parse_args()
    if args.results_dir:
        dirs = [args.results_dir.resolve()]
    elif args.config:
        dirs = [RESULTS / c for c in args.config]
    else:
        dirs = sorted(p for p in RESULTS.iterdir() if p.is_dir())
    if args.output and len(dirs) != 1:
        ap.error("--output needs exactly one configuration")
    for d in dirs:
        out = export(d)
        if not out["evaluations_count"]:
            raise SystemExit(f"no evaluation results in {d}; run the comparison scripts first")
        target = args.output or d / "benchmark.json"
        target.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        note = f", missing: {', '.join(out['missing'])}" if out["missing"] else ""
        print(f"wrote {target} ({out['evaluations_count']} evaluations{note})")


if __name__ == "__main__":
    main()
