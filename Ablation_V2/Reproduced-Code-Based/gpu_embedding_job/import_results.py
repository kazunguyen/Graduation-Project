"""Validate and publish GPU caches into the shared local Code/Paper cache."""
from pathlib import Path
import argparse,json,shutil,sys,time
import numpy as np
from itertools import zip_longest
import fcntl
HERE=Path(__file__).resolve().parent;ENGINE=HERE.parent
sys.path.insert(0,str(ENGINE))
from reproduction_pipeline import file_hash,fingerprint,read_jsonl,iter_jsonl,write_json
p=argparse.ArgumentParser();p.add_argument('dataset',choices=('devign','reveal'));args=p.parse_args();dataset=args.dataset
result=HERE/'runtime'/'downloaded'/dataset
state=json.loads((result/'status.json').read_text(encoding='utf-8-sig'))
manifest=json.loads((HERE/'runtime'/'payload'/'input_manifest.json').read_text())
if state['status']!='complete' or state['dataset']!=dataset:raise ValueError('GPU job did not complete')
if state['source_pipeline_sha256']!=manifest['source_pipeline_sha256']:raise ValueError('GPU source code drift')
if state['input_manifest_sha256']!=file_hash(HERE/'runtime'/'payload'/'input_manifest.json'):raise ValueError('GPU input manifest drift')
for name,expected in state['files'].items():
 if file_hash(result/name)!=expected:raise ValueError('Returned artifact hash mismatch '+name)
checkpoint={name.split('/',1)[1]:sha for name,sha in manifest['files'].items() if name.startswith('model/')}
validated=[]
for role in ('train','test','validation'):
 info=manifest['datasets'][dataset][role]
 spec={'rows':info['identity'],'checkpoint':checkpoint,'architecture':'T5Encoder','pooling':'masked_mean','max_length':512,'seed':42}
 key=fingerprint(spec);source=result/'shared_cache'/'codet5'/(key+'.npy')
 meta=json.loads(source.with_suffix('.json').read_text())
 if meta.get('device')!='cuda':raise ValueError('Result was not encoded on CUDA')
 if meta['spec']!=spec or meta['sha256']!=file_hash(source):raise ValueError('Vector manifest mismatch '+role)
 vectors=np.load(source,allow_pickle=False,mmap_mode='r')
 if vectors.shape!=(info['count'],manifest['embedding_dim']) or vectors.dtype!=np.float32:raise ValueError('Vector shape/dtype mismatch '+role)
 for start in range(0,len(vectors),1024):
  if not np.isfinite(vectors[start:start+1024]).all():raise ValueError('Non-finite embeddings')
 count=0
 for returned,original in zip_longest(iter_jsonl(source.with_suffix('.index.jsonl')),iter_jsonl(HERE/'runtime'/'payload'/info['file'])):
  if returned is None or original is None or returned!={k:original[k] for k in ('record_id','code_sha256')}:
   raise ValueError('Vector ID/code-hash ordering mismatch '+role)
  count+=1
 if count!=info['count']:raise ValueError('Vector index count mismatch '+role)
 validated.append({'role':role,'key':key,'count':info['count'],'sha256':meta['sha256']})
 del vectors
cache=ENGINE/'shared_cache'/'codet5';cache.mkdir(parents=True,exist_ok=True)
lock=(ENGINE/'shared_cache'/'.pipeline.lock').open('a+b')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
for item in validated:
 for suffix in ('.npy','.json','.index.jsonl'):
  source=result/'shared_cache'/'codet5'/(item['key']+suffix);target=cache/source.name
  if target.is_file() and file_hash(target)==file_hash(source):continue
  if target.is_file():
   backup=HERE/'runtime'/'prior_cache'/dataset;backup.mkdir(parents=True,exist_ok=True)
   shutil.copyfile(target,backup/target.name)
  tmp=target.with_suffix(target.suffix+'.gpu.tmp');shutil.copyfile(source,tmp)
  if file_hash(tmp)!=file_hash(source):raise ValueError('Published copy differs')
  tmp.replace(target)
report={'status':'verified_and_imported','dataset':dataset,'gpu':state['gpu'],'runtime':state['runtime'],'caches':validated,'cache_directory':str(cache),'verified_at':time.time()}
write_json(HERE/'runtime'/(dataset+'_import_report.json'),report)
print(json.dumps(report,ensure_ascii=False),flush=True)
