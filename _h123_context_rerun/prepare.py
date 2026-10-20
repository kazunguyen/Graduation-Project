"""Fresh H1/H2/H3 audit across local refs, archived runs and portable copies."""
from pathlib import Path
from collections import defaultdict, Counter
import gzip, hashlib, importlib.util, json, re, statistics, subprocess, sys, zipfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
BASE = PROJECT / '_selective_context_rerun'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def initialize_runtime():
    source = (BASE/'runtime.py').read_text(encoding='utf8')
    source = source.replace('"threshold": 0.30, "output_root": str(HERE / "results"),',
                            '"threshold": 0.30, "output_root": str(HERE / "results"),\n        "shared_cache_path": str(HERE.parent / "_selective_context_rerun/results/shared_success_cache.jsonl"),')
    source = source.replace('cache_path = Path(cfg["output_root"]) / "shared_success_cache.jsonl"',
                            'cache_path = local_path(cfg.get("shared_cache_path", str(Path(cfg["output_root"]) / "shared_success_cache.jsonl")))\n    cache_path.parent.mkdir(parents=True, exist_ok=True)')
    (HERE/'runtime.py').write_text(source, encoding='utf8')
    verify = (BASE/'verify.py').read_text(encoding='utf8').replace('Selective_Context_Rerun.ipynb', 'Selective_Context_Rerun_H1_H2_H3.ipynb')
    (HERE/'verify.py').write_text(verify, encoding='utf8')
    return load(HERE/'runtime.py', 'h123_runtime_build')


def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''): h.update(chunk)
    return h.hexdigest()


def git(repo, *args):
    result = subprocess.run(['git','-C',str(repo),*args], capture_output=True)
    if result.returncode: raise ValueError(result.stderr.decode('utf8',errors='replace'))
    return result.stdout


def branch_evidence(inventory):
    """Inspect tracked result manifests/configs on every ref without switching."""
    out = []
    seen = set()
    for repo in inventory['repositories']:
        for ref in repo['refs']:
            tree = git(repo['path'],'ls-tree','-r','--name-only',ref['ref']).decode().splitlines()
            manifests = []
            for path in tree:
                if path.startswith('results/') and path.endswith('.json'):
                    raw = git(repo['path'],'show',ref['ref']+':'+path)
                    value = json.loads(raw)
                    if not isinstance(value, dict):
                        manifests.append({'path':path,'sha256':hashlib.sha256(raw).hexdigest(),'json_type':type(value).__name__})
                        continue
                    item = {'path':path,'sha256':hashlib.sha256(raw).hexdigest(),
                            'prepare_fingerprint':value.get('prepare_fingerprint'),
                            'config':value.get('config'), 'experiment':value.get('experiment')}
                    manifests.append(item)
            out.append({'repo':repo['name'],'ref':ref['ref'],'commit':ref['commit'],'tracked_results':manifests,
                        'note':'runs/data/cache are gitignored; result manifests identify archived run fingerprints'})
    return out


def parts_for(row, recon, features, rt):
    graph, _, method = recon.graph_before(row, features)
    t = row['prompt_truncation']
    if graph is None or recon.rendered_graph(row) != graph[:t['graph_chars_used']]:
        raise ValueError('Graph reconstruction mismatch: '+row['record_id']+' '+method)
    if recon.code_hashes.get(row['record_id']) != row['code_sha256']:
        raise ValueError('Target hash mismatch')
    if 'selected_demos' in row:
        demos = [d.get('code','')[:1500] for d in row['selected_demos']]
    else:
        demos = [recon.demo_prefixes[rid] for rid in row.get('selected_demo_ids',[])]
        for rid, expected in zip(row.get('selected_demo_ids',[]),row.get('selected_demo_code_sha256',[])):
            if recon.code_hashes[rid] != expected: raise ValueError('Demo hash mismatch')
    prefix, rest = row['prompt'].split('### TARGET CODE\n',1)
    refs, tail = rest.split('\n\n### REFERENCE EXAMPLES\n',1)[1].rsplit('\n\n### OUTPUT CONTRACT',1)
    labels = re.findall(r'(?m)^(Vulnerable|Non-vulnerable) example:',refs)
    if len(labels) != len(demos): raise ValueError('Demo count mismatch')
    parts = {'prefix':prefix,'target':recon.target_prefixes[row['record_id']],'graph':graph,
             'labels':labels,'demos':demos,'tail':tail,'byte_bound':'effective_character_budget' in t}
    replay, _ = rt.fit_prompt(parts,t['context_limit'])
    if replay != row['prompt'] or rt.digest(replay) != row['prompt_sha256']:
        raise ValueError('Historical prompt replay mismatch: '+row['record_id'])
    full, _ = rt.fit_prompt(parts,10**9)
    return parts, full


def inferred_branch(repo_name, run_id, evidence):
    exact = []
    for ref in evidence:
        if ref['repo'] != repo_name: continue
        if any(str(m.get('prepare_fingerprint') or '').startswith(run_id) for m in ref['tracked_results']):
            exact.append(ref['ref'].removeprefix('refs/heads/'))
    if exact: return exact, 'run fingerprint present in branch result manifest'
    if 'H3-BenchmarkEnsemble' in repo_name: return ['feat/h3-v2-benchmark'], 'physical worktree branch; run manifest commit is null'
    if 'H3-CalibratedCascade' in repo_name: return ['main'], 'physical worktree branch; run manifest commit is null'
    return ['projection-v2-local-metric'], 'physical worktree branch and v2 head; run manifest commit is null'


def main():
    rt = initialize_runtime()
    inventory = rt.read_json(HERE/'inventory.json')
    evidence = branch_evidence(inventory)
    recon = load(BASE/'reconstruct.py','h123_graph_reconstructor')
    cfg = rt.settings()
    bundles = HERE/'bundles'; bundles.mkdir(exist_ok=True)
    prompt_files = [r for r in inventory['files'] if 'cache/prior_runs/' not in r.get('relative','') and
                    (Path(r['path']).name == 'prompts.jsonl' or (r.get('has_prompt') and not r.get('has_raw_response')))]
    source_hashes = {r['path']:file_sha(r['path']) for r in prompt_files}
    zip_checks = []
    # Verify portable copies by their bytes, not by filename/size alone.
    by_zip = defaultdict(list)
    for row in inventory['zip_members']:
        if Path(row['member']).name == 'prompts.jsonl': by_zip[row['zip']].append(row)
    for path, members in by_zip.items():
        with zipfile.ZipFile(path) as z:
            for row in members:
                raw = z.read(row['member']); sha = hashlib.sha256(raw).hexdigest()
                matches = [p for p,h in source_hashes.items() if h == sha]
                zip_checks.append({**row,'sha256':sha,'matches_worktree_files':matches})
                if not matches:
                    # Never silently omit a unique portable prompt set.
                    dest = HERE/'recovered_sources'/sha/'prompts.jsonl'
                    dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(raw)
                    prompt_files.append({'repo_name':row['repo_name'],'path':str(dest),'portable_source':row})
                    source_hashes[str(dest)] = sha
    arms = []; measured = []; total_replay = 0; histories = []; unique_new_hashes = set()
    for ordinal, entry in enumerate(prompt_files,1):
        source = Path(entry['path']); run = source.parent
        first = next(rt.rows(source))
        ds, split = first['dataset'], first['split']
        repo = next(Path(r['path']) for r in inventory['repositories'] if r['name'] == entry['repo_name'])
        manifest_path = run/'run_manifest.json'
        manifest = rt.read_json(manifest_path) if manifest_path.is_file() else {}
        arm_name = manifest.get('config',{}).get('arm') or first.get('arm') or run.parent.name
        run_id = str(manifest.get('prepare_fingerprint') or run.name)[:16]
        branches, branch_basis = inferred_branch(entry['repo_name'],run_id,evidence)
        branch_label = 'projection-v2-local-metric' if 'projection-v2-local-metric' in branches and not any(m.get('prepare_fingerprint','') == manifest.get('prepare_fingerprint') for ref in evidence if ref['ref']=='refs/heads/reveal' for m in ref['tracked_results']) else ('devign' if ds=='devign' else 'reveal')
        if entry['repo_name'].startswith('GRACE-H3'): branch_label = branches[0]
        role = ''
        for job in (repo/'runs/h3').rglob('job.json') if (repo/'runs/h3').exists() else []:
            j = rt.read_json(job)
            for field in ('inspect_path','reference_path'):
                if j.get(field) and (repo/j[field]).resolve() == run.resolve(): role = field.removesuffix('_path')
        title = ' / '.join([entry['repo_name'],branch_label,ds,split,arm_name]+([role] if role else [])+[run_id])
        key = re.sub(r'[^a-zA-Z0-9_-]+','_',title)+'_'+rt.digest(str(run))[:8]
        response_sources = [r for r in inventory['files'] if 'response' in Path(r['path']).name and Path(r['path']).suffix=='.jsonl' and run in Path(r['path']).parents]
        variants = []
        for response in response_sources:
            p = Path(response['path'])
            rows = list(rt.rows(p))
            models = Counter(r.get('model') or r.get('request_spec',{}).get('model') or 'unknown' for r in rows)
            variants.append({'path':str(p),'sha256':file_sha(p),'rows':len(rows),'models':dict(models),'ok':sum(rt._good(r) for r in rows)})
        # Live merged output is authoritative. Recovery originals remain recorded.
        authoritative = run/'raw_responses.jsonl'
        responses = {r['record_id']:r for r in rt.rows(authoritative)} if authoritative.is_file() else {}
        features = {r['code_sha256']:r for r in rt.rows(run/'graph_feature_index.jsonl')} if (run/'graph_feature_index.jsonl').is_file() else {}
        selected_path = bundles/(key+'.selected.jsonl.gz'); baseline_path = bundles/(key+'.baseline.jsonl.gz')
        losses = []; n = 0; missing = 0; context_limits = Counter(); old_models=Counter(); graph_limits=Counter()
        with gzip.open(selected_path,'wt',encoding='utf8') as selected, gzip.open(baseline_path,'wt',encoding='utf8') as baseline:
            for row in rt.rows(source):
                n += 1; total_replay += 1
                parts, full = parts_for(row,recon,features,rt)
                t = row['prompt_truncation']; context_limits[t['context_limit']] += 1
                before, after = len(full), len(row['prompt'])
                fraction = (before-after)/before
                response = responses.get(row['record_id'])
                if response and response.get('prompt_sha256') != row['prompt_sha256']: raise ValueError('Response/prompt mismatch')
                if response:
                    model=response.get('model') or response.get('request_spec',{}).get('model')
                    old_models[model or 'unknown'] += 1
                    compact={k:response.get(k) for k in ('raw_response','request_status','request_error','prompt_sha256')}
                    compact['model']=model
                else: missing += 1; compact=None
                baseline.write(json.dumps({'record_id':row['record_id'],'code_sha256':row['code_sha256'],'prompt_sha256':row['prompt_sha256'],'response':compact},ensure_ascii=False)+'\n')
                measured.append({'key':key,'record_id':row['record_id'],'prompt_sha256':row['prompt_sha256'],'full_prompt_chars':before,'used_prompt_chars':after,'loss_fraction':fraction,'has_inference':response is not None})
                if fraction <= .30 or response is None: continue
                new_parts={**parts,'byte_bound':True}; new, truncation=rt.fit_prompt(new_parts,cfg['context_limit'])
                if len(new) <= after: raise ValueError('New budget restores no content')
                record={'record_id':row['record_id'],'code_sha256':row['code_sha256'],'old_prompt_sha256':row['prompt_sha256'],
                        'old_prompt_chars':after,'old_context_limit':t['context_limit'],'full_prompt_chars':before,'old_loss_fraction':fraction,
                        'prepared_prompt':new,'prepared_prompt_sha256':rt.digest(new),'parts':new_parts}
                unique_new_hashes.add(record['prepared_prompt_sha256'])
                selected.write(json.dumps(record,ensure_ascii=False)+'\n'); losses.append(fraction)
        scope='LLM cohort '+split
        if 'BenchmarkEnsemble' in entry['repo_name']: scope+='; validation expert, not final ensemble'
        if role: scope+='; cascade '+role
        arms.append({'key':key,'title':title,'repo':entry['repo_name'],'repo_path':str(repo),'branches':branches,'branch_basis':branch_basis,
                     'dataset':ds,'split':split,'arm':arm_name,'run_id':run_id,'role':role,'source_run':str(run),'source_prompts':str(source),
                     'source_prompt_file_sha256':source_hashes[str(source)],'response_variants':variants,'old_models':dict(old_models),
                     'context_limits':dict(context_limits),'cohort_n':n,'selected_n':len(losses),'missing_old_responses':missing,
                     'mean_loss_selected':statistics.fmean(losses) if losses else 0,
                     'bundle':selected_path.relative_to(HERE).as_posix(),'bundle_sha256':file_sha(selected_path),
                     'baseline_bundle':baseline_path.relative_to(HERE).as_posix(),
                     'labels_path':str(recon.D/'GRACE-H1-SecurityProjection/data'/ds/(split+'.jsonl')),'benchmark_scope':scope})
        print(f'{ordinal}/{len(prompt_files)} {title}: {len(losses)}/{n} selected; replay all rows verified',flush=True)
    arms.sort(key=lambda a:(-a['mean_loss_selected'],-a['selected_n'],a['title']))
    # Imported Reproduced responses are provenance/cache copies, not H improvements.
    imported=[r for r in inventory['files'] if 'cache/prior_runs' in r.get('relative','') and 'response' in Path(r['path']).name]
    result={'schema':'h123_selective_context_repair_v1','threshold':.30,'selection_formula':'(full prompt chars - old rendered chars) / full prompt chars > 0.30; only rows with historical inference',
            'sort':'mean selected loss fraction descending, then count descending','replayed_prompts':total_replay,'arms':arms,
            'branch_evidence':evidence,'portable_prompt_copy_checks':zip_checks,'imported_baseline_response_files':imported,
            'H2_status':'Git initialized at user request; no commits/old branches; no historical prompts or inference found in current runs or portable bundles',
            'git_init_requested_by_user':True,'unique_prepared_prompt_hashes':len(unique_new_hashes),'api_calls_during_preparation':0}
    rt.save_json(HERE/'manifest.json',result)
    with gzip.open(HERE/'per_prompt_audit.jsonl.gz','wt',encoding='utf8') as f:
        for row in measured: f.write(json.dumps(row)+'\n')
    make_notebook(result)
    lines=['# H1/H2/H3 inference coverage','',f'Fresh exact replay: {total_replay} prompts; selected: {sum(a["selected_n"] for a in arms)}. No API calls.','',
           '| Repository | Refs | Reachable commits |','|---|---|---:|']
    for repo in inventory['repositories']:
        lines.append('| '+repo['name']+' | '+', '.join(r['ref'].removeprefix('refs/heads/') for r in repo['refs'])+' | '+str(repo.get('reachable_commit_count',0))+' |')
    lines += ['',result['H2_status'],'','H3 folders share one Git repository (two worktrees). All available local heads/remotes/tags and every reachable commit were inspected read-only. No branch checkout. Remote refs not present locally were not fetched.',
              '',f'{len(zip_checks)} portable prompt members checked by SHA-256; copies reuse the canonical run. Imported Reproduced baseline caches are excluded from H experiment counts.',
              '','| Run | Selected / total | Mean loss selected |','|---|---:|---:|']
    for arm in arms: lines.append(f'| {arm["title"]} | {arm["selected_n"]}/{arm["cohort_n"]} | {arm["mean_loss_selected"]:.1%} |')
    (HERE/'coverage.md').write_text('\n'.join(lines),encoding='utf8')
    print('DONE',total_replay,'prompts;',sum(a['selected_n'] for a in arms),'selected;',len(arms),'runs',flush=True)


def make_notebook(manifest):
    import nbformat as nbf
    nb=nbf.v4.new_notebook()
    nb.cells=[nbf.v4.new_code_cell('''from pathlib import Path
import importlib.util, json, os

CONTEXT_LIMIT = None  # None -> contract; có thể tăng nếu cần.
INFERENCE_WORKERS = 4
PROJECT_ROOT = Path("C:/MY-FILES/LAB-THAY-THO/Graduation-Project" if os.name == "nt"
                    else "/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project")
HELPER_ROOT = PROJECT_ROOT / "_h123_context_rerun"
runtime_path = (HELPER_ROOT / "runtime.py").resolve(strict=True)
spec = importlib.util.spec_from_file_location("h123_selective_runtime", runtime_path)
rerun = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rerun)
CFG = rerun.settings(context_limit=CONTEXT_LIMIT, workers=INFERENCE_WORKERS)
MANIFEST = rerun.read_json(HELPER_ROOT / "manifest.json")
print(json.dumps({"model":CFG["identity"]["model"], "provider":CFG["identity"]["provider"],
                  "context_limit":CFG["context_limit"], "context_unit":CFG["context_unit"],
                  "graph_limit":CFG["graph_limit"], "workers":CFG["workers"]}, ensure_ascii=False, indent=2))
print("Chỉ chọn prompt mất trên 30% toàn prompt do context; giữ graph renderer/cap, demo và instruction cũ.")
print("Cache chung với notebook Selective_Context_Rerun; không gọi lại request đã thành công cùng model/prompt/config.")
print("Tổng prompt mới không trùng ở context mặc định:", MANIFEST["unique_prepared_prompt_hashes"])
for arm in MANIFEST["arms"]:
    print(f"{arm['title']}: {arm['selected_n']}/{arm['cohort_n']}; mất trung bình {arm['mean_loss_selected']:.1%}")
print("H2:", MANIFEST["H2_status"])
'''),nbf.v4.new_markdown_cell(
        '# H1 / H2 / H3 — gọi lại prompt mất trên 30%\n'
        'Đã rà mọi ref Git có sẵn, toàn bộ commit reachable, hai worktree H3, archive Devign và ZIP. '
        'Mỗi cấu hình/run/dataset có một cell inference rồi một cell benchmark ngay sau. Chỉ chạy những cặp cell cần thiết sau cell đầu. '
        'Ngưỡng >30% tính trên **toàn prompt trước khi cắt do context**, không tính cap cố định code/demo/graph. '
        'Chỉ các mẫu từng có response hoặc lỗi request được chọn; prompt chỉ chuẩn bị mà chưa inference không bị coi là run cần chạy lại.\n\n'
        'Khôi phục đúng target, graph, demo, instruction của từng run; replay toàn bộ prompt cũ đã được kiểm tra khớp SHA-256. '
        'Tồn tại `.env` chung -> FPT; không tồn tại -> Vertex như cũ. Kết quả mới lưu riêng; checkpoint/cache giúp resume. '
        'Benchmark in toàn cohort và nhóm được chọn trước/sau; đổi model sẽ được đánh dấu là kết quả ghép nhiều model. '
        'H3 ensemble là benchmark expert validation, chưa phải benchmark cuối của ensemble.\n\n'
        '**H2:** đã khởi tạo Git theo yêu cầu; chưa có commit/branch lịch sử và chưa tìm thấy prompt/inference trong dữ liệu hiện có. '
        'Không tạo cell gọi API giả cho H2. Chi tiết branch/run trong `_h123_context_rerun/coverage.md` và `manifest.json`.'
    )]
    for rank, arm in enumerate(manifest['arms'],1):
        nb.cells.append(nbf.v4.new_code_cell(f'# {rank}. {arm["title"]}\n# {arm["selected_n"]}/{arm["cohort_n"]} mẫu; mất trung bình {arm["mean_loss_selected"]:.1%}.\nrerun.run_arm({arm["key"]!r}, CFG)'))
        nb.cells.append(nbf.v4.new_code_cell(f'# Đọc lại benchmark đúng run vừa inference; kết quả cũ được giữ nguyên.\nbenchmark = rerun.benchmark_arm({arm["key"]!r}, CFG)'))
    nb.metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}}
    nbf.validate(nb)
    nbf.write(nb,PROJECT/'Selective_Context_Rerun_H1_H2_H3.ipynb')


if __name__=='__main__': main()
