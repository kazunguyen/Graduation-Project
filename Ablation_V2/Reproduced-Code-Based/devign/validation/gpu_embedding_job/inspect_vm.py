from pathlib import Path
import json,subprocess
HERE=Path(__file__).resolve().parent
s=json.loads((HERE/'runtime'/'cloud_status.json').read_text())
command='''du -b "$HOME/grace-codet5-task/embedding_payload.tar.gz" 2>/dev/null; tail -n 80 "$HOME/grace-codet5-task/logs/setup.log" 2>/dev/null; find /opt -maxdepth 5 -name pyvenv.cfg -o -path '*/bin/python' -o -path '*/bin/python3'; true'''
p=subprocess.run([r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\platform\bundledpython\python.exe',r'C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\lib\gcloud.py','compute','ssh',s['instance'],'--project='+s['project'],'--zone='+s['zone'],'--ssh-key-file='+str(HERE/'runtime'/'ssh'/'grace_t4'),'--ssh-flag=-hostkey','--ssh-flag=SHA256:9do6wBL6Aj0lF3edTDF4rHWvApypi52VVNxJAyNk3Ic','--command='+command,'--quiet'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=90)
print(p.stdout)
if p.returncode:print(p.stderr[-2000:])
