"""Collect the LAVE_Ablations evaluations of one configuration into a single benchmark.json.

    python LAVE_Ablations/export_benchmark.py                # every configuration under LAVE_Ablations/results/
    python LAVE_Ablations/export_benchmark.py --config pen1

Each entry keeps the two models, the Devign / ReVeal sample sizes, groups, each model's own threshold, the AP / AUROC / MCC
of both models and the deltas with their 95% paired group-bootstrap CI. Default output:
LAVE_Ablations/results/<config>/benchmark.json.
"""
import argparse
import hashlib
import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
ORDER = ["lave_vs_no_interactions", "no_interactions_vs_pqve"]
DATASETS = ("devign", "reveal")


def export(config_dir: Path) -> dict:
    evaluations, models, shas, pqve_shas, bootstrap = [], {ds: {} for ds in DATASETS}, set(), set(), None
    for name in ORDER:
        path = config_dir / f"{name}.json"
        if not path.is_file():
            continue
        o = json.loads(path.read_text(encoding="utf-8"))
        bootstrap = bootstrap or o["bootstrap"]
        shas.add(o["predictions_sha256"])
        pqve_shas.add(o["pqve_predictions_sha256"])
        for ds in DATASETS:
            models[ds].setdefault(o["A"], o["datasets"][ds]["A"])
            models[ds].setdefault(o["B"], o["datasets"][ds]["B"])
        evaluations.append({"id": name, "script": f"LAVE_Ablations/evaluate_{name}.py", "title": o["title"],
                            "A": o["A"], "B": o["B"], "definition": o["definition"],
                            "datasets": {ds: {"n": o["datasets"][ds]["n"], "groups": o["datasets"][ds]["groups"],
                                              "tau": o["datasets"][ds]["tau"],
                                              "valid_bootstrap_draws": o["datasets"][ds]["valid_bootstrap_draws"],
                                              "A_metrics": o["datasets"][ds]["A"], "B_metrics": o["datasets"][ds]["B"],
                                              "delta": o["datasets"][ds]["delta"]} for ds in DATASETS},
                            "result_file": path.name, "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    if len(shas) > 1 or len(pqve_shas) > 1:
        raise RuntimeError(f"{config_dir.name}: evaluations were run on different frozen predictions")
    return {"schema": "lave_ablations_benchmark_v1", "configuration": config_dir.name,
            "delta_definition": "delta_M(A, B) = M(A) - M(B) for M in AP, AUROC, MCC; MCC of each model at its own validation-selected threshold",
            "bootstrap": bootstrap, "step7_predictions_sha256": next(iter(shas), None),
            "pqve_predictions_sha256": next(iter(pqve_shas), None),
            "evaluations_count": len(evaluations), "models": models, "evaluations": evaluations}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", action="append", help="configuration folder under LAVE_Ablations/results (repeatable); default: all")
    args = ap.parse_args()
    dirs = [RESULTS / c for c in args.config] if args.config else sorted(p for p in RESULTS.iterdir() if p.is_dir())
    for d in dirs:
        out = export(d)
        if not out["evaluations_count"]:
            raise SystemExit(f"no evaluation results in {d}; run the evaluate_*.py scripts first")
        target = d / "benchmark.json"
        target.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {target} ({out['evaluations_count']} evaluations)")


if __name__ == "__main__":
    main()
