"""Freeze staged GRACE source/configuration before any Stage 07 request exists."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, tempfile
from datetime import datetime, timezone
from pathlib import Path

FILES=("prepare_units.py","retrieval_core.py","build_retrieval_candidates.py","grace_v2_core.py","build_llm_requests.py","run_llm_requests.py","parse_predictions.py","write_execution_traces.py")
def digest(path:Path)->str:
 h=hashlib.sha256()
 with path.open("rb") as f:
  for c in iter(lambda:f.read(1048576),b""): h.update(c)
 return h.hexdigest()
def write(path:Path,value:dict)->None:
 path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile("w",encoding="utf8",dir=path.parent,delete=False) as f:
  json.dump(value,f,indent=2,sort_keys=True); f.write("\n"); tmp=Path(f.name)
 os.replace(tmp,path)
def main()->int:
 p=argparse.ArgumentParser(description=__doc__); p.add_argument("--output-dir",type=Path,required=True); p.add_argument("--grace-version",default="grace_staged_graphverb_bge_bm25_simsbt_v1"); p.add_argument("--llm-model",default="publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas"); a=p.parse_args()
 out=a.output_dir.resolve()
 if out.exists(): raise FileExistsError(f"Contract already exists: {out}; use a new run directory.")
 src=Path(__file__).resolve().parent; sources={name:src/name for name in FILES}
 if missing:=[str(x) for x in sources.values() if not x.is_file()]: raise FileNotFoundError(", ".join(missing))
 out.mkdir(parents=True); frozen={}
 for name,path in sources.items():
  target=out/"source_snapshot"/name; target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(path,target); frozen[name]={"sha256":digest(path),"snapshot":str(target.relative_to(out))}
 fingerprint=hashlib.sha256("\n".join(f"{k}:{frozen[k]['sha256']}" for k in sorted(frozen)).encode()).hexdigest()
 contract={"contract_version":"grace_staged_execution_contract_v1","created_at_utc":datetime.now(timezone.utc).isoformat(),"frozen_before_stage":"01_prepare_units","grace_version":a.grace_version,"implementation_source_fingerprint":fingerprint,"sources":frozen,"implementation":{"graph_representation":"GraphVerb","retrieval_top_k":4},"llm":{"provider":"Vertex AI","location":"global","model":a.llm_model,"temperature":0.0,"max_output_tokens":1500},"cache":{"canonical_string":"{code_hash}|{grace_version}|{retrieval_pool_id}|{prompt_hash}","hash_algorithm":"sha256"}}
 path=out/"contract"/"grace_execution_contract.json"; write(path,contract); print(json.dumps({"contract":str(path),"grace_version":a.grace_version,"source_fingerprint":fingerprint},indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
