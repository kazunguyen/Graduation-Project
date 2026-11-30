"""Join the downloaded Drive bundle parts into one archive (portable replacement for join_bundle_parts.ps1).

    python3 GRACE/shared/bundle_tools/join_bundle_parts.py \
        --parts-dir GRACE/output/downloads/vector_embedding

The folder must hold <archive>.parts.json and every <archive>.partNNN it lists. The size and SHA-256 of
each part, then the size and SHA-256 of the joined archive, are checked against the manifest; an existing
archive is never overwritten, and the temporary file is removed on failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 23), b""):
            h.update(block)
    return h.hexdigest()


def join(parts_dir: Path, archive_name: str | None) -> Path:
    parts_dir = parts_dir.resolve()
    if archive_name is None:
        manifests = sorted(parts_dir.glob("*.parts.json"))
        if len(manifests) != 1:
            raise FileNotFoundError(f"expected exactly one *.parts.json in {parts_dir}, found {len(manifests)}")
        manifest_path = manifests[0]
    else:
        manifest_path = parts_dir / f"{archive_name}.parts.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    name = manifest["archive_name"]
    if archive_name is not None and name != archive_name:
        raise ValueError("archive name does not match the parts manifest")
    final, partial = parts_dir / name, parts_dir / f"{name}.assembling"
    if final.exists():
        raise FileExistsError(f"refusing to overwrite existing archive: {final}")
    if partial.exists():
        raise FileExistsError(f"temporary output already exists: {partial}")
    done = False
    try:
        with partial.open("xb") as out:
            for part in manifest["parts"]:
                p = parts_dir / part["name"]
                if not p.is_file():
                    raise FileNotFoundError(f"missing archive part: {p}")
                if p.stat().st_size != int(part["size_bytes"]):
                    raise ValueError(f"wrong size: {part['name']}")
                if sha256_file(p) != part["sha256"].lower():
                    raise ValueError(f"wrong SHA-256: {part['name']}")
                with p.open("rb") as src:
                    for block in iter(lambda: src.read(1 << 23), b""):
                        out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if partial.stat().st_size != int(manifest["archive_size_bytes"]):
            raise ValueError("combined archive size mismatch")
        actual = sha256_file(partial)
        if actual != manifest["archive_sha256"].lower():
            raise ValueError(f"combined archive SHA-256 mismatch: {actual}")
        partial.replace(final)
        done = True
        print(f"Verified and assembled: {final}\nSHA-256: {actual}")
        return final
    finally:
        if not done and partial.exists():
            partial.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--parts-dir", type=Path, required=True)
    ap.add_argument("--archive-name", help="optional; defaults to the single *.parts.json in the folder")
    args = ap.parse_args()
    join(args.parts_dir, args.archive_name)


if __name__ == "__main__":
    sys.exit(main())
