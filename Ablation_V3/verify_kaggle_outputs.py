"""Audit downloaded Output hashes and complete preparation without model calls."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from download_kaggle_outputs import DESTINATION, RUNS, file_hash


def main():
    path = Path(__file__).with_name("ablation_v3_runner.py")
    spec = importlib.util.spec_from_file_location("local_output_verifier", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    report = []
    for reference, dataset, setting in RUNS:
        root = DESTINATION / dataset / setting
        download = json.loads((root / "download_manifest.json").read_text(encoding="utf-8"))
        if not download.get("files"):
            raise RuntimeError(f"No downloaded Output files: {reference}")
        for item in download["files"]:
            actual = root / item["path"]
            if not actual.is_file() or actual.stat().st_size != item["bytes"] or file_hash(actual) != item["sha256"]:
                raise RuntimeError(f"Downloaded file integrity mismatch: {actual}")
        workspace = root / "ablation_v3_bundle/workspace"
        grad = workspace / "Graduation-Project"
        if dataset == "Devign":
            targets = grad / "GRACE_V3_EnhancedV1_Contracted/src/01_target_manifest/output/v3_devign_test_full/targets.jsonl"
            expected_count = 2732
        else:
            targets = grad / "GRACE_V5_V1_GEPA_Contracted/src/01_target_manifest/output/v5_reveal_test_full/targets.jsonl"
            expected_count = 2274
        target_rows = list(runner._saved_jsonl(targets))
        if len(target_rows) != expected_count:
            raise RuntimeError(f"Frozen cohort count mismatch for {reference}")
        paths = {
            "contract": grad / "Ablation_V2" / dataset / "Contract",
            "gepa_instruction": grad / "GRACE_V5_V1_GEPA_Contracted/src/00_gepa_optimization/output" / dataset.lower() / "optimized_instruction.txt",
        }
        results = []
        for model in ("bge_code_v1", "codet5_base"):
            output = grad / "Ablation_V3" / dataset / "outputs" / setting / model / "test"
            ready, reason = runner._prepared_artifacts_ready(output, paths, target_rows, dataset.lower(), setting, model)
            if not ready:
                raise RuntimeError(f"Incomplete preparation for {reference}/{model}: {reason}")
            manifest = json.loads((output / "ablation_v3_manifest.json").read_text(encoding="utf-8"))
            if manifest.get("target_count") != expected_count or manifest.get("setting") != setting or manifest.get("semantic_model_key") != model:
                raise RuntimeError(f"Output manifest does not match its arm: {output}")
            results.append({"model": model, "target_count": expected_count, "validated": True, "output": str(output)})
            print(f"Verified {dataset}/{setting}/{model}: {reason}", flush=True)
        report.append({
            "source": reference, "version_label": download.get("version_label"),
            "file_count": download["file_count"], "bytes": download["bytes"], "directory": str(root),
            "embedding_cache_saved": (grad / "Ablation_V3/shared_cache").is_dir(), "models": results,
        })
    (DESTINATION / "validation_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Verified all {len(report)} notebooks; no models downloaded or inference run.", flush=True)


if __name__ == "__main__":
    main()
