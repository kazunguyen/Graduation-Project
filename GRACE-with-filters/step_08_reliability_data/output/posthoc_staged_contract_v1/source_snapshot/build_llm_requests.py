"""Stage 04: join units, fixed demos, and GraphVerb into LLM-only JSONL requests."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
from typing import Any
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grace_v2_core import prompt
def read(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f: return [json.loads(line) for line in f if line.strip()]
def main() -> int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--units",type=Path,required=True); p.add_argument("--retrieval",type=Path,required=True); p.add_argument("--graphverb",type=Path,required=True); p.add_argument("--output",type=Path,required=True); a=p.parse_args()
    units={r["execution_unit_id"]:r for r in read(a.units)}; by_record={r["record_id"]:r for r in units.values()}; retrieval={r["execution_unit_id"]:r for r in read(a.retrieval)}; graphs={r["execution_unit_id"]:r["graph_verbal"] for r in read(a.graphverb)}
    rows=[]
    for unit_id, unit in units.items():
        item=retrieval[unit_id]; demos=[{**item, "code":by_record[item["record_id"]]["code"]} for item in item["demos"]]; text=prompt(unit["code"],graphs[unit_id],demos); rows.append({"request_id":hashlib.sha256(f"{unit['code_hash']}|{item['retrieval_pool_id']}|{hashlib.sha256(text.encode()).hexdigest()}".encode()).hexdigest(),"execution_unit_id":unit_id,"code_hash":unit["code_hash"],"prompt":text,"prompt_sha256":hashlib.sha256(text.encode()).hexdigest(),"retrieval_pool_id":item["retrieval_pool_id"]})
    a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text("".join(json.dumps(r,sort_keys=True)+"\n" for r in sorted(rows,key=lambda x:x["request_id"])),encoding="utf-8"); print(json.dumps({"requests":len(rows),"output":str(a.output)},indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
