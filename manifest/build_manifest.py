r"""Manifest of one reproduction run: every file the run's tables depend on, with SHA-256 and size.

Records the git commit (and any uncommitted change), the Python and library versions, every file tracked by git (code and committed outputs),
and the inputs, intermediate files and outputs of the run:

    inputs         frozen labels table, freeze / embedding-cache manifests (they carry the hashes of the large raw files),
                   benchmark scores and threshold registry
    lave           LAVE/input and LAVE/output (SUP columns, matrices, weights, frozen test predictions, step 8 variants)
    pqve           PQVE/output
    evaluation     evaluating/results, LAVE_Ablations/{output,results}, Complementarity/{output,results}
    benchmark      GRACE/benchmarking/output and GRACE/history (score records of the arms)

Run (WSL, from the repository root, with the venv of LAVE/README.md active):

    python manifest/build_manifest.py            # writes manifest/manifest.json
    python manifest/build_manifest.py --verify   # re-hashes every listed file and reports differences
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "manifest" / "manifest.json"
LIBS = ("numpy", "pandas", "scipy", "scikit-learn", "pyarrow", "torch")

GROUPS = {
    "inputs": ["GRACE/output/frozen_inputs", "GRACE/output/research_freeze_20261101/freeze_manifest.json",
               "GRACE/output/research_freeze_20261101/devign/stats.json", "GRACE/output/research_freeze_20261101/reveal/stats.json",
               "GRACE/output/local_full/devign/embedding_cache/*/manifest.json",
               "GRACE/output/local_full/reveal/embedding_cache/*/manifest.json",
               "GRACE/thresholds.json", "GRACE/benchmarking/thresholds.json",
               "GRACE/benchmarking/output/benchmark_results.json"],
    "benchmark": ["GRACE/benchmarking/output", "GRACE/history"],
    "lave": ["LAVE/input", "LAVE/output", "LAVE/locked_h3b"],
    "pqve": ["PQVE/output"],
    "evaluation": ["evaluating/results", "LAVE_Ablations/output", "LAVE_Ablations/results",
                   "Complementarity/output", "Complementarity/results", "manifest/build_manifest.py"],
}
EXCLUDE = ("manifest/", "REPORT-LATEX/")   # not part of the run: this manifest and the thesis sources


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def expand(patterns: list[str]) -> list[Path]:
    found: set[Path] = set()
    for pat in patterns:
        for p in REPO.glob(pat):
            if p.is_dir():
                found.update(q for q in p.rglob("*") if q.is_file())
            elif p.is_file():
                found.add(p)
    return sorted(q for q in found if "__pycache__" not in q.parts and q != OUT)


def entry(p: Path) -> dict:
    return {"path": p.relative_to(REPO).as_posix(), "bytes": p.stat().st_size, "sha256": sha256(p)}


def build() -> dict:
    tracked = [REPO / f for f in git("ls-files").splitlines() if (REPO / f).is_file() and not f.startswith(EXCLUDE)]
    status = [l for l in git("status", "--short").splitlines() if not any(x in l[3:] for x in EXCLUDE)]
    libs = {}
    for lib in LIBS:
        try:
            libs[lib] = metadata.version(lib)
        except metadata.PackageNotFoundError:
            pass
    manifest = {
        "schema": "reproduction_manifest_v1",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git": {"commit": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
                "tags_at_commit": git("tag", "--points-at", "HEAD").splitlines(), "uncommitted": status},
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(), "libraries": libs},
        "tracked_files": [entry(p) for p in sorted(tracked)],
    }
    seen = {e["path"] for e in manifest["tracked_files"]}
    for name, patterns in GROUPS.items():
        files = [p for p in expand(patterns) if p.relative_to(REPO).as_posix() not in seen]
        manifest[name] = [entry(p) for p in files]
        seen.update(e["path"] for e in manifest[name])
        print(f"{name}: {len(files)} files, {sum(e['bytes'] for e in manifest[name]) / 1e6:.1f} MB", flush=True)
    return manifest


def verify() -> int:
    manifest = json.loads(OUT.read_text(encoding="utf-8"))
    bad = 0
    for group in ("tracked_files", *GROUPS):
        for e in manifest[group]:
            p = REPO / e["path"]
            if not p.is_file():
                print(f"missing: {e['path']}"); bad += 1
            elif sha256(p) != e["sha256"]:
                print(f"changed: {e['path']}"); bad += 1
    print(f"{bad} difference(s)")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--verify", action="store_true", help="re-hash the files listed in manifest.json and report differences")
    args = ap.parse_args()
    if args.verify:
        return verify()
    manifest = build()
    OUT.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT.relative_to(REPO)} (commit {manifest['git']['commit'][:7]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
