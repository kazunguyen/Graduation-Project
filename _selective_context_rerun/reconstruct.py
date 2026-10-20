"""Read-only audit of historical graph/context truncation. No imports of inference runtimes."""
from pathlib import Path
from collections import Counter, deque
from functools import lru_cache
from types import SimpleNamespace
import ast, gzip, hashlib, json, re, statistics, sys, time

OUT=Path('C:\\MY-FILES\\LAB-THAY-THO\\tmp\\context-truncation-audit-2026-10-19')
C=Path('C:/MY-FILES/LAB-THAY-THO/Graduation-Project')
D=Path('D:/JUNIOR/LabThayTho')
AB=C/'Ablation_V2'
ERRORS=[]

def rows(path):
    with Path(path).open(encoding='utf-8-sig') as f:
        for i,line in enumerate(f,1):
            if not line.strip():continue
            try:yield json.loads(line)
            except json.JSONDecodeError:
                ERRORS.append({'path':str(path),'line':i,'error':'invalid_json_tail_or_row'})

def read(path,default=None):
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else default

def fingerprint(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def extract(path,names,namespace):
    tree=ast.parse(path.read_text(encoding='utf-8-sig'))
    selected=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(path),'exec'),namespace)
    return namespace

ns={'Any':object,'re':re,'deque':deque,'FULL_CPG_NODE_CAP':40,'FULL_CPG_EDGE_CAP':60}
extract(AB/'Reproduced-Code-Based/reproduction_pipeline.py',{'raw_graph_context'},ns)
ns['rp']=SimpleNamespace(raw_graph_context=ns['raw_graph_context'])
ns['SINK']=re.compile(r'\b(?:memcpy|memmove|strcpy|strcat|sprintf|snprintf|gets|scanf|free|realloc|system|exec\w*|read|recv|write|send)\s*\(',re.I)
extract(AB/'Devign/Ablations/code_based_runner.py',{'slice_pdg','verbalize'},ns)
extract(OUT/'historical-Ablation_V2-Devign-Ablations-ablation_runner.py',{'_whole_cpg_graphverb'},ns)
POLICY={'graph_nodes_max':40,'graph_edges_max':80}

# Code lengths only; never load sealed labels into the audit's recommendations.
code_lengths={};code_hashes={};target_prefixes={};demo_prefixes={}
for ds in ('devign','reveal'):
    for split in ('train','validation','test'):
        p=D/'GRACE-H1-SecurityProjection/data'/ds/(split+'.jsonl')
        for row in rows(p):
            rid=row['record_id'];code=row['code']
            code_lengths[rid]=len(code)
            code_hashes[rid]=row.get('code_sha256')
            target_prefixes[rid]=code[:3000]
            if split=='train':demo_prefixes[rid]=code[:1500]
print('Loaded code lengths',len(code_lengths),flush=True)

cache_roots=[AB/'Reproduced-Code-Based/shared_cache/joern']+[
    D/name/'cache/graphs' for name in ('GRACE-H1-SecurityProjection','GRACE-H3-BenchmarkEnsemble','GRACE-H3-CalibratedCascade')]
@lru_cache(maxsize=16000)
def whole_graph_texts(code_hash,feature_hash):
    for root in cache_roots:
        for filename in ('features.json.gz','features.json'):
            p=root/code_hash/filename
            if not p.is_file():continue
            opener=gzip.open if p.suffix=='.gz' else open
            with opener(p,'rt',encoding='utf8') as f:g=json.load(f)
            if feature_hash and g.get('feature_sha256')!=feature_hash:continue
            expected=g.get('feature_sha256')
            if expected and fingerprint({k:v for k,v in g.items() if k!='feature_sha256'})!=expected:
                continue
            raw,counts=ns['raw_graph_context'](g,POLICY)
            verbal,vcounts=ns['verbalize'](g,POLICY)
            return {'raw':raw,'verbal':verbal,'counts':counts,'feature_hash':expected,'source':str(p)}
    return None

pdg_sources={'devign':AB/'Devign/Code-CPG/devign_test_reextracted/graphs.jsonl',
             'reveal':AB/'Reveal/Code-CPG/reveal_test_full/graphs.jsonl'}
gv_sources={'devign':AB/'Devign/Code-GraphVerb/devign_test_reextracted/graphverb.jsonl',
            'reveal':AB/'Reveal/Code-GraphVerb/reveal_test_full/graphverb.jsonl'}
pdg_offsets={};gv={}
for ds,p in pdg_sources.items():
    offsets={}
    with p.open('rb') as f:
        while True:
            pos=f.tell();line=f.readline()
            if not line:break
            r=json.loads(line);offsets[r['record_id']]=(pos,len(line),r['code_sha256'])
    pdg_offsets[ds]=offsets
    gv[ds]={r['record_id']:r for r in rows(gv_sources[ds])}

@lru_cache(maxsize=6000)
def pdg_texts(ds,rid):
    p=pdg_sources[ds];offset,size,h=pdg_offsets[ds][rid]
    with p.open('rb') as f:f.seek(offset);r=json.loads(f.read(size))
    labels=r.get('node_labels',{})
    edges=r.get('edge_records',[])
    graph={'schema':'cached_pdg_v2','nodes':[{'id':str(nid),'type':'PDG_NODE','code':str(label)} for nid,label in sorted(labels.items())],
           'edges':[{'src':str(e['src']),'dst':str(e['dst']),'label':str(e.get('label',''))} for e in edges]}
    sliced,sm=ns['slice_pdg'](graph,POLICY)
    raw,counts=ns['raw_graph_context'](sliced,POLICY)
    verbal,_=ns['verbalize'](sliced,POLICY)
    # Historical additive controls used lexical ordering and the first N edge records.
    nodes=[f'{nid}: {label}' for nid,label in sorted(labels.items())][:40]
    edge_lines=r.get('edges',[])[:60]
    if edge_lines and isinstance(edge_lines[0],dict):
        edge_lines=[f"{e['src']} -> {e['dst']} [{e.get('label','')}]" for e in edge_lines]
    oldraw='NODE INFORMATION:\n'+'\n'.join(nodes)+'\nEDGE INFORMATION:\n'+'\n'.join(edge_lines)
    oldverbal='Whole-graph verbalization (fixed cap; no slicing). Nodes: '+'; '.join(nodes)+'. Edges: '+'; '.join(edge_lines)+'.'
    if not nodes and not edge_lines:
        oldraw='JOERN GRAPH EVIDENCE: no readable nodes or edges for this target.'
        oldverbal='Graph verbalization: no readable nodes or edges for this target.'
    oldwhole=ns['_whole_cpg_graphverb'](r)
    return {'hash':h,'raw':raw,'verbal':verbal,'counts':counts,'slice':sm,'oldraw':oldraw,'oldverbal':oldverbal,'oldwhole':oldwhole,
            'old_node_count':min(len(labels),40),'old_edge_count':min(len(edges),60),'source_nodes':r.get('node_count',len(labels)),'source_edges':r.get('edge_count',len(edges))}


def graph_before(row,feature_index):
    view=row.get('graph_view','');ds=row['dataset'];rid=row['record_id']
    if view=='omitted':return '',None,'explicitly_omitted'
    if view in ('raw_whole_cpg_contract_cap','baseline_graph_raw','baseline_graph_verbalized') or (not view and 'graph_schema' in row):
        expected=row.get('graph_feature_sha256') or feature_index.get(row['code_sha256'],{}).get('feature_sha256')
        g=whole_graph_texts(row['code_sha256'],expected)
        if not g:return None,None,'missing_matching_whole_graph_cache'
        return g['verbal' if view.endswith('verbalized') else 'raw'],g['counts'],'verified_graph_feature'
    if view.startswith('cached_pdg_slice_'):
        g=pdg_texts(ds,rid)
        if g['hash']!=row['code_sha256']:return None,None,'pdg_hash_mismatch'
        return g['verbal' if view.endswith('verbalized') else 'raw'],g['counts'],'reconstructed_pdg_slice'
    if view in ('verbalized_slice','verbalized_backward_slice_v2','verbalized_backward_sink_slice_v2','frozen_sink_slice_graphverb'):
        r=gv[ds].get(rid)
        if r and r['code_sha256']==row['code_sha256']:
            return r['graphverb'],None,'saved_graphverb'
        return None,None,'missing_graphverb'
    if view in ('raw_node_edge_context_fixed_cap','whole_graph_graphverb_fixed_cap','verbalized_whole_cpg_fixed_cap_v1'):
        g=pdg_texts(ds,rid)
        key={'raw_node_edge_context_fixed_cap':'oldraw','whole_graph_graphverb_fixed_cap':'oldverbal','verbalized_whole_cpg_fixed_cap_v1':'oldwhole'}[view]
        counts={'source_nodes':g['source_nodes'],'source_edges':g['source_edges'],'nodes':g['old_node_count'],'edges':g['old_edge_count']} if key!='oldwhole' else None
        return g[key],counts,'historical_renderer'
    return None,None,'unknown_graph_view:'+view


def rendered_graph(row):
    used=row['prompt_truncation']['graph_chars_used']
    marker='### GRAPH CONTEXT\n'
    if marker not in row['prompt']:return None
    return row['prompt'].split(marker,1)[1][:used]


def simulate_larger_context(row,graph):
    if graph is None:return {'budget24000_status':'graph_unknown'}
    if code_hashes.get(row['record_id'])!=row['code_sha256']:
        return {'budget24000_status':'target_code_unknown'}
    if 'selected_demos' in row:
        demos=[d.get('code','')[:1500] for d in row['selected_demos']]
    elif all(rid in demo_prefixes for rid in row.get('selected_demo_ids',[])):
        demos=[demo_prefixes[rid] for rid in row.get('selected_demo_ids',[])]
    else:return {'budget24000_status':'demo_code_unknown'}
    try:
        prefix,after=row['prompt'].split('### TARGET CODE\n',1)
        reference=after.split('\n\n### REFERENCE EXAMPLES\n',1)[1]
        refpart,tail=reference.rsplit('\n\n### OUTPUT CONTRACT',1)
    except ValueError:return {'budget24000_status':'section_parse_failed'}
    labels=re.findall(r'(?m)^(Vulnerable|Non-vulnerable) example:',refpart)
    if len(labels)!=len(demos):return {'budget24000_status':'demo_label_count_mismatch'}
    def fit(limit):
        t=target_prefixes[row['record_id']];g=graph;ds=list(demos)
        def render():return prefix+'### TARGET CODE\n'+t+'\n\n### GRAPH CONTEXT\n'+g+'\n\n### REFERENCE EXAMPLES\n'+'\n\n'.join(label+' example:\n'+code for label,code in zip(labels,ds))+'\n\n### OUTPUT CONTRACT'+tail
        effective=limit
        for repeat in range(10):
            t=target_prefixes[row['record_id']];g=graph;ds=list(demos);p=render()
            while len(p)>effective and any(ds):
                i=max(range(len(ds)),key=lambda j:len(ds[j]));ds[i]=ds[i][:max(0,len(ds[i])-(len(p)-effective))];p=render()
            if len(p)>effective:g=g[:max(0,len(g)-(len(p)-effective))];p=render()
            if len(p)>effective:t=t[:max(0,len(t)-(len(p)-effective))];p=render()
            if len(p)>effective:return None,None
            if 'effective_character_budget' not in row['prompt_truncation'] or len(p.encode())<=limit:return p,len(graph)-len(g)
            effective-=len(p.encode())-limit
        return None,None
    old,_=fit(row['prompt_truncation']['context_limit'])
    if old!=row['prompt']:return {'budget24000_status':'old_prompt_replay_mismatch'}
    new,lost=fit(24000)
    if new is None:return {'budget24000_status':'new_budget_fit_failed'}
    return {'budget24000_status':'exact_old_prompt_replay_verified','budget24000_prompt_sha256':hashlib.sha256(new.encode()).hexdigest(),
            'budget24000_prompt_chars':len(new),'budget24000_graph_lost_chars':lost,
            'budget24000_changed':new!=row['prompt']}

