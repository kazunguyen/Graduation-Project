"""Paste into the current Kaggle session after the result-printing error.

This cell only reads existing results/manifests and prints them. It never starts
the ablation pipeline, downloads models, or calls inference.
"""
import json
from pathlib import Path

existing_results = globals().get("results")
if not isinstance(existing_results, list):
    existing_results = []
    summary_root = Path(globals().get("ROOT", "/kaggle/working/ablation_v3_bundle/workspace"))
    for summary_path in sorted((summary_root / "Graduation-Project/Ablation_V3").glob("*/outputs/*/*/test/ablation_v3_manifest.json")):
        existing_results.append(json.loads(summary_path.read_text(encoding="utf-8")))

for existing_result in existing_results:
    existing_metrics = existing_result.get("evaluation") or {}
    existing_artifacts = existing_result.get("artifacts") or {}
    print({
        "dataset": existing_result.get("dataset"), "setting": existing_result.get("setting"),
        "semantic_model": existing_result.get("semantic_model_key"), "status": existing_result.get("status"),
        "target_count": existing_result.get("target_count"), "mcc": existing_metrics.get("mcc"),
        "prompts": existing_artifacts.get("prompts"),
    })
if not existing_results:
    print("No completed result manifest found. Use the updated notebook runner to validate existing retrieval/prompt files and resume the unfinished arm.")
