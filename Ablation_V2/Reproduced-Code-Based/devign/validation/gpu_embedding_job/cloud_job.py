"""Run Devign then ReVeal on an authorized T4/L4 and import verified caches."""
from pathlib import Path
from datetime import datetime,timezone
import json,os,subprocess,sys,time,tarfile,traceback,shutil
sys.stdout.reconfigure(encoding='utf-8',errors='replace')
sys.stderr.reconfigure(encoding='utf-8',errors='replace')
HERE=Path(__file__).resolve().parent
RUNTIME=HERE/'runtime';RUNTIME.mkdir(exist_ok=True)
STATE=RUNTIME/'cloud_status.json'
GCLOUD_PY=r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\platform\bundledpython\python.exe'
GCLOUD_ENTRY=r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\lib\gcloud.py'
PROJECT='grace-enhanced'
IMAGE='pytorch-2-9-cu129-ubuntu-2404-nvidia-580-v20261001'
REMOTE='grace-codet5-task'
KEY=RUNTIME/'ssh'/'grace_t4';KEY.parent.mkdir(exist_ok=True)
NAME='grace-codet5-t4-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
resume='--resume' in sys.argv
previous=json.loads(STATE.read_text()) if resume else None
if resume: NAME=previous['instance']
zone=previous['zone'] if resume else None
GPU=previous.get('gpu_kind','T4') if resume else 'T4'
HOSTKEY=previous.get('host_key','SHA256:9do6wBL6Aj0lF3edTDF4rHWvApypi52VVNxJAyNk3Ic') if resume else 'SHA256:9do6wBL6Aj0lF3edTDF4rHWvApypi52VVNxJAyNk3Ic'
owned=False
state={'status':'running','pid':os.getpid(),'started_at':time.time(),'project':PROJECT,'instance':NAME,'machine_type':'g2-standard-4' if GPU=='L4' else 'n1-standard-2','gpu':'1 NVIDIA '+GPU,'gpu_kind':GPU,'host_key':HOSTKEY,'max_run_duration_seconds':10800,'jobs':{d:{'status':'pending'} for d in ('devign','reveal')}}
def save(**update):
 state.update(update,updated_at=time.time())
 tmp=STATE.with_suffix('.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(STATE)
def run(args,timeout=300,check=True):
 print(datetime.now(timezone.utc).isoformat(),'gcloud',' '.join(str(x) for x in args),flush=True)
 p=subprocess.run([GCLOUD_PY,GCLOUD_ENTRY,*map(str,args),'--quiet'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
 if p.stdout:print(p.stdout[-7000:],flush=True)
 if p.stderr:print(p.stderr[-7000:],flush=True)
 if check and p.returncode:raise RuntimeError('gcloud failed: '+p.stderr[-2500:])
 return p

def ssh(command,timeout=300,check=True):
 return run(['compute','ssh',NAME,'--project='+PROJECT,'--zone='+zone,'--ssh-key-file='+str(KEY),'--ssh-flag=-hostkey','--ssh-flag='+HOSTKEY,'--command='+command],timeout,check)
def scp(sources,destination,timeout=1800):
 return run(['compute','scp',*sources,destination,'--project='+PROJECT,'--zone='+zone,'--ssh-key-file='+str(KEY),'--scp-flag=-hostkey','--scp-flag='+HOSTKEY],timeout)
def extract_safely(archive,target):
 target.mkdir(parents=True,exist_ok=True);root=target.resolve()
 with tarfile.open(archive,'r:gz') as tar:
  for entry in tar.getmembers():
   resolved=(target/entry.name).resolve()
   if not resolved.is_relative_to(root) or not entry.isfile() and not entry.isdir():raise ValueError('Unsafe archive entry '+entry.name)
  tar.extractall(target,filter='data')
def main():
 global zone,owned
 save(phase='preflight')
 payload=RUNTIME/'embedding_payload.tar.gz'
 info=json.loads((RUNTIME/'payload_manifest.json').read_text())
 if not payload.is_file():raise FileNotFoundError('Payload missing')
 import hashlib
 def sha(path):
  h=hashlib.sha256()
  with path.open('rb') as f:
   for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
  return h.hexdigest()
 if sha(payload)!=info['sha256']:raise ValueError('Local payload hash mismatch')
 for name in ('setup_vm.sh','run_dataset.sh'):
  if b'\r' in (HERE/name).read_bytes():raise ValueError('Shell script must use LF: '+name)
 save(payload_sha256=info['sha256'],payload_bytes=info['bytes'],phase='creating_vm')
 if resume:
  descriptor=json.loads(run(['compute','instances','describe',NAME,'--project='+PROJECT,'--zone='+zone,'--format=json']).stdout)
  if descriptor.get('labels',{}).get('task')!='grace-codet5':raise RuntimeError('Refusing to resume an unrelated VM')
  owned=True
  if GPU=='L4':
   price=json.loads((RUNTIME/'l4_price_verified.json').read_text())
   if price['usd_per_hour']>1 or price['machine']!='g2-standard-4':raise RuntimeError('L4 price exceeds authorization')
   duration=int(descriptor.get('scheduling',{}).get('maxRunDuration',{}).get('seconds',0))
   if not descriptor['machineType'].endswith('/g2-standard-4') or not 0<duration<=10800:raise RuntimeError('L4 configuration exceeds authorization')
   state['price_usd_per_hour']=price['usd_per_hour']
  accelerators=descriptor.get('guestAccelerators',[])
  attached=len(accelerators)==1 and accelerators[0].get('acceleratorCount')==1 and accelerators[0].get('acceleratorType','').endswith('/nvidia-l4' if GPU=='L4' else '/nvidia-tesla-t4')
  if not attached and GPU=='L4':raise RuntimeError('Expected one L4 on prepared G2 VM')
  if not attached:
   if descriptor['status']!='TERMINATED':run(['compute','instances','stop',NAME,'--project='+PROJECT,'--zone='+zone],timeout=300)
   run(['compute','instances','set-machine-resources',NAME,'--project='+PROJECT,'--zone='+zone,'--accelerator-type=nvidia-tesla-t4','--accelerator-count=1'],timeout=300)
   descriptor['status']='TERMINATED'
  if descriptor['status']!='RUNNING':
   save(phase='waiting_for_t4_capacity',zone=zone)
   for attempt in range(int(os.environ.get('GRACE_CAPACITY_ATTEMPTS','12'))):
    result=run(['compute','instances','start',NAME,'--project='+PROJECT,'--zone='+zone],timeout=600,check=False)
    if result.returncode==0:break
    if 'RESOURCE_POOL_EXHAUSTED' not in result.stderr:raise RuntimeError(result.stderr[-2500:])
    save(capacity_retry=attempt+1)
    time.sleep(30)
   else:raise RuntimeError('T4 capacity unavailable when resuming prepared VM')
  save(zone=zone,phase='waiting_for_ssh',vm_created_at=previous.get('vm_created_at'),resumed_at=time.time())
 else:
  for candidate in ('us-west1-b','us-west1-a','europe-west4-b','europe-west4-c','europe-west4-a','europe-west1-b','europe-west1-c','europe-west1-d'):
   zone=candidate
   result=run(['compute','instances','create',NAME,'--project='+PROJECT,'--zone='+zone,
     '--machine-type=n1-standard-2','--accelerator=type=nvidia-tesla-t4,count=1',
     '--image='+IMAGE,'--image-project=deeplearning-platform-release',
     '--boot-disk-size=100GB','--boot-disk-type=pd-balanced','--maintenance-policy=TERMINATE',
     '--no-restart-on-failure','--max-run-duration=10800s','--instance-termination-action=STOP',
     '--no-service-account','--no-scopes','--metadata=install-nvidia-driver=True',
     '--labels=task=grace-codet5,managed-by=codex','--format=json'],timeout=600,check=False)
   if result.returncode==0:
    owned=True;save(zone=zone,vm_created_at=time.time(),phase='waiting_for_ssh');break
   if not any(x in result.stderr for x in ('ZONE_RESOURCE_POOL_EXHAUSTED','RESOURCE_POOL_EXHAUSTED')):
    raise RuntimeError('Could not create T4 VM: '+result.stderr[-3000:])
  else:raise RuntimeError('T4 capacity unavailable in all checked alternative zones')
 for attempt in range(40):
  try:
   response=ssh('mkdir -p "$HOME/'+REMOTE+'/input" "$HOME/'+REMOTE+'/logs"',timeout=45,check=False)
  except subprocess.TimeoutExpired:
   print('SSH not ready; retrying',flush=True);time.sleep(10);continue
  if response.returncode==0:break
  time.sleep(10)
 else:raise RuntimeError('SSH did not become ready')
 save(phase='uploading_payload')
 remote_ok=False
 if resume:
  check=ssh('cd "$HOME/'+REMOTE+'" && sha256sum embedding_payload.tar.gz',check=False)
  remote_ok=check.returncode==0 and info['sha256'] in check.stdout
 if remote_ok:
  scp([str(HERE/'setup_vm.sh'),str(HERE/'run_dataset.sh')],NAME+':'+REMOTE+'/')
 else:
  scp([str(payload),str(HERE/'setup_vm.sh'),str(HERE/'run_dataset.sh')],NAME+':'+REMOTE+'/')
 verify='cd "$HOME/'+REMOTE+'" && echo "'+info['sha256']+'  embedding_payload.tar.gz" | sha256sum -c - && tar -xzf embedding_payload.tar.gz --no-same-owner -C input'
 ssh(verify,timeout=600)
 if GPU=='L4':
  scp([str(HERE/'gpu_worker.py'),str(RUNTIME/'payload'/'input_manifest.json')],NAME+':'+REMOTE+'/input/')
  ssh('cd "$HOME/'+REMOTE+'" && rm -f logs/devign.exit logs/reveal.exit')
 save(phase='setting_up_cuda')
 setup=ssh('cd "$HOME/'+REMOTE+'" && bash setup_vm.sh > logs/setup.log 2>&1',timeout=1800,check=False)
 if setup.returncode:
  details=ssh('cd "$HOME/'+REMOTE+'"; tail -n 60 logs/setup.log',check=False)
  raise RuntimeError('CUDA setup failed: '+details.stdout[-2500:])
 for dataset in ('devign','reveal'):
  state['jobs'][dataset].update(status='running',started_at=time.time())
  save(phase='encoding_'+dataset,current_dataset=dataset)
  ssh('cd "$HOME/'+REMOTE+'" || exit 1; if [ ! -f logs/'+dataset+'.exit ]; then nohup bash run_dataset.sh '+dataset+' > logs/'+dataset+'.log 2>&1 < /dev/null & echo LAUNCHED; fi',timeout=60)
  deadline=time.monotonic()+7200
  while True:
   for network_attempt in range(4):
    try:
     response=ssh('cd "$HOME/'+REMOTE+'"; if [ -f logs/'+dataset+'.exit ]; then printf "JOB_EXIT="; cat logs/'+dataset+'.exit; else tail -n 3 logs/'+dataset+'.log; fi',timeout=60,check=False)
     if response.returncode==0:break
     print('Progress read failed; retrying',flush=True)
    except subprocess.TimeoutExpired:
     print('Progress read timed out; retrying',flush=True)
    if network_attempt==3:raise RuntimeError('Could not read GPU job progress after four attempts')
    time.sleep(10)
   state['jobs'][dataset]['log_tail']=response.stdout[-3000:];save()
   if 'JOB_EXIT=' in response.stdout:
    code=response.stdout.split('JOB_EXIT=',1)[1].strip().splitlines()[0]
    if code!='0':
     ssh('cd "$HOME/'+REMOTE+'"; tail -n 50 logs/'+dataset+'.log',check=False)
     raise RuntimeError(dataset+' GPU worker failed with code '+code)
    break
   if time.monotonic()>deadline:raise TimeoutError(dataset+' exceeded job time bound')
   time.sleep(30)
  save(phase='downloading_'+dataset)
  downloads=RUNTIME/'downloads';downloads.mkdir(exist_ok=True)
  scp([NAME+':'+REMOTE+'/outputs/'+dataset+'_embeddings.tar.gz',NAME+':'+REMOTE+'/outputs/'+dataset+'_embeddings.tar.json'],str(downloads))
  archive=downloads/(dataset+'_embeddings.tar.gz')
  archive_meta=json.loads((downloads/(dataset+'_embeddings.tar.json')).read_text())
  if sha(archive)!=archive_meta['sha256']:raise ValueError(dataset+' archive transfer hash mismatch')
  target=RUNTIME/'downloaded'/dataset;extract_safely(archive,target)
  save(phase='verifying_and_importing_'+dataset)
  script=str(HERE/'import_results.py');script='/mnt/'+script[0].lower()+'/'+script[3:].replace('\\','/')
  check=subprocess.run(['wsl.exe','-e','python3',script,dataset],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=600)
  print(check.stdout,flush=True)
  if check.returncode:raise RuntimeError('Local cache verification failed: '+check.stderr[-2500:])
  state['jobs'][dataset].update(status='verified_and_imported',completed_at=time.time(),import_report=str(RUNTIME/(dataset+'_import_report.json')));save()
 save(phase='cleaning_up_vm')
 run(['compute','instances','delete',NAME,'--project='+PROJECT,'--zone='+zone,'--delete-disks=boot'],timeout=300)
 owned=False
 save(status='complete',phase='complete',vm_cleanup='deleted_with_boot_disk',completed_at=time.time())
exit_code=0
try:
 main()
except BaseException as exc:
 exit_code=1
 save(status='failed',error_type=type(exc).__name__,error=str(exc)[:3500]);traceback.print_exc()
finally:
 if owned:
  try:
   stopped=run(['compute','instances','stop',NAME,'--project='+PROJECT,'--zone='+zone],timeout=300,check=False)
   save(vm_cleanup='stopped_disk_retained_for_recovery' if stopped.returncode==0 else 'stop_failed_check_console')
  except BaseException as cleanup_error:save(vm_cleanup='stop_failed_check_console',cleanup_error=str(cleanup_error)[:1000])

sys.exit(exit_code)
