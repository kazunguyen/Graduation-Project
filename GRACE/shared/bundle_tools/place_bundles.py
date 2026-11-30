"""Unpack the two joined Drive bundles into the canonical GRACE/output/local_full tree.

    python GRACE/shared/bundle_tools/place_bundles.py \
        --vector-zip GRACE/output/downloads/vector_embedding/GRACE_B2_vector_embedding_bundle.zip \
        --cpg-zip    GRACE/output/downloads/cpg/GRACE_B2_cpg_bundle.zip

(join the downloaded *.partNNN files first with join_bundle_parts.ps1, which checks the archive SHA-256.)
Every member is checked against the bundle's BUNDLE_MANIFEST.json (size + SHA-256) before anything
is placed, and nothing is overwritten. Layout written under GRACE/output/local_full/:

    {devign,reveal}/raw/{train,validation,test}.jsonl, data_manifest.json      (vector bundle: dataset/raw)
    {devign,reveal}/embedding_cache/{split}/vectors.npy, manifest.json, ...    (vector bundle: code_t5)
    donor_bank/...                                                             (vector bundle: donor_bank)
    cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/{split}.jsonl       (cpg bundle: cpg)
    cpg_recovered_joern_final_20261031/provenance/...                          (cpg bundle: provenance)
    bundle_manifests/{vector_embedding,cpg}/                                   (README, manifests)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path, PurePosixPath

GRACE_OUTPUT = Path(__file__).resolve().parents[2] / "output"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 23), b""):
            h.update(block)
    return h.hexdigest()


def destination(kind: str, member: str, local_full: Path) -> Path:
    p = PurePosixPath(member).parts
    if kind == "vector":
        if p[:2] == ("dataset", "raw"):
            return local_full / p[2] / "raw" / p[3]
        if p[0] == "code_t5":
            return local_full / p[1] / "embedding_cache" / p[2] / p[3]
        if p[0] == "donor_bank":
            return local_full / "donor_bank" / Path(*p[1:])
        return local_full / "bundle_manifests" / "vector_embedding" / member
    if p[0] == "cpg":
        return local_full / "cpg_recovered_joern_final_20261031" / p[1] / "cpg" / p[2]
    if p[0] == "provenance":
        return local_full / "cpg_recovered_joern_final_20261031" / "provenance" / p[1]
    return local_full / "bundle_manifests" / "cpg" / member


def place(kind: str, archive: Path, scratch: Path, local_full: Path) -> int:
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            parts = PurePosixPath(info.filename).parts
            if info.filename.startswith("/") or ".." in parts or ":" in info.filename:
                raise ValueError(f"unsafe path in {archive.name}: {info.filename}")
        extract_dir = scratch / kind
        z.extractall(extract_dir)
    manifest = json.loads((extract_dir / "BUNDLE_MANIFEST.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        src = extract_dir / entry["archive_path"]
        if src.stat().st_size != entry["size_bytes"] or sha256(src) != entry["sha256"]:
            raise ValueError(f"{archive.name}: size/SHA-256 mismatch for {entry['archive_path']}")
    moves = [(f, destination(kind, f.relative_to(extract_dir).as_posix(), local_full))
             for f in sorted(extract_dir.rglob("*")) if f.is_file()]
    for _, dst in moves:
        if dst.exists():
            raise FileExistsError(f"refusing to overwrite {dst}")
    for src, dst in moves:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
    return len(moves)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vector-zip", type=Path, required=True)
    ap.add_argument("--cpg-zip", type=Path, required=True)
    ap.add_argument("--output-root", type=Path, default=GRACE_OUTPUT, help="GRACE/output")
    args = ap.parse_args()
    local_full = args.output_root.resolve() / "local_full"
    scratch = args.output_root.resolve() / "downloads" / "_unpack"
    if scratch.exists():
        raise FileExistsError(f"leftover scratch folder, remove it first: {scratch}")
    scratch.mkdir(parents=True)
    try:
        for kind, archive in (("vector", args.vector_zip), ("cpg", args.cpg_zip)):
            n = place(kind, archive.resolve(), scratch, local_full)
            print(f"{archive.name}: verified against BUNDLE_MANIFEST.json and placed {n} files")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    print(f"done: {local_full}\nnext: python GRACE/freeze_research_data.py")


if __name__ == "__main__":
    main()
