"""Read-only import audit of existing WSL Python environments."""
from pathlib import Path
import json,os,subprocess,sys,time
HERE=Path(__file__).resolve().parent
SKIP={'.git','node_modules','shared_cache','.cache','tools','cpg','pdg','joern','joern_repair','repair_joern_v2','__pycache__','hf','Code-CPG','Code-GraphVerb','datasets','site-packages','lib','lib64','include','share'}
interpreters={'/usr/bin/python3'}
for root in (Path.home(),Path('/mnt/c/MY-FILES'),Path('/opt')):
 if not root.is_dir(): continue
 root_depth=len(root.parts)
 for directory,dirs,files in os.walk(root,onerror=lambda e:None):
  path=Path(directory)
  if 'pyvenv.cfg' in files:
   interpreters.add(str(path/'bin/python'))
   dirs[:]=[]
   continue
  dirs[:]=[d for d in dirs if d not in SKIP and len(path.parts)-root_depth<7]
for root in (Path.home()/'.local/share/jupyter/kernels',Path('/usr/local/share/jupyter/kernels'),Path('/usr/share/jupyter/kernels')):
 if root.is_dir():
  for config in root.glob('*/kernel.json'):
   try:
    argv=json.loads(config.read_text()).get('argv',[])
    if argv and argv[0].startswith('/') and 'python' in Path(argv[0]).name:
     interpreters.add(argv[0])
   except (ValueError,OSError): pass
for root in (Path.home()/'miniconda3',Path.home()/'anaconda3',Path('/opt/conda')):
 if (root/'bin/python').is_file(): interpreters.add(str(root/'bin/python'))
 if (root/'envs').is_dir():
  interpreters.update(str(p) for p in (root/'envs').glob('*/bin/python'))
probe=r'''
import importlib,importlib.metadata,json,sys,time
checks=[('numpy','import numpy'),('PyYAML','import yaml'),('pyarrow','import pyarrow.parquet'),('torch','import torch'),('transformers','from transformers import AutoModelForSeq2SeqLM, RobertaTokenizer'),('scikit-learn','from sklearn.manifold import TSNE'),('rapidfuzz','from rapidfuzz.distance import Levenshtein'),('google-genai','from google import genai; from google.genai import types'),('google-auth','import google.auth; from google.auth.transport.requests import Request'),('psutil','import psutil'),('ipykernel','import ipykernel')]
print(json.dumps({'python':sys.executable,'python_version':sys.version.split()[0]}),flush=True)
for distribution,statement in checks:
 begin=time.perf_counter()
 try:
  exec(statement,globals())
  item={'package':distribution,'ok':True,'version':importlib.metadata.version(distribution)}
 except Exception as exc:
  item={'package':distribution,'ok':False,'error_type':type(exc).__name__,'error':str(exc)[:900]}
 item['seconds']=round(time.perf_counter()-begin,3)
 print(json.dumps(item),flush=True)
'''
report={'scope':'Ubuntu WSL: home, /mnt/c/MY-FILES, /opt (depth 7, large data/tool/cache folders pruned), Jupyter kernels, common conda locations','environments':[]}
for interpreter in sorted(interpreters):
 result={'interpreter':interpreter,'exists':Path(interpreter).is_file()}
 if not result['exists']:
  report['environments'].append(result);print(json.dumps(result),flush=True);continue
 print('AUDITING '+interpreter,flush=True)
 environment=dict(os.environ,HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTHONDONTWRITEBYTECODE='1')
 start=time.perf_counter()
 process=subprocess.Popen([interpreter,'-u','-c',probe],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=environment)
 try:
  output,error=process.communicate(timeout=150)
  result['exit_code']=process.returncode
 except subprocess.TimeoutExpired:
  process.kill();output,error=process.communicate()
  result['timeout_seconds']=150
 rows=[]
 for line in output.splitlines():
  try: rows.append(json.loads(line))
  except ValueError: pass
 result.update(checks=rows,elapsed_seconds=round(time.perf_counter()-start,3))
 packages=[r for r in rows if 'package' in r]
 result['all_required_imports_ok']=len(packages)==11 and all(r['ok'] for r in packages) and result.get('exit_code')==0
 if error.strip():result['stderr_tail']=error[-1600:]
 report['environments'].append(result)
 print(json.dumps(result,ensure_ascii=False),flush=True)
 out=HERE/'runs'/'wsl_environment_import_audit.json';out.parent.mkdir(exist_ok=True)
 temporary=out.with_suffix('.tmp');temporary.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');temporary.replace(out)
print('REPORT '+str(out),flush=True)
