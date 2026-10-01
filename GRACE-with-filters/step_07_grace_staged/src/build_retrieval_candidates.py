"""Stage 02: materialize the frozen four GRACE demos for every unit."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
from typing import Any
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from retrieval_core import make_retriever  # frozen V2 BGE + BM25 + SimSBT weighted-RRF/MMR logic

def read(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f: return [json.loads(line) for line in f if line.strip()]
def write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows: f.write(json.dumps(row, sort_keys=True) + "\n")
def digest(rows: list[dict[str, Any]]) -> str:
    return hashlib.sha256("|".join(sorted(row["code_hash"] for row in rows)).encode()).hexdigest()

def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--units", type=Path, required=True); p.add_argument("--bge-vectors", type=Path, required=True)
    p.add_argument("--simsbt", type=Path, required=True); p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(); units = read(a.units); vectors = np.load(a.bge_vectors, mmap_mode="r")
    sbt = {row["record_id"]: str(row.get("simsbt", "")) for row in read(a.simsbt)}
    codes = {row["record_id"]: row["code"] for row in units}; train = [row for row in units if row["split"] == "train"]
    if any(row["record_id"] not in sbt for row in units): raise ValueError("SimSBT artifact does not cover every unit.")
    output: list[dict[str, Any]] = []
    def emit(queries: list[dict[str, Any]], pool: list[dict[str, Any]]) -> None:
        retrieve, pool_id = make_retriever(pool, vectors, codes, sbt), digest(pool)
        for query in queries:
            demos = retrieve(query)
            output.append({"execution_unit_id": query["execution_unit_id"], "code_hash": query["code_hash"], "retrieval_pool_id": pool_id, "demos": [{key: demo[key] for key in ("record_id", "label", "score")} for demo in demos]})
    for fold in range(5):
        emit([row for row in train if row["oof_fold"] == fold], [row for row in train if row["oof_fold"] != fold])
    emit([row for row in units if row["split"] != "train"], train)
    write(a.output, sorted(output, key=lambda row: row["execution_unit_id"])); print(json.dumps({"units": len(units), "output": str(a.output)}, indent=2)); return 0
if __name__ == "__main__": raise SystemExit(main())
