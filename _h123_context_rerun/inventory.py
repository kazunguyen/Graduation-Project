"""Read-only discovery of git branches, history and inference artifacts."""
from pathlib import Path
from collections import defaultdict
import gzip, json, os, re, subprocess, zipfile

HERE = Path(__file__).resolve().parent
ROOT = Path('D:/JUNIOR/LabThayTho') if os.name == 'nt' else Path('/mnt/d/JUNIOR/LabThayTho')
NAMES = ['GRACE-H1-SecurityProjection','GRACE-H2-GuardedEvidence','GRACE-H3-CalibratedCascade','GRACE-H3-BenchmarkEnsemble']
SKIP = {'.git','.venv','venv','__pycache__','node_modules','models','model','joern-cli','joern-parse','tools','tests'}


def git(repo, *args):
    r = subprocess.run(['git','-C',str(repo),*args], capture_output=True)
    return r.returncode, r.stdout.decode('utf8',errors='replace'), r.stderr.decode('utf8',errors='replace')


def interesting(path):
    name = Path(path).name.lower()
    return (('prompt' in name or 'response' in name or 'inference' in name or name in ('run_manifest.json','freeze.json','completion.json'))
            and name.endswith(('.json','.jsonl','.jsonl.gz'))) or name.endswith(('.zip','.tar.gz','.tgz'))


def main():
    report = {'repositories': [], 'files': [], 'git_artifacts': [], 'zip_members': [], 'jsonl_probes': [], 'errors': []}
    seen_blobs = {}
    for name in NAMES:
        repo = ROOT / name
        code, refs_text, error = git(repo,'for-each-ref','--format=%(refname) %(objectname)','refs/heads','refs/remotes','refs/tags')
        refs = [dict(zip(('ref','commit'), line.split(' ',1))) for line in refs_text.splitlines()]
        _, status, _ = git(repo,'status','--short')
        _, worktrees, _ = git(repo,'worktree','list','--porcelain')
        entry = {'path':str(repo),'name':name,'git_available':code==0,'git_error':error if code else None,'refs':refs,'status':status,'worktrees':worktrees,'trees':[]}
        report['repositories'].append(entry)
        if not code:
            # Enumerate every reachable commit, not just current branch tips.
            _, commits_text, _ = git(repo,'rev-list','--all')
            commits = commits_text.splitlines()
            entry['reachable_commit_count'] = len(commits)
            for commit in commits:
                rc, tree, err = git(repo,'ls-tree','-r','-l','--full-tree',commit)
                if rc:
                    report['errors'].append({'repo':name,'commit':commit,'error':err}); continue
                found = 0
                for line in tree.splitlines():
                    meta, path = line.split('\t',1)
                    if not interesting(path): continue
                    mode, typ, blob, size = meta.split()
                    if typ != 'blob': continue
                    found += 1
                    key = (str(repo),path,blob)
                    if key in seen_blobs:
                        seen_blobs[key]['commits'].append(commit); continue
                    row = {'repo':str(repo),'repo_name':name,'path':path,'blob':blob,'size':int(size),'commits':[commit]}
                    seen_blobs[key] = row
                    report['git_artifacts'].append(row)
                entry['trees'].append({'commit':commit,'artifact_paths':found})
        for directory, dirs, files in os.walk(repo):
            dirs[:] = [d for d in dirs if d not in SKIP]
            if Path(directory).name == 'cache':
                dirs[:] = [d for d in dirs if d in ('prior_runs', 'prior_run', 'archives')]
            for filename in files:
                path = Path(directory) / filename
                schema = None
                if filename.endswith(('.jsonl','.jsonl.gz')):
                    opener = gzip.open if filename.endswith('.gz') else open
                    with opener(path,'rt',encoding='utf-8-sig') as f:
                        first = next((line for line in f if line.strip()),None)
                    if first:
                        value = json.loads(first)
                        if isinstance(value,dict):
                            schema = {'path':str(path),'keys':sorted(value),'has_prompt':isinstance(value.get('prompt'),str),'has_raw_response':'raw_response' in value}
                            report['jsonl_probes'].append(schema)
                if not interesting(path) and not (schema and (schema['has_prompt'] or schema['has_raw_response'])): continue
                stat = path.stat()
                row = {'repo_name':name,'path':str(path),'relative':path.relative_to(repo).as_posix(),'size':stat.st_size,'mtime':stat.st_mtime}
                if schema: row.update(has_prompt=schema['has_prompt'],has_raw_response=schema['has_raw_response'])
                report['files'].append(row)
                if path.suffix == '.zip':
                    try:
                        with zipfile.ZipFile(path) as z:
                            members = [m for m in z.infolist() if interesting(m.filename) and not m.is_dir() and not m.filename.endswith('.zip')]
                            for m in members:
                                report['zip_members'].append({'repo_name':name,'zip':str(path),'member':m.filename,'size':m.file_size,'crc':m.CRC})
                    except Exception as exc:
                        report['errors'].append({'zip':str(path),'error':repr(exc)})
        print(name,'refs',len(refs),'git artifacts',sum(r['repo_name']==name for r in report['git_artifacts']),'worktree files',sum(r['repo_name']==name for r in report['files']),flush=True)
    (HERE/'inventory.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('DONE',len(report['git_artifacts']),len(report['files']),len(report['zip_members']),'errors',len(report['errors']),flush=True)


if __name__ == '__main__': main()
