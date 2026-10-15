"""GPU-only worker; reuses the exact encoding implementation from the project."""
from pathlib import Path
import argparse,json,os,sys,time,tarfile,traceback,importlib.metadata
os.environ.setdefault('HF_HUB_OFFLINE','1')
os.environ.setdefault('TRANSFORMERS_OFFLINE','1')
os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG',':4096:8')
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from reproduction_pipeline import Pipeline,Config,file_hash,identity,read_jsonl,write_json,fingerprint

def main():
 parser=argparse.ArgumentParser();parser.add_argument('dataset',choices=('devign','reveal'));args=parser.parse_args()
 dataset=args.dataset
 manifest=json.loads((HERE/'input_manifest.json').read_text())
 for relative,expected in manifest['files'].items():
  if file_hash(HERE/relative)!=expected:raise ValueError('Payload hash mismatch: '+relative)
 import numpy as np
 import torch
 if not torch.cuda.is_available():raise RuntimeError('CUDA is unavailable; refusing CPU fallback on rented GPU VM')
 name=torch.cuda.get_device_name(0)
 if not any(gpu in name for gpu in ('T4','L4')):raise RuntimeError('Expected authorized T4 or L4, got '+name)
 torch.set_default_dtype(torch.float32)
 torch.backends.cuda.matmul.allow_tf32=False
 torch.backends.cudnn.allow_tf32=False
 torch.set_num_threads(4)
 out=HERE.parent/'outputs'/dataset;out.mkdir(parents=True,exist_ok=True)
 status_path=out/'status.json'
 state={'status':'running','dataset':dataset,'started_at':time.time(),'gpu':name,'source_pipeline_sha256':file_hash(HERE/'reproduction_pipeline.py'),'dtype':'float32','batch_size':16,'splits':{},'runtime':{p:importlib.metadata.version(p) for p in ('torch','numpy','transformers')}}
 write_json(status_path,state)
 try:
  train=read_jsonl(HERE/'inputs'/dataset/'train.jsonl')
  for split in ('test','validation'):
   targets=read_jsonl(HERE/'inputs'/dataset/(split+'.jsonl'))
   for role,rows in (('train',train),(split,targets)):
    info=manifest['datasets'][dataset][role]
    if len(rows)!=info['count'] or identity(rows)!=info['identity'] or len({r['record_id'] for r in rows})!=len(rows):raise ValueError('Cohort identity mismatch '+dataset+'/'+role)
    for row in rows:
     from reproduction_pipeline import digest
     if digest(row['code'])!=row['code_sha256']:raise ValueError('Code hash mismatch')
   pipe=Pipeline.__new__(Pipeline)
   pipe.cfg=Config(dataset=dataset,split=split,root=HERE,model_dir=str(HERE/'model'),batch_size=16,workers=1)
   pipe.cache=out/'shared_cache'
   state['phase']='encode_'+split;write_json(status_path,state)
   vectors,meta=pipe.encode(targets,train)
   if vectors.dtype!=np.float32 or not np.isfinite(vectors).all():raise ValueError('Invalid exported vectors')
   state['splits'][split]={'target_count':len(targets),'train_count':len(train),'vector_manifest':meta,'completed_at':time.time()}
   del vectors
   write_json(status_path,state)
  files={str(p.relative_to(out)):file_hash(p) for p in (out/'shared_cache'/'codet5').iterdir() if p.is_file() and not p.name.endswith('.partial.npy')}
  if len([p for p in files if p.endswith('.npy')])!=3:raise ValueError('Expected exactly train/test/validation vector caches')
  state.update(status='complete',completed_at=time.time(),files=files,input_manifest_sha256=file_hash(HERE/'input_manifest.json'))
  write_json(status_path,state)
  archive=out.parent/(dataset+'_embeddings.tar.gz')
  temporary=archive.with_suffix('.tmp')
  with tarfile.open(temporary,'w:gz',compresslevel=1) as tar:
   for p in sorted(out.rglob('*')):
    if p.is_file() and not p.name.endswith('.partial.npy'):tar.add(p,arcname=str(p.relative_to(out)),recursive=False)
  temporary.replace(archive)
  write_json(archive.with_suffix('.json'),{'dataset':dataset,'sha256':file_hash(archive),'bytes':archive.stat().st_size})
  print('COMPLETE '+dataset,flush=True)
 except BaseException as exc:
  state.update(status='failed',error_type=type(exc).__name__,error=str(exc)[:2000],failed_at=time.time());write_json(status_path,state);raise
if __name__=='__main__':main()
