"""Retry the prepared T4 VM without charging for an idle GPU; finish the full job."""
from pathlib import Path
import json,os,subprocess,sys,time,traceback
HERE=Path(__file__).resolve().parent
RUNTIME=HERE/'runtime'
STATE=RUNTIME/'cloud_status.json'
QUEUE=RUNTIME/'queue_status.json'
def save(status,**extra):
 value={'status':status,'pid':os.getpid(),'updated_at':time.time(),**extra}
 tmp=QUEUE.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8');tmp.replace(QUEUE)
deadline=time.monotonic()+6*3600
attempt=0
while time.monotonic()<deadline:
 state=json.loads(STATE.read_text())
 if state.get('status')=='complete':save('complete',jobs=state['jobs']);break
 attempt+=1
 save('running_attempt',attempt=attempt,instance=state['instance'])
 env=dict(os.environ,GRACE_CAPACITY_ATTEMPTS='1')
 with (RUNTIME/'controller.log').open('ab',buffering=0) as out,(RUNTIME/'controller.err.log').open('ab',buffering=0) as err:
  child=subprocess.Popen([sys.executable,'-u',str(HERE/'cloud_job.py'),'--resume'],cwd=HERE.parents[3],stdout=out,stderr=err,env=env)
 save('running_attempt',attempt=attempt,child_pid=child.pid,instance=state['instance'])
 child.wait()
 state=json.loads(STATE.read_text())
 if state.get('status')=='complete':save('complete',jobs=state['jobs']);break
 if 'T4 capacity unavailable' not in state.get('error',''):
  save('failed',attempt=attempt,error=state.get('error','Unknown failure'));break
 next_retry=time.time()+300
 state.update(status='queued_waiting_for_t4',phase='queued_capacity_retry',next_retry_at=next_retry,queue_pid=os.getpid())
 tmp=STATE.with_suffix('.tmp');tmp.write_text(json.dumps(state,indent=2)+'\n',encoding='utf-8');tmp.replace(STATE)
 save('waiting_capacity',attempt=attempt,next_retry_at=next_retry,instance=state['instance'],vm_state='stopped_boot_disk_retained')
 print('No T4 capacity; stopped VM preserved. Next attempt in 5 minutes.',flush=True)
 time.sleep(300)
else:save('capacity_wait_expired',wait_limit_hours=6)
