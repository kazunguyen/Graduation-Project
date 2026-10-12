"""Stage 04: join units, fixed demos, and GraphVerb into LLM-only JSONL requests."""
from __future__ import annotations
import argparse, hashlib, json, os, sys, tempfile
from pathlib import Path
from typing import Any
sys.path.insert(0, str(Path(__file__).resolve().parent))
from grace_v2_core import prompt
def read(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f: return [json.loads(line) for line in f if line.strip()]
def file_sha256(path: Path) -> str:
    digest=hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()
def main() -> int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--units",type=Path,required=True); p.add_argument("--retrieval",type=Path,required=True); p.add_argument("--graphverb",type=Path,required=True); p.add_argument("--output",type=Path,required=True); p.add_argument("--execution-contract",type=Path,required=True); a=p.parse_args()
    contract_path=a.execution_contract.resolve(); contract=json.loads(contract_path.read_text(encoding="utf-8"))
    if contract.get("contract_version")!="grace_staged_execution_contract_v1": raise ValueError("Expected a pre-run staged execution contract.")
    grace_version=str(contract["grace_version"]); contract_hash=file_sha256(contract_path)
    units={r["execution_unit_id"]:r for r in read(a.units)}; by_record={r["record_id"]:r for r in units.values()}; retrieval={r["execution_unit_id"]:r for r in read(a.retrieval)}; graphs={r["execution_unit_id"]:r["graph_verbal"] for r in read(a.graphverb)}
    rows=[]
    for unit_id, unit in units.items():
        item=retrieval[unit_id]; demos=[{**item, "code":by_record[item["record_id"]]["code"]} for item in item["demos"]]; text=prompt(unit["code"],graphs[unit_id],demos); prompt_hash=hashlib.sha256(text.encode()).hexdigest(); cache_key=hashlib.sha256(f"{unit['code_hash']}|{grace_version}|{item['retrieval_pool_id']}|{prompt_hash}".encode()).hexdigest(); rows.append({"request_id":hashlib.sha256(f"{unit['code_hash']}|{item['retrieval_pool_id']}|{prompt_hash}".encode()).hexdigest(),"execution_unit_id":unit_id,"code_hash":unit["code_hash"],"prompt":text,"prompt_sha256":prompt_hash,"retrieval_pool_id":item["retrieval_pool_id"],"grace_version":grace_version,"execution_contract_sha256":contract_hash,"cache_key":cache_key})
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=a.output.parent,delete=False) as handle:
        for row in sorted(rows,key=lambda x:x["request_id"]): handle.write(json.dumps(row,sort_keys=True)+"\n")
        temporary=Path(handle.name)
    os.replace(temporary,a.output); print(json.dumps({"requests":len(rows),"grace_version":grace_version,"execution_contract_sha256":contract_hash,"output":str(a.output)},indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
