"""Stage 03: build resumable GraphVerb summaries for all prepared units."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
from typing import Any
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grace_v2_core import graphverb
def read(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f: return [json.loads(line) for line in f if line.strip()]
def main() -> int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--units",type=Path,required=True); p.add_argument("--joern-parse",type=Path,required=True); p.add_argument("--output",type=Path,required=True); p.add_argument("--max-units",type=int,default=0); a=p.parse_args()
    if not a.joern_parse.is_file(): raise FileNotFoundError(a.joern_parse)
    done={r["execution_unit_id"] for r in read(a.output)} if a.output.exists() else set(); pending=[r for r in read(a.units) if r["execution_unit_id"] not in done]
    if a.max_units: pending=pending[:a.max_units]
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("a",encoding="utf-8") as f:
        for i,row in enumerate(pending,1):
            graph=graphverb(row["code"],a.joern_parse); f.write(json.dumps({"execution_unit_id":row["execution_unit_id"],"code_hash":row["code_hash"],"graph_verbal":graph,"graph_sha256":hashlib.sha256(graph.encode()).hexdigest()},sort_keys=True)+"\n"); f.flush(); print(f"[{i}/{len(pending)}] {row['execution_unit_id']}",flush=True)
    return 0
if __name__=="__main__": raise SystemExit(main())
