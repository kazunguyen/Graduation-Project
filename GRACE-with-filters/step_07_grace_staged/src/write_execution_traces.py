"""Write one provenance-complete execution trace per staged GRACE unit."""
from __future__ import annotations
import argparse, hashlib, json, os, tempfile
from pathlib import Path
def read(p:Path):
 with p.open(encoding="utf8") as f:return [json.loads(x) for x in f if x.strip()]
def sha(p:Path):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for c in iter(lambda:f.read(1048576),b""):h.update(c)
 return h.hexdigest()
def key(code,version,pool,prompt):return hashlib.sha256(f"{code}|{version}|{pool}|{prompt}".encode()).hexdigest()
def main():
 p=argparse.ArgumentParser(description=__doc__)
 for n in ("contract","units","retrieval","graphverb","requests","responses","output"):p.add_argument("--"+n,type=Path,required=True)
 a=p.parse_args(); cpath=a.contract.resolve(); c=json.loads(cpath.read_text(encoding="utf8")); version=c["grace_version"]; chash=sha(cpath)
 u={x["execution_unit_id"]:x for x in read(a.units)}; r={x["execution_unit_id"]:x for x in read(a.retrieval)}; g={x["execution_unit_id"]:x for x in read(a.graphverb)}; q={x["execution_unit_id"]:x for x in read(a.requests)}
 fs=[a.responses] if a.responses.is_file() else sorted(a.responses.glob("responses*.jsonl")); s={x["execution_unit_id"]:x for f in fs for x in read(f)}
 if any(set(x)!=set(u) for x in (r,g,q,s)):raise ValueError("Artifact coverage mismatch.")
 out=[]
 for uid in sorted(u):
  x,d,gr,req,res=u[uid],r[uid],g[uid],q[uid],s[uid]
  if req.get("execution_contract_sha256")!=chash or req.get("grace_version")!=version or res.get("cache_key")!=req.get("cache_key"):raise ValueError(f"Provenance mismatch: {uid}")
  if req["cache_key"]!=key(x["code_hash"],version,d["retrieval_pool_id"],req["prompt_sha256"]):raise ValueError(f"Invalid cache key: {uid}")
  scores=[float(z["score"]) for z in d["demos"]]
  out.append({"record_id":x["record_id"],"code_hash":x["code_hash"],"execution_unit_id":uid,"member_record_ids":x["member_record_ids"],"fold_id":x.get("oof_fold"),"grace_version":version,"execution_contract_sha256":chash,"execution_status":res.get("status"),"prediction":res.get("prediction"),"cache_key":req["cache_key"],"retrieval":{"pool_id":d["retrieval_pool_id"],"top_k":d["demos"],"top1_top2_margin":scores[0]-scores[1] if len(scores)>1 else None,"graph_sha256":gr.get("graph_sha256")},"llm":{"model":c["llm"]["model"],"prompt_hash":req["prompt_sha256"],"raw_response_hash":res.get("response_sha256")},"timing":{"latency_ms":res.get("latency_ms")},"error":res.get("error")})
 a.output.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile("w",encoding="utf8",dir=a.output.parent,delete=False) as f:
  for x in out:f.write(json.dumps(x,sort_keys=True)+"\n")
  tmp=Path(f.name)
 os.replace(tmp,a.output);print(json.dumps({"traces":len(out),"contract_sha256":chash,"output":str(a.output)},indent=2))
if __name__=="__main__":main()
