#!/usr/bin/env python3
"""Build label-free B3 target specs by joining frozen split rows to their CPG."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
GRACE_ROOT = ROOT / "GRACE"
DEFAULT_FREEZE = GRACE_ROOT / "output" / "research_freeze_20261101"
DEFAULT_CPG = GRACE_ROOT / "output" / "local_full" / "cpg_recovered_joern_final_20261031"
DEFAULT_OUT = GRACE_ROOT / "data" / "specs"
COUNTS = {("devign", "validation"): 2732, ("devign", "test"): 2732,
          ("reveal", "validation"): 2273, ("reveal", "test"): 2274}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"{path}:{line_number}: expected a JSON object")
                yield row


def build(dataset: str, split: str, freeze_root: Path, cpg_root: Path, out_dir: Path) -> Path:
    raw_path = freeze_root / dataset / f"{split}_raw.jsonl"
    cpg_path = cpg_root / dataset / "cpg" / f"{split}.jsonl"
    manifest_path = freeze_root / "freeze_manifest.json"
    for path in (raw_path, cpg_path, manifest_path):
        if not path.is_file():
            raise FileNotFoundError(path)
    freeze_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_raw_hash = freeze_manifest["datasets"][dataset]["files_sha256"][raw_path.name]
    actual_raw_hash = sha256(raw_path)
    if actual_raw_hash != expected_raw_hash:
        raise ValueError(f"Frozen raw split hash mismatch: expected {expected_raw_hash}, got {actual_raw_hash}")

    raw = {}
    for row in read_jsonl(raw_path):
        uid = str(row["id"])
        if uid in raw:
            raise ValueError(f"Duplicate frozen target ID: {uid}")
        raw[uid] = row
    expected = COUNTS[dataset, split]
    if len(raw) != expected:
        raise ValueError(f"Frozen split census mismatch: expected {expected}, got {len(raw)}")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{dataset}_{split}_15arms.jsonl"
    manifest_out = out_path.with_suffix(out_path.suffix + ".manifest.json")
    temporary = out_path.with_suffix(out_path.suffix + ".tmp")
    seen = set()
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            for row in read_jsonl(cpg_path):
                uid = str(row["id"])
                if uid in seen or uid not in raw:
                    raise ValueError(f"Duplicate or unexpected CPG target ID: {uid}")
                source = raw[uid]
                code = str(row.get("func") or row.get("function") or row.get("code") or "").strip()
                if not code or code != str(source["func"]).strip():
                    raise ValueError(f"CPG code differs from frozen source code: {uid}")
                # Do not copy target/label, demo data, or retrieval results into B3 specs.
                spec = {"id": uid, "query_code": code,
                        "nodes": row.get("nodes") or [], "edges": row.get("edges") or []}
                stream.write(json.dumps(spec, ensure_ascii=False, allow_nan=False,
                                        separators=(",", ":")) + "\n")
                seen.add(uid)
        if seen != raw.keys():
            missing = sorted(raw.keys() - seen)
            raise ValueError(f"CPG target census is incomplete: {len(missing)} missing; first={missing[:5]}")

        spec_hash = sha256(temporary)
        record = {"schema": "grace_b3_target_specs_v1", "dataset": dataset, "split": split,
                  "count": len(seen), "target_labels_in_specs": False,
                  "freeze_manifest_sha256": sha256(manifest_path),
                  "raw_split_sha256": actual_raw_hash, "cpg_split_sha256": sha256(cpg_path),
                  "specs_sha256": spec_hash}
        if out_path.exists() or manifest_out.exists():
            raise FileExistsError(f"Refusing to overwrite existing specs or manifest: {out_path}")
        temporary.replace(out_path)
        manifest_out.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("devign", "reveal"), required=True)
    parser.add_argument("--split", choices=("validation", "test"), required=True)
    parser.add_argument("--freeze-root", type=Path, default=DEFAULT_FREEZE)
    parser.add_argument("--cpg-root", type=Path, default=DEFAULT_CPG)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    build(args.dataset, args.split, args.freeze_root.resolve(), args.cpg_root.resolve(), args.out_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
