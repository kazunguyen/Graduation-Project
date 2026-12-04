#!/usr/bin/env python3
"""Stage one Kaggle dataset + notebook per (arm, split, dataset) for the B3 v2 prompts.

Adapted from shared/kaggle_workflow/build_bundle.py. Differences:
  * prompts come from B3v2/render_prompts.py, not from the historical pool selector;
  * one bundle covers ONE dataset, so two datasets can run in two GPU sessions in parallel
    (the staged workflow_io.py lists only that dataset; the scoring code is unchanged);
  * thresholds live in output/b3v2/thresholds_v2.json, never in the historical thresholds.json;
  * B3-swap / B3-flip inherit the B3 threshold of the same dataset.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRACE = HERE.parent
WF = GRACE / "shared/kaggle_workflow"
sys.path[:0] = [str(WF), str(GRACE / "shared/diagnostic_kit/src")]

from workflow_io import COUNTS, digest, frozen_labels, key, prompt_set, read_json, text_hash, write_json  # noqa: E402

FREEZE = GRACE / "output/research_freeze_20261101"
PROMPTS = GRACE / "output/b3v2/prompts"
OUT = GRACE / "output/b3v2/kaggle"
THRESHOLDS = GRACE / "output/b3v2/thresholds_v2.json"
RUNTIME_FILES = ("kaggle_setup.py", "kaggle_run.py", "workflow_io.py", "grace_runtime_contract.py",
                 "b3_native_runtime.py", "inference_runtime_lock.json")
PARENTS = {"B3-swap": "B3", "B3-flip": "B3"}
SEED = 42


def slug_of(arm, split, dataset):
    return f"grace-b3v2-{arm.lower()}-{split}-{dataset}"


def staged_workflow_io(dataset: str) -> str:
    text = (WF / "workflow_io.py").read_text(encoding="utf-8")
    new = text.replace("DATASETS = ('devign', 'reveal')", f"DATASETS = ({dataset!r},)")
    if new == text:
        raise ValueError("could not restrict workflow_io.DATASETS")
    return new


def staged_kaggle_setup() -> str:
    """The current Kaggle image no longer ships `diskcache`, which llama-cpp-python imports; install it
    (and two other llama-cpp runtime dependencies) right after the pinned packages. Nothing else changes."""
    text = (WF / "kaggle_setup.py").read_text(encoding="utf-8")
    anchor = "    subprocess.run([*pip, *pinned], check=True, env=env)\n"
    if anchor not in text:
        raise ValueError("kaggle_setup.py anchor not found")
    extra = "    subprocess.run([*pip, 'diskcache', 'jinja2', 'typing-extensions'], check=True, env=env)\n"
    return text.replace(anchor, anchor + extra)


def build(arm, split, dataset, owner, model_kernel):
    if not re.fullmatch(r"[a-z0-9-]+", owner) or not re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", model_kernel):
        raise ValueError("bad owner or model kernel")
    runtime = read_json(WF / "inference_runtime_lock.json")
    slug = slug_of(arm, split, dataset)
    destination = OUT / arm / split / dataset
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    group = f"seed_{SEED}/{dataset}/{split}"
    runtime_sha = digest(WF / "inference_runtime_lock.json")
    targets = frozen_labels(FREEZE, dataset, split)
    prompts_path = PROMPTS / arm / dataset / split / "prompts.jsonl"
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        staging = Path(tmp)
        from grace_diag.token_budget import TokenCounter
        tok = runtime["tokenizer"]
        counter = TokenCounter(tok["repo"], revision=tok["revision"])
        if counter.approx or not counter.tok.chat_template:
            raise RuntimeError("exact pinned tokenizer required")
        by_id = {}
        for line in prompts_path.open(encoding="utf-8"):
            r = json.loads(line)
            uid = str(r["id"])
            if uid in by_id or uid not in targets:
                raise ValueError(f"duplicate or unexpected target {uid}")
            if text_hash(r["prompt"]) != r["prompt_sha256"]:
                raise ValueError(f"prompt hash mismatch {uid}")
            if counter.count_chat(r["prompt"]) + 64 > runtime["constructor"]["n_ctx"]:
                raise ValueError(f"prompt exceeds the context: {uid}")
            by_id[uid] = {"id": uid, "prompt": r["prompt"], "prompt_sha256": r["prompt_sha256"],
                          "demo_ids": r.get("demo_ids", []), "tokens": None, "graph_missing": None}
        if by_id.keys() != targets.keys() or len(by_id) != COUNTS[dataset, split]:
            raise ValueError("incomplete frozen prompt census")
        members = {name: WF / name for name in RUNTIME_FILES}
        (staging / "workflow_io.py").write_text(staged_workflow_io(dataset), encoding="utf-8", newline="\n")
        members["workflow_io.py"] = staging / "workflow_io.py"
        (staging / "kaggle_setup.py").write_text(staged_kaggle_setup(), encoding="utf-8", newline="\n")
        members["kaggle_setup.py"] = staging / "kaggle_setup.py"
        name = group + "/prompts.jsonl"
        path = staging / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in by_id.values():
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        members[name] = path
        set_sha = prompt_set(by_id)
        manifest = {"arm": arm, "split": split, "schema": "grace_kaggle_bundle_v1", "runtime_sha256": runtime_sha,
                    "groups": {group: {"dataset": dataset, "seed": SEED, "count": len(by_id), "path": name,
                                       "prompt_set_sha256": set_sha, "historical_match": False}}}
        if split == "test":
            registry = read_json(THRESHOLDS)["thresholds"]
            source_arm = PARENTS.get(arm, arm)
            tau = registry[key(dataset, source_arm, SEED)]
            receipt = {"arm": arm, "state": "locked", "runtime_sha256": runtime_sha,
                       "thresholds": {key(dataset, arm, SEED): {"tau": tau, "policy": (
                           "argmax_mcc_validation" if arm not in PARENTS else f"inherit_from:{source_arm}")}}}
            write_json(staging / "thresholds.json", receipt)
            members["thresholds.json"] = staging / "thresholds.json"
        manifest["files"] = {n: digest(p) for n, p in members.items()}
        manifest_path = staging / "bundle_manifest.json"
        write_json(manifest_path, manifest)
        dataset_dir = destination / "dataset"
        dataset_dir.mkdir()
        bundle_name = slug + ".zip"
        with zipfile.ZipFile(staging / bundle_name, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(manifest_path, "bundle_manifest.json")
            for n, p in members.items():
                archive.write(p, n)
        (staging / bundle_name).replace(dataset_dir / bundle_name)
        write_json(destination / "bundle_manifest.json", manifest)
        write_json(dataset_dir / "dataset-metadata.json",
                   {"id": f"{owner}/{slug}-inputs", "title": f"{slug} inputs", "licenses": [{"name": "other"}]})
        notebook_name = "02_validation.ipynb" if split == "validation" else "04_test.ipynb"
        notebook = read_json(GRACE / "B3s" / arm / "notebooks" / notebook_name)
        cell, = [c for c in notebook["cells"] if c.get("metadata", {}).get("bundle_config")]
        cell["source"] = (f"ARM = {arm!r}\nSPLIT = {split!r}\nBUNDLE_NAME = {bundle_name!r}\n"
                          f"EXPECTED_MANIFEST_SHA256 = {digest(manifest_path)!r}\n").splitlines(keepends=True)
        kernel = destination / "kernel"
        write_json(kernel / notebook_name, notebook)
        write_json(kernel / "kernel-metadata.json", {
            "id": f"{owner}/{slug}", "title": slug, "code_file": notebook_name, "language": "python",
            "kernel_type": "notebook", "is_private": "true", "enable_gpu": "true", "enable_internet": "true",
            "kernel_sources": [model_kernel], "dataset_sources": [f"{owner}/{slug}-inputs"],
            "competition_sources": [], "model_sources": []})
    print(f"{slug}: {len(by_id)} prompts, manifest sha {digest(destination / 'bundle_manifest.json')[:12]}")
    return destination


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("arm")
    ap.add_argument("split", choices=("validation", "test"))
    ap.add_argument("dataset", choices=("devign", "reveal"))
    ap.add_argument("--owner", required=True)
    ap.add_argument("--model-kernel", default="quangdung1111/qwen3coder30b-prepare-notebook")
    a = ap.parse_args()
    build(a.arm, a.split, a.dataset, a.owner, a.model_kernel)
