"""Create the minimal, label-free Kaggle input bundle for Step 14.01.

The bundle has the directory layout expected by
``notebooks/02_gpu_feature_materialization.ipynb``::

    <output-dir>/GRACE-with-filters/...

It deliberately excludes the sealed external labels, all GCP credentials and
all LLM artifacts.  It is a copy operation only; the source experiment
artifacts are never changed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path


BUNDLE_ROOT_NAME = "GRACE-with-filters"
BUNDLE_FILES = (
    "step_02_feature_store/src/build_feature_index.py",
    "step_03_prefilter_features/input/devign/feature_index.jsonl",
    "step_03_prefilter_features/input/devign/function.json",
    "step_03_prefilter_features/input/devign/v2_step5_bge.npz",
    "step_07_grace_staged/output/devign/01_units/units.jsonl",
    "step_14_external_reveal_test/src/materialize_gpu_features.py",
    "step_14_external_reveal_test/requirements_gpu.txt",
    "step_14_external_reveal_test/output/step_14_00_reveal_external_test_v1/step_14_00_external_test_inputs.jsonl",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path("."))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def main() -> int:
    options = parse_args()
    project = options.project_root.resolve()
    if project.name != BUNDLE_ROOT_NAME:
        raise ValueError(f"--project-root must be the {BUNDLE_ROOT_NAME} directory, got: {project}")
    sources = {relative: project / relative for relative in BUNDLE_FILES}
    missing = [relative for relative, path in sources.items() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Required Kaggle-bundle inputs are missing: " + ", ".join(missing))

    source_hashes = {relative: sha256(path) for relative, path in sources.items()}
    output = options.output_dir.resolve()
    bundle_root = output / BUNDLE_ROOT_NAME
    manifest_path = output / "step_14_01_kaggle_bundle_manifest.json"
    if output.exists():
        if not options.resume or not manifest_path.is_file() or not bundle_root.is_dir():
            raise FileExistsError(f"Output exists: {output}; choose another directory or use --resume.")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("source_sha256") != source_hashes:
            raise ValueError("Resume refused: one or more source files changed; choose a new output directory.")
        bad = [relative for relative, expected in source_hashes.items() if not (bundle_root / relative).is_file() or sha256(bundle_root / relative) != expected]
        if bad:
            raise ValueError("Resume refused: bundle file missing or modified: " + ", ".join(bad))
        print(json.dumps({"resumed": True, "output_dir": str(output), "bundle_root": str(bundle_root)}, indent=2))
        return 0

    output.mkdir(parents=True, exist_ok=False)
    for relative, source in sources.items():
        destination = bundle_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    manifest = {
        "artifact_version": "step_14_01_kaggle_gpu_bundle_v1",
        "bundle_root": BUNDLE_ROOT_NAME,
        "source_sha256": source_hashes,
        "included_files": list(BUNDLE_FILES),
        "excluded_by_design": [
            "step_14_00_external_test_labels.sealed.jsonl",
            ".env.gcloud and all GCP credentials",
            "LLM requests, responses, predictions and execution traces",
        ],
    }
    atomic_json(manifest_path, manifest)
    print(json.dumps({"resumed": False, "output_dir": str(output), "bundle_root": str(bundle_root), "files": len(sources)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
