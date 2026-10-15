"""Durable sequential validation CPG exports shared by both reproductions."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,json,os,subprocess,sys,time,traceback
HERE=Path(__file__).resolve().parent
RUNS=HERE/'runs'
STATE=RUNS/'cpg_export_status.json'
LOG=RUNS/'cpg_export.log'
def now(): return datetime.now(timezone.utc).isoformat()
def save(state):
 RUNS.mkdir(parents=True,exist_ok=True)
 temporary=STATE.with_suffix('.tmp')
 temporary.write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 temporary.replace(STATE)
def status():
 if not STATE.is_file(): return {'status':'not_started'}
 state=json.loads(STATE.read_text(encoding='utf-8'))
 import psutil
 try:
  p=psutil.Process(state['pid'])
  state['worker_alive']=p.status()!=psutil.STATUS_ZOMBIE and '--worker' in p.cmdline() and any('run_cpg_exports.py' in x for x in p.cmdline())
 except (psutil.NoSuchProcess,psutil.AccessDenied): state['worker_alive']=False
 if LOG.is_file():
  with LOG.open('rb') as f:
   f.seek(max(0,LOG.stat().st_size-5000))
   state['log_tail']=f.read().decode('utf-8',errors='replace').splitlines()[-10:]
 return state
def worker():
 import fcntl
 RUNS.mkdir(parents=True,exist_ok=True)
 lock=(RUNS/'.cpg_export.lock').open('a')
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 from reproduction_pipeline import Pipeline,Config,file_hash
 state={'status':'running','pid':os.getpid(),'started_at':now(),'updated_at':now(),
        'pipeline_sha256':file_hash(HERE/'reproduction_pipeline.py'),'joern_work_dir':os.environ.get('GRACE_JOERN_WORK_DIR','/home/yungn/grace-cpg-work'),
        'jobs':[{'dataset':d,'split':'validation','status':'pending'} for d in ('devign','reveal')]}
 save(state)
 try:
  for job in state['jobs']:
   job.update(status='running',started_at=now())
   state['current_job']=job['dataset']+'/'+job['split'];save(state)
   pipe=Pipeline(Config(dataset=job['dataset'],split=job['split'],workers=1,batch_size=4))
   def progress(update):
    if file_hash(HERE/'reproduction_pipeline.py')!=state['pipeline_sha256']:
     raise RuntimeError('Pipeline source changed during CPG export; restart the worker to keep implementation consistent')
    job.update(update)
    state.update(status='running',updated_at=now());save(state)
   while True:
    try:
     result=pipe.export_cpgs(progress=progress)
     break
    except RuntimeError as exc:
     if not str(exc).startswith('Another reproduction pipeline is running'): raise
     state.update(status='waiting_for_pipeline',updated_at=now());save(state)
     time.sleep(15)
   job.update(result,completed_at=now());save(state)
  state.update(status='complete',completed_at=now(),updated_at=now());save(state)
 except BaseException as exc:
  state.update(status='failed',error_type=type(exc).__name__,error=str(exc)[:2000],updated_at=now())
  for job in state['jobs']:
   if job['status']=='running': job['status']='failed'
  save(state);traceback.print_exc();raise
 finally: lock.close()
def main():
 action=sys.argv[1] if len(sys.argv)>1 else 'status'
 if os.name=='nt':
  script=str(Path(__file__).resolve());script='/mnt/'+script[0].lower()+'/'+script[3:].replace('\\','/')
  inside='start-inside' if action=='start' else action
  p=subprocess.run(['wsl.exe','-e','python3',script,inside],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
  print(p.stdout)
  if p.returncode: print(p.stderr[-3000:])
  sys.exit(p.returncode)
 if action=='--worker': worker()
 elif action in ('start','start-inside'):
  prior=status()
  if prior.get('worker_alive'): print(json.dumps(prior,ensure_ascii=False,indent=2));return
  RUNS.mkdir(parents=True,exist_ok=True)
  with LOG.open('ab',buffering=0) as f:
   p=subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve()),'--worker'],cwd=HERE.parents[2],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
  print(json.dumps({'launched_pid':p.pid,'status_path':str(STATE),'log_path':str(LOG)},indent=2))
 elif action=='status': print(json.dumps(status(),ensure_ascii=False,indent=2))
 else: raise SystemExit('Use start or status')
if __name__=='__main__': main()
