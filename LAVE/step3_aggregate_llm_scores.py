"""Build the 10 LAVE LLM features from GRACE/benchmarking output."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

SINGLETONS = ("B0", "B1", "B1-full", "B2", "B2-flip",
              "B2-labelonly", "B2-nolabel", "B3")
SEEDS = (42, 43, 44)
BENCHMARK_SOURCE_LABEL = "GRACE/benchmarking/output/benchmark_results.json predictions[].score"
RAW_ROSTER = (*SINGLETONS, *(f"B1-shuf-{s}" for s in SEEDS),
              *(f"B2-rand-{s}" for s in SEEDS))
FAMILY_NAMES = (*SINGLETONS, "mean_B1-shuf_42_43_44", "mean_B2-rand_42_43_44")
DATASET_ROWS = {"devign": {"validation": 2732, "test": 2732},
                "reveal": {"validation": 2273, "test": 2274}}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _entries(payload: dict, arm: str, dataset: str, split: str, seed: int):
    rows = [row for row in payload["arms"][arm]
            if row.get("dataset") == dataset and row.get("split") == split
            and int(row.get("seed", -1)) == seed]
    if len(rows) != 1:
        raise ValueError(f"Expected one benchmark entry for {dataset}/{split}/{arm}/{seed}; got {len(rows)}")
    return rows[0]


def extract_benchmark_family(payload: dict, dataset: str, split: str):
    """Read benchmark prediction scores only; never use prediction labels."""
    if payload.get("schema_version") != "grace-arm-benchmark-v3":
        raise ValueError(f"Unsupported GRACE benchmark schema: {payload.get('schema_version')}")
    if payload.get("score_field") != "records.jsonl:s":
        raise ValueError(f"Unexpected benchmark score field: {payload.get('score_field')}")
    if payload.get("release_policy") != "test-label-redacted":
        raise ValueError("Benchmark output must follow the test-label-redacted release policy")
    arms = payload.get("arms")
    benchmark_arm_keys = {*SINGLETONS, "B1-shuf", "B2-rand"}
    missing = benchmark_arm_keys - set(arms or {})
    if missing:
        raise ValueError(f"Benchmark output lacks required LAVE arm scores: {sorted(missing)}")

    expected_n = DATASET_ROWS[dataset][split]
    by_arm: dict[str, pd.Series] = {}
    provenance = {}
    for arm in SINGLETONS:
        entry = _entries(payload, arm, dataset, split, 42)
        records = entry.get("predictions")
        if not isinstance(records, list) or len(records) != expected_n:
            raise ValueError(f"Wrong prediction census for {dataset}/{split}/{arm}")
        ids, scores = [], []
        for row in records:
            if split == "test" and "label" in row:
                raise ValueError(f"Test labels must be redacted in benchmark output ({dataset}/{arm})")
            rid = str(row.get("id", ""))
            score = row.get("score")
            if not rid or not isinstance(score, (int, float)) or not np.isfinite(score) or not 0 <= score <= 1:
                raise ValueError(f"Invalid benchmark prediction in {dataset}/{split}/{arm}")
            ids.append(rid)
            scores.append(float(score))
        if len(set(ids)) != expected_n:
            raise ValueError(f"Duplicate/missing benchmark IDs in {dataset}/{split}/{arm}")
        by_arm[arm] = pd.Series(scores, index=pd.Index(ids, name="id"), name=arm)
        provenance[f"{arm}/42"] = entry.get("input", {})

    for arm in ("B1-shuf", "B2-rand"):
        vectors = []
        for seed in SEEDS:
            entry = _entries(payload, arm, dataset, split, seed)
            records = entry.get("predictions")
            if not isinstance(records, list) or len(records) != expected_n:
                raise ValueError(f"Wrong prediction census for {dataset}/{split}/{arm}/{seed}")
            ids, scores = [], []
            for row in records:
                if split == "test" and "label" in row:
                    raise ValueError(f"Test labels must be redacted in benchmark output ({dataset}/{arm}/{seed})")
                rid = str(row.get("id", ""))
                score = row.get("score")
                if not rid or not isinstance(score, (int, float)) or not np.isfinite(score) or not 0 <= score <= 1:
                    raise ValueError(f"Invalid benchmark prediction in {dataset}/{split}/{arm}/{seed}")
                ids.append(rid)
                scores.append(float(score))
            if len(set(ids)) != expected_n:
                raise ValueError(f"Duplicate/missing benchmark IDs in {dataset}/{split}/{arm}/{seed}")
            vectors.append(pd.Series(scores, index=pd.Index(ids, name="id")))
            provenance[f"{arm}/{seed}"] = entry.get("input", {})
        base_ids = vectors[0].index
        for vector in vectors[1:]:
            if set(vector.index) != set(base_ids):
                raise ValueError(f"Seed ID coverage differs for {dataset}/{split}/{arm}")
        mean = pd.concat([vector.reindex(base_ids) for vector in vectors], axis=1).mean(axis=1)
        by_arm[f"mean_{arm}_42_43_44"] = mean

    ids = by_arm["B0"].index
    for name, vector in by_arm.items():
        if set(vector.index) != set(ids):
            raise ValueError(f"Arm ID coverage differs for {dataset}/{split}: {name}")
        by_arm[name] = vector.reindex(ids)
    family = pd.DataFrame({name: by_arm[name].to_numpy(dtype=np.float64)
                           for name in FAMILY_NAMES}, index=ids)
    family.insert(0, "id", family.index.astype(str))
    if family.shape != (expected_n, len(FAMILY_NAMES) + 1) or not np.isfinite(family.iloc[:, 1:].to_numpy()).all():
        raise ValueError(f"Expected an ID plus 10 LLM features for {dataset}/{split}")
    return family, provenance


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark-results", type=Path, required=True,
                    help="GRACE/benchmarking/output/benchmark_results.json")
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()
    source = args.benchmark_results.resolve()
    out = args.output_dir.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"LLM output directory must be empty: {out}")

    payload = json.loads(source.read_text(encoding="utf-8"))
    lock = payload.get("threshold_registry", {})
    manifest = {
        "schema": "lave_llm_features_v3",
        "source": BENCHMARK_SOURCE_LABEL,
        "benchmark_schema": payload.get("schema_version"),
        "benchmark_sha256": sha(source),
        "threshold_registry": lock,
        "raw_arm_roster": list(RAW_ROSTER),
        "family_order": list(FAMILY_NAMES),
        "split_policy": "use continuous benchmark scores; do not use benchmark labels or thresholded predictions",
        "files": {},
    }
    for dataset in ("devign", "reveal"):
        for split in ("validation", "test"):
            family, provenance = extract_benchmark_family(payload, dataset, split)
            target = out / f"{dataset}_{split}_llm_10.csv"
            family.to_csv(target, index=False, float_format="%.17g")
            manifest["files"][f"{dataset}/{split}"] = {
                "path": target.name, "rows": len(family), "feature_count": 10,
                "columns": list(family.columns), "output_sha256": sha(target),
                "benchmark_inputs": provenance,
            }
            print(f"{dataset}/{split}: read benchmark output into {len(family)} rows × 10 probabilities")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
