"""Build the runtime/data bundle downloaded by the Kaggle notebooks.

Run from any directory with the project checkout available:
    python Graduation-Project/Ablation_V3/package_kaggle_bundle.py

The resulting ZIP is ready to upload to a Hugging Face dataset repository.
It contains the frozen targets and labels, graph artifacts, GEPA artifacts,
contracts, and the small runtime source files required by V3. Raw train data is
downloaded directly from the public Hugging Face dataset revisions at runtime.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
V3_ROOT = ROOT / "Graduation-Project" / "Ablation_V3"
OUTPUT = V3_ROOT / "dist" / "ablation_v3_kaggle_bundle_v3.zip"


def bundle_relative_path(source: Path) -> Path:
    rel = source.relative_to(ROOT)
    safe_parts = {"[CONTRACT]": "CONTRACT", "[src]": "src"}
    return Path(*(safe_parts.get(part, part) for part in rel.parts))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def required_paths() -> list[Path]:
    grad = ROOT / "Graduation-Project"
    rel: list[Path] = [
        grad / "Ablation_V3" / "ablation_v3_runner.py",
        grad / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml",
        grad / "Grace-with-filters-v2" / "[CONTRACT]" / "datasets" / "dataset_manifest.json",
        grad / "Grace-with-filters-v2" / "[CONTRACT]" / "datasets" / "canonical_schema.yaml",
        grad / "Grace-with-filters-v2" / "[CONTRACT]" / "parser" / "parse_prediction.py",
    ]

    target_dirs = {
        "devign": grad / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "01_target_manifest" / "output" / "v3_devign_test_full",
        "reveal": grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "01_target_manifest" / "output" / "v5_reveal_test_full",
    }
    graph_dirs = {
        "devign": ("devign_test_reextracted", "devign_test_reextracted"),
        "reveal": ("reveal_test_full", "reveal_test_full"),
    }

    for dataset in ("devign", "reveal"):
        project = grad / "Ablation_V2" / dataset.capitalize()
        rel.extend([
            project / "Ablations" / "Full-cai-tien" / "full_cai_tien_pipeline.py",
            project / "Ablations" / "single_addition_runner.py",
            project / "Contract" / f"{dataset}_ablation_contract.yaml" if dataset == "devign" else project / "Contract" / "reveal_ablation_contract.yaml",
            project / "Contract" / "prompt_template.txt",
            project / "Contract" / "prompt_goc_v1_legacy.txt",
            project / "Contract" / ("devign_test_manifest.json" if dataset == "devign" else "reveal_test_manifest.json"),
        ])
        cpg_name, graphverb_name = graph_dirs[dataset]
        rel.extend([
            project / "Code-CPG" / cpg_name / "graphs.jsonl",
            project / "Code-GraphVerb" / graphverb_name / "graphverb.jsonl",
            target_dirs[dataset] / "targets.jsonl",
            target_dirs[dataset] / "sealed_labels.jsonl",
            target_dirs[dataset] / "manifest.json",
            grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / dataset / "optimized_instruction.txt",
            grad / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / dataset / "optimization_manifest.json",
        ])

    rel.append(grad / "Ablation_V2" / "Reveal" / "Ablations" / "ablation_runner.py")

    # Retain deterministic order while removing repeated inputs.
    unique: dict[str, Path] = {}
    for path in rel:
        resolved = path.resolve()
        unique[str(resolved).casefold()] = resolved
    return sorted(unique.values(), key=lambda p: p.relative_to(ROOT).as_posix())


def main() -> None:
    files = required_paths()
    missing = [path for path in files if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing bundle inputs:\n" + "\n".join(str(path) for path in missing))

    stage = V3_ROOT / "dist" / f"bundle_stage_{time.time_ns()}"
    stage.mkdir(parents=True, exist_ok=False)
    workspace = stage / "workspace"
    entries = []
    for source in files:
        rel = bundle_relative_path(source)
        destination = workspace / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        if destination.name == "full_cai_tien_pipeline.py":
            code = destination.read_text(encoding="utf-8")
            code = code.replace('"[CONTRACT]"', '"CONTRACT"').replace('"[src]"', '"src"')
            destination.write_text(code, encoding="utf-8")
        entries.append({
            "path": rel.as_posix(),
            "bytes": destination.stat().st_size,
            "sha256": sha256(destination),
        })

    manifest = {
        "bundle_version": "ablation_v3_kaggle_bundle_v3",
        "contains_frozen_test_labels": True,
        "datasets": ["devign", "reveal"],
        "files": entries,
    }
    (stage / "bundle_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temp_output = OUTPUT.with_name(f"{OUTPUT.stem}.{time.time_ns()}.partial.zip")
    with zipfile.ZipFile(temp_output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(stage).as_posix())
    temp_output.replace(OUTPUT)
    with zipfile.ZipFile(OUTPUT, "r") as archive:
        unsafe_names = [name for name in archive.namelist() if "[" in name or "]" in name]
        if unsafe_names:
            raise RuntimeError("Kaggle-incompatible bracket characters remain in ZIP paths: " + ", ".join(unsafe_names))
    expected_dist = (V3_ROOT / "dist").resolve()
    resolved_stage = stage.resolve()
    if resolved_stage.parent != expected_dist or not resolved_stage.name.startswith("bundle_stage_"):
        raise RuntimeError(f"Refusing to remove unexpected staging directory: {resolved_stage}")
    shutil.rmtree(resolved_stage)
    size_mb = OUTPUT.stat().st_size / (1024 * 1024)
    print(f"Created {OUTPUT} ({size_mb:.1f} MiB, {len(entries)} payload files)")
    print("Upload as ablation_v3_kaggle_bundle_v3.zip to a Kaggle Dataset or Hugging Face dataset repository.")
    print("This bundle contains frozen test labels; keep the HF repository private unless disclosure is intended.")


if __name__ == "__main__":
    main()
