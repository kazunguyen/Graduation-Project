"""Build a minimal, checksum-preserving ReVeal retrieval bundle for Colab.

Run from any directory with the project's Python environment:
    python build_colab_bundle.py

The resulting archive is a local generated artifact and is intentionally
gitignored. Upload it to Google Drive for the companion Colab notebook.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import tarfile
from pathlib import Path

import numpy as np


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]  # Graduation-Project
WORKSPACE = PROJECT.parent
BUNDLE = HERE / "reveal_retrieval_bundle_v3.tar.gz"
BASE = PROJECT / "Ablation_V2"
REPRO = BASE / "Reproduced-Code-Based"
SOURCE = REPRO / "reveal" / "test_v3"
CACHE = REPRO / "shared_cache"


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def fingerprint(value) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_jsonl(path: Path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def add_required(files: set[Path], path: Path):
    if not path.is_file():
        raise FileNotFoundError(f"Required bundle input is missing: {path}")
    files.add(path.resolve())


def main() -> None:
    manifest_path = SOURCE / "run_manifest.json"
    freeze_path = SOURCE / "freeze.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    if manifest.get("status") not in {"prepared_before_inference", "complete"}:
        raise RuntimeError("ReVeal code-based source preparation is not complete")
    if freeze.get("config") != manifest.get("config"):
        raise RuntimeError("ReVeal source manifest and freeze disagree")
    if manifest.get("contract_sha256") != file_hash(PROJECT / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml"):
        raise RuntimeError("ReVeal source does not use the current v3 context contract")

    files: set[Path] = {Path(__file__).resolve()}
    # Colab imports this runner directly; the baseline's own freeze does not
    # list the runtime readiness helper because it is not an inference input.
    add_required(files, BASE / "Reveal" / "Ablations" / "code_based_runner.py")
    add_required(files, BASE / "Devign" / "Ablations" / "code_based_runner.py")
    add_required(files, REPRO / "run_readiness.py")
    add_required(files, manifest_path)
    add_required(files, freeze_path)
    # Pipeline.__init__ loads the shared evaluation contract and checks its
    # byte-identical snapshot under the dataset Contract directory.
    add_required(files, PROJECT / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml")
    contract_dir = BASE / "Reveal" / "Contract"
    for contract_file in contract_dir.iterdir():
        if contract_file.is_file():
            add_required(files, contract_file)
    # Full/Plus-C3 arms load the frozen GEPA instruction and its provenance.
    gepa_dir = PROJECT / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / "reveal"
    add_required(files, gepa_dir / "optimized_instruction.txt")
    add_required(files, gepa_dir / "optimization_manifest.json")
    for relative, expected in freeze["files"].items():
        path = WORKSPACE / relative
        add_required(files, path)
        if file_hash(path) != expected:
            raise ValueError(f"Frozen source file changed: {relative}")

    # Runner reads the source graph identity index, original prompt/retrieval
    # snapshots, and the same ReVeal PDG export for C6.
    add_required(files, SOURCE / "graph_feature_index.jsonl")
    add_required(files, SOURCE / "retrieval" / "semantic_candidates.jsonl")
    add_required(files, BASE / "Reveal" / "Code-CPG" / "reveal_test_full" / "graphs.jsonl")

    # Canonical adapter needs the train and test parquet snapshots and schema.
    dataset_root = PROJECT / "Grace-with-filters-v2" / "[CONTRACT]" / "datasets"
    dataset_manifest = json.loads((dataset_root / "dataset_manifest.json").read_text(encoding="utf-8"))
    for entry in dataset_manifest["files"]:
        if entry["dataset"] == "reveal" and entry["split"] in {"train", "test"}:
            path = dataset_root / entry["path"]
            add_required(files, path)
            if path.stat().st_size != entry["bytes"] or file_hash(path) != entry["sha256"]:
                raise ValueError(f"Pinned ReVeal parquet mismatch: {entry['split']}")
    add_required(files, dataset_root / "canonical_schema.yaml")

    # The feature cache must cover every target and every member of the frozen
    # semantic top-5. The full small identity index is kept for its fingerprint.
    targets = read_jsonl(SOURCE / "prompts" / "prompts.jsonl")
    semantic = read_jsonl(SOURCE / "retrieval" / "semantic_candidates.jsonl")
    expected_targets = manifest["vector_manifest"]["targets"]["shape"][0]
    if len(targets) != expected_targets or len(semantic) != len(targets):
        raise ValueError("Source prompt/semantic candidate cohort is incomplete")
    graph_index = {r["code_sha256"]: r for r in read_jsonl(SOURCE / "graph_feature_index.jsonl")}
    common = read_jsonl(SOURCE / "retrieval" / "common_candidates.jsonl")
    if len(common) != len(targets):
        raise ValueError("Source common candidate cohort is incomplete")
    train_hash_by_id = {}
    for row in common:
        for record_id, code_hash in zip(row["initial_candidate_ids"], row["candidate_code_sha256"]):
            previous = train_hash_by_id.setdefault(record_id, code_hash)
            if previous != code_hash:
                raise ValueError(f"Candidate code hash changes across targets: {record_id}")
    wanted_hashes = {r["code_sha256"] for r in targets}
    for row in semantic:
        for candidate in row["semantic_candidates"]:
            wanted_hashes.add(train_hash_by_id[candidate["record_id"]])
    if not wanted_hashes.issubset(graph_index):
        raise ValueError("Graph feature index does not cover target/semantic top-5 hashes")
    feature_sources: set[Path] = set()
    source_cpg_hashes: dict[Path, str] = {}
    for number, code_hash in enumerate(sorted(wanted_hashes), 1):
        card = CACHE / "joern" / code_hash
        feature = card / "features.json.gz"
        if not feature.is_file():
            feature = card / "features.json"
        add_required(files, feature)
        row = json.loads(gzip.open(feature, "rt", encoding="utf-8").read()) if feature.suffix == ".gz" else json.loads(feature.read_text(encoding="utf-8"))
        expected_feature_hash = row.pop("feature_sha256", None)
        if expected_feature_hash != fingerprint(row) or expected_feature_hash != graph_index[code_hash]["feature_sha256"]:
            raise ValueError(f"Joern feature fingerprint mismatch for {code_hash}")
        if row.get("schema") == "joern_whole_graph_v3":
            provenance = Path(str(row["source_cpg"]).replace("\\", "/"))
            marker = "/Graduation-Project/"
            normalized = str(provenance).replace("\\", "/")
            if marker not in normalized:
                raise ValueError(f"Unexpected non-portable CPG provenance path: {provenance}")
            source_cpg = PROJECT / normalized.split(marker, 1)[1]
            add_required(files, source_cpg)
            if source_cpg not in source_cpg_hashes:
                source_cpg_hashes[source_cpg] = file_hash(source_cpg)
            actual = source_cpg_hashes[source_cpg]
            if actual != row["source_cpg_sha256"]:
                raise ValueError(f"Whole-graph source checksum mismatch: {source_cpg}")
        elif row.get("schema") != "joern_legacy_text_v1":
            raise ValueError(f"Unsupported Joern cache schema: {row.get('schema')}")
        if number % 1000 == 0:
            print(f"Verified {number}/{len(wanted_hashes)} required Joern feature caches", flush=True)

    # The runner validates exact CodeT5 vectors and the train-only whitening
    # projection. No model weights or encoder runtime are needed for retrieval.
    vector_hash = hashlib.sha256()
    arrays = []
    for role in ("train", "targets"):
        spec = manifest["vector_manifest"][role]["spec"]
        vector_path = CACHE / "codet5" / (fingerprint(spec) + ".npy")
        for path in (vector_path, vector_path.with_suffix(".json"), vector_path.with_suffix(".index.jsonl")):
            add_required(files, path)
        array = np.load(vector_path, allow_pickle=False, mmap_mode="r")
        if list(array.shape) != manifest["vector_manifest"][role]["shape"]:
            raise ValueError(f"CodeT5 vector shape mismatch: {role}")
        for start in range(0, len(array), 128):
            vector_hash.update(array[start:start + 128].tobytes())
        arrays.append(array)
    cfg = manifest["config"]
    projection_spec = {
        "variant": "code", "vectors_sha256": vector_hash.hexdigest(),
        "train_count": manifest["vector_manifest"]["train"]["shape"][0], "whitening_dim": cfg["whitening_dim"],
        "tsne_dim": cfg["tsne_dim"], "tsne_perplexity": cfg["tsne_perplexity"],
        "tsne_iterations": cfg["tsne_iterations"], "seed": 42,
    }
    projection = CACHE / "projections" / (fingerprint(projection_spec) + ".npy")
    add_required(files, projection)
    projection_meta = json.loads(projection.with_suffix(".json").read_text(encoding="utf-8"))
    add_required(files, projection.with_suffix(".json"))
    if projection_meta.get("spec") != projection_spec or projection_meta.get("sha256") != file_hash(projection):
        raise ValueError("Whitening projection metadata/checksum mismatch")

    # Only carry data needed for CPU retrieval and prepare; no inference outputs,
    # Joern executable, encoder model, unrelated datasets, or training artifacts.
    BUNDLE.parent.mkdir(parents=True, exist_ok=True)
    if BUNDLE.exists():
        BUNDLE.unlink()
    ordered = sorted(files, key=lambda p: p.as_posix())
    total = sum(p.stat().st_size for p in ordered)
    print(f"Inputs: {len(ordered)} files, {total / 1024**2:.1f} MiB uncompressed")
    with tarfile.open(BUNDLE, "w:gz", compresslevel=6) as archive:
        for i, path in enumerate(ordered, 1):
            archive.add(path, arcname=path.relative_to(WORKSPACE).as_posix(), recursive=False)
            if i % 500 == 0:
                print(f"Archived {i}/{len(ordered)} files", flush=True)
    print(f"Bundle: {BUNDLE} ({BUNDLE.stat().st_size / 1024**2:.1f} MiB)")
    print(f"Targets: {len(targets)}; unique target/candidate graph caches: {len(wanted_hashes)}")


if __name__ == "__main__":
    main()
