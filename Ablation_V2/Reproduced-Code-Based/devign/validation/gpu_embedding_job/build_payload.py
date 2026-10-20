from pathlib import Path
import json,sys,tarfile,shutil,importlib.metadata,hashlib
HERE=Path(__file__).resolve().parent
ENGINE=HERE.parent;ROOT=ENGINE.parents[2]
sys.path.insert(0,str(ENGINE))
from reproduction_pipeline import file_hash,digest,fingerprint,write_json
import pyarrow.parquet as pq
runtime=HERE/'runtime';runtime.mkdir(exist_ok=True)
bundle=runtime/'payload';bundle.mkdir(exist_ok=True)
manifest_path=ROOT/'Graduation-Project/Grace-with-filters-v2/[CONTRACT]/datasets/dataset_manifest.json'
source_manifest=json.loads(manifest_path.read_text())
files={};datasets={}
# Small native-Linux staging avoids Parquet/DrvFS allocation pressure. It is
# a verified copy, never a newly downloaded or resplit dataset.
staging=Path.home()/'grace-gpu-payload-input'
staging.mkdir(exist_ok=True)
for dataset in ('devign','reveal'):
 datasets[dataset]={}
 for split in ('train','test','validation'):
  entry=next(x for x in source_manifest['files'] if x['dataset']==dataset and x['split']==split)
  source=manifest_path.parent/entry['path']
  if file_hash(source)!=entry['sha256']:raise ValueError('Pinned parquet hash mismatch')
  native=staging/(dataset+'_'+split+'.parquet')
  if not native.is_file() or file_hash(native)!=entry['sha256']:shutil.copyfile(source,native)
  if file_hash(native)!=entry['sha256']:raise ValueError('Staged parquet hash mismatch')
  wanted=None
  if dataset=='devign' and split=='validation':
   cohort=ROOT/'Graduation-Project/GRACE_ABLATION_BENCHMARK/[src]/input/devign_validation_full_validation/targets.jsonl'
   wanted={}
   with cohort.open() as f:
    for line in f:
     if line.strip():
      row=json.loads(line);wanted[row['record_id']]=row['code_sha256']
  output=bundle/'inputs'/dataset/(split+'.jsonl');output.parent.mkdir(parents=True,exist_ok=True)
  ids=[];observed=set();row_index=0
  with output.open('w',encoding='utf-8',newline='\n') as f:
   for batch in pq.ParquetFile(native).iter_batches(batch_size=32,use_threads=False):
    for raw in batch.to_pylist():
     code=str(raw['func' if dataset=='devign' else 'functionSource'])
     source_id=str(raw['id']) if dataset=='devign' else str(raw['hash'])+'#'+str(row_index)
     rid=f'{dataset}:{split}:{source_id}';row_index+=1
     code_hash=digest(code)
     if wanted is not None and rid not in wanted:continue
     if wanted is not None and wanted[rid]!=code_hash:raise ValueError('Devign cohort code mismatch')
     if rid in observed:raise ValueError('Duplicate canonical record ID')
     observed.add(rid);ids.append((rid,code_hash))
     f.write(json.dumps({'record_id':rid,'code_sha256':code_hash,'code':code},ensure_ascii=False,sort_keys=True)+'\n')
  # Preserve exactly the contracted target ordering, even if a manifest is not
  # in raw parquet order. Train/test and ReVeal use canonical source row order.
  if wanted is not None:
   if observed!=set(wanted):raise ValueError('Devign validation cohort incomplete')
   order=list(wanted)
   if [rid for rid,_ in ids]!=order:
    rows={r['record_id']:r for r in (json.loads(x) for x in output.read_text().splitlines() if x.strip())}
    with output.open('w',encoding='utf-8',newline='\n') as f:
     for rid in order:f.write(json.dumps(rows[rid],ensure_ascii=False,sort_keys=True)+'\n')
    ids=[(rid,rows[rid]['code_sha256']) for rid in order]
  expected=2604 if dataset=='devign' and split=='validation' else entry['rows']
  if len(ids)!=expected:raise ValueError('Canonical row count mismatch')
  rel=str(output.relative_to(bundle));files[rel]=file_hash(output)
  datasets[dataset][split]={'count':len(ids),'identity':fingerprint(ids),'file':rel,'source_parquet_sha256':entry['sha256']}
  print('PACKAGED',dataset,split,len(ids),flush=True)
for source,name in ((ENGINE/'reproduction_pipeline.py','reproduction_pipeline.py'),(HERE/'gpu_worker.py','gpu_worker.py')):
 shutil.copyfile(source,bundle/name);files[name]=file_hash(bundle/name)
ref=Path.home()/'.cache/huggingface/hub/models--Salesforce--codet5-base/refs/main'
if not ref.is_file():raise FileNotFoundError('Pinned local CodeT5 refs/main is missing')
model=ref.parent.parent/'snapshots'/ref.read_text().strip()
weights=sorted([*model.glob('*.bin'),*model.glob('*.safetensors'),*model.glob('config.json'),*model.glob('vocab.json'),*model.glob('merges.txt')])
if not any(p.suffix in ('.bin','.safetensors') for p in weights):raise RuntimeError('Model weights missing')
for p in weights:files['model/'+p.name]=file_hash(p)
for source,name in ((ROOT/'Graduation-Project/STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml','evaluation_contract.yaml'),(manifest_path,'dataset_manifest.json')):
 shutil.copyfile(source,bundle/name);files[name]=file_hash(bundle/name)
manifest={'schema':'grace_gpu_embedding_input_v1','datasets':datasets,'files':files,'checkpoint_revision':ref.read_text().strip(),'embedding_dim':json.loads((model/'config.json').read_text())['d_model'],'source_pipeline_sha256':file_hash(ENGINE/'reproduction_pipeline.py')}
write_json(bundle/'input_manifest.json',manifest)
archive=runtime/'embedding_payload.tar.gz';temporary=runtime/'embedding_payload.tar.gz.tmp'
with tarfile.open(temporary,'w:gz',compresslevel=1,dereference=True) as tar:
 for p in sorted(bundle.rglob('*')):
  if p.is_file():tar.add(p,arcname=str(p.relative_to(bundle)),recursive=False)
 for p in weights:tar.add(p,arcname='model/'+p.name,recursive=False)
temporary.replace(archive)
write_json(runtime/'payload_manifest.json',{'archive':str(archive),'sha256':file_hash(archive),'bytes':archive.stat().st_size,'datasets':datasets})
print('PAYLOAD READY',archive,archive.stat().st_size,flush=True)
