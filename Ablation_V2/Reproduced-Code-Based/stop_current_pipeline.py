from pathlib import Path
import json,os,signal,time
import psutil
base=Path(__file__).resolve().parent
for name,script in [('cpg_export_status.json','run_cpg_exports.py'),('batch_status.json','run_batch.py')]:
 path=base/'runs'/name
 if not path.is_file(): continue
 state=json.loads(path.read_text(encoding='utf-8'))
 try:
  proc=psutil.Process(state['pid'])
  cmd=proc.cmdline()
  if '--worker' not in cmd or not any(x.endswith('/Reproduced-Code-Based/'+script) for x in cmd):
   print(name, 'no matching live worker',flush=True)
   continue
  children=proc.children(recursive=True)
  print('Stopping',script,'pid',proc.pid,'children',[p.pid for p in children],flush=True)
  if os.getpgid(proc.pid)==proc.pid:
   os.killpg(proc.pid,signal.SIGINT)
  else:
   proc.send_signal(signal.SIGINT)
   for child in children:
    try: child.send_signal(signal.SIGINT)
    except psutil.NoSuchProcess: pass
  _,alive=psutil.wait_procs([proc,*children],timeout=5)
  for item in alive:
   try:
    if item.status()!=psutil.STATUS_ZOMBIE: item.terminate()
   except psutil.NoSuchProcess: pass
  _,alive=psutil.wait_procs(alive,timeout=3)
  for item in alive:
   try:
    if item.status()!=psutil.STATUS_ZOMBIE: item.kill()
   except psutil.NoSuchProcess: pass
  live=[]
  for item in [proc,*children]:
   try:
    if item.is_running() and item.status()!=psutil.STATUS_ZOMBIE: live.append(item.pid)
   except psutil.NoSuchProcess: pass
  print('Remaining live owned processes:',live,flush=True)
  if live: raise RuntimeError('Could not stop owned processes')
 except psutil.NoSuchProcess:
  print(script,'already stopped',flush=True)
for proc in psutil.process_iter(['pid','cmdline','status']):
 try:
  cmd=proc.info['cmdline'] or []
  if '--worker' in cmd and any(x.endswith('/Reproduced-Code-Based/run_cpg_exports.py') or x.endswith('/Reproduced-Code-Based/run_batch.py') for x in cmd) and proc.info['status']!=psutil.STATUS_ZOMBIE:
   raise RuntimeError('Reproduction worker still alive: '+str(proc.pid))
 except (psutil.NoSuchProcess,psutil.AccessDenied): pass
print('Confirmed: no reproduction batch or CPG export worker is running.',flush=True)
