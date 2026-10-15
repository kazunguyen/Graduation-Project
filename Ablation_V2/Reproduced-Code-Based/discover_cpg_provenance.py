from pathlib import Path
from collections import Counter
import json,sys,shutil
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base))
from reproduction_pipeline import Pipeline,Config,iter_jsonl,digest,file_hash
report={}
for dataset,split in (('devign','validation'),('devign','test'),('reveal','validation'),('reveal','test')):
 pipe=Pipeline(Config(dataset=dataset,split=split))
 targets,_=pipe.load_rows()
 path=pipe.paths['cpg']
 stats=Counter(); examples=[]
 if path.is_file():
  for row in iter_jsonl(path):
   stats['index_rows']+=1
   stats['missing_source_cpg']+=not bool(row.get('source_cpg'))
   stats['empty_node_edge_payload']+=not bool(row.get('nodes')) and not bool(row.get('edges'))
 for t in targets:
  card=path.parent/'cpg'/digest(t['record_id'])[:24]
  binary=card/'target.bin'; source=card/'target.c'
  if binary.is_file():
   stats['binary_at_deterministic_card']+=1
   if source.is_file() and file_hash(source)==t['code_sha256']:
    stats['binary_with_exact_source']+=1
    if len(examples)<2: examples.append({'record_id':t['record_id'],'binary':str(binary),'bytes':binary.stat().st_size})
 report[dataset+'/'+split]={'target_count':len(targets),'index':str(path),'stats':dict(stats),'examples':examples}
 print(dataset,split,json.dumps(report[dataset+'/'+split]),flush=True)
 del targets,pipe
report['disk_free_gib']=shutil.disk_usage(base).free/1024**3
out=base/'runs'/'cpg_provenance_discovery.json'; out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('report',out,flush=True)
