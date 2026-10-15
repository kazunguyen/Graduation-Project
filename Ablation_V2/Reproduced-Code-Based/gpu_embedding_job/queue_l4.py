"""Wait for the already submitted L4 request, then run the authorized workflow."""
from pathlib import Path
import json,subprocess,sys,time,os
HERE=Path(__file__).resolve().parent
R=HERE/'runtime';STATE=R/'cloud_status.json'
PY=r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\platform\bundledpython\python.exe'
GC=r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\lib\gcloud.py'
OP='operation-1791933930022-65dc1215c2567-863bcb01-b1679cbb'
def save(**update):
 s=json.loads(STATE.read_text());s.update(update,updated_at=time.time());t=STATE.with_suffix('.tmp');t.write_text(json.dumps(s,indent=2));t.replace(STATE)
def command(args):
 p=subprocess.run([PY,GC,*args,'--project=grace-enhanced','--zone=europe-west4-b','--quiet'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=60)
 if p.returncode:raise RuntimeError(p.stderr[-2000:])
 return json.loads(p.stdout)
try:
 deadline=time.monotonic()+7500
 save(status='queued_waiting_for_l4',phase='waiting_for_l4_capacity',queue_pid=os.getpid())
 while True:
  op=command(['compute','operations','describe',OP,'--format=json'])
  print(time.time(),op.get('status'),flush=True)
  if op.get('status')=='DONE':
   if op.get('error'):raise RuntimeError(json.dumps(op['error']))
   vm=command(['compute','instances','describe','grace-codet5-l4-20261014','--format=json'])
   if vm.get('status')!='RUNNING':raise RuntimeError('L4 request finished but VM is '+vm.get('status','unknown'))
   if vm.get('labels',{}).get('task')!='grace-codet5':raise RuntimeError('Unrelated VM')
   break
  if time.monotonic()>deadline:raise TimeoutError('L4 provisioning request exceeded two-hour wait plus margin')
  time.sleep(30)
 save(status='running',phase='l4_allocated',vm_allocated_at=time.time())
 result=subprocess.run([PY,str(HERE/'cloud_job.py'),'--resume'])
 sys.exit(result.returncode)
except Exception as exc:
 save(status='failed',phase='l4_capacity_request_failed',error=str(exc)[:3500]);raise
