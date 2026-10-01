"""Stage 06: validate response coverage and expand parsed binary predictions.

An LLM transport success is not a prediction success.  Responses without a
binary parsed label are rejected before the old prediction file is touched so
the LLM runner can resume just those requests.
"""
from __future__ import annotations
import argparse, json, os, tempfile
from pathlib import Path
from typing import Any
def read(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f: return [json.loads(line) for line in f if line.strip()]
def main() -> int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--units",type=Path,required=True); p.add_argument("--responses",type=Path,required=True,help="Response directory or one JSONL file."); p.add_argument("--output",type=Path,required=True); a=p.parse_args()
    units=read(a.units); files=[a.responses] if a.responses.is_file() else sorted(a.responses.glob("responses*.jsonl")); responses={r["execution_unit_id"]:r for f in files for r in read(f) if r.get("execution_unit_id")}
    missing=[r["execution_unit_id"] for r in units if r["execution_unit_id"] not in responses]
    if missing: raise ValueError(f"Missing {len(missing)} unit responses; do not produce partial predictions.")
    invalid=[r["execution_unit_id"] for r in units if responses[r["execution_unit_id"]].get("status") != "ok" or responses[r["execution_unit_id"]].get("prediction") not in (0,1)]
    if invalid: raise ValueError(f"Found {len(invalid)} non-binary or failed responses; resume the LLM caller before parsing. Example units: {invalid[:5]}")
    rows=[]
    for unit in units:
        response=responses[unit["execution_unit_id"]]
        for record_id in unit["member_record_ids"]: rows.append({"record_id":record_id,"execution_unit_id":unit["execution_unit_id"],"code_hash":unit["code_hash"],"split":unit["split"],"target":unit["target"],"prediction":response["prediction"],"status":response["status"]})
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=a.output.parent, delete=False) as handle:
        for row in sorted(rows,key=lambda x:x["record_id"]): handle.write(json.dumps(row,sort_keys=True)+"\n")
        temporary=Path(handle.name)
    os.replace(temporary,a.output); print(json.dumps({"raw_predictions":len(rows),"output":str(a.output)},indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
