# ===== CELL 4 =====
import os
import json
import random
import numpy as np

from datasets import load_dataset
print('Loading claudios/ReVeal dataset...')
ds = load_dataset('claudios/ReVeal')

# Reveal đã chia sẵn train/test
# Tạo val_data từ train_data (10%)
train_list = list(ds['train'])
n_train_full = len(train_list)
n_val = int(n_train_full * 0.1)

random.seed(42)
random.shuffle(train_list)

train_data = train_list[:-n_val]
val_data = train_list[-n_val:]
test_data = list(ds['test'])

# Map keys 'functionSource' -> 'func', 'label' -> 'target'
for d in train_data + val_data + test_data:
    d['func'] = d.pop('functionSource')
    d['target'] = d.pop('label')

train_code_list = [d['func'] for d in train_data]
train_target_list = [d['target'] for d in train_data]
test_code_list = [d['func'] for d in test_data]
test_target_list = [d['target'] for d in test_data]

NUM_TRAIN = len(train_data)
NUM_TEST = len(test_data)

print(f'Train: {NUM_TRAIN} | Val: {len(val_data)} | Test: {NUM_TEST}')
print(f'Train vuln ratio: {sum(train_target_list)/NUM_TRAIN:.2%}')
print(f'Test vuln ratio: {sum(test_target_list)/NUM_TEST:.2%}')


# ===== CELL 7 =====
import subprocess
import shutil
import pandas as pd
from tqdm import tqdm
import concurrent.futures
import pickle

# === Chuẩn bị Joern ===
if not os.path.exists('Joern'):
    if os.path.exists('../Grace-Code-Based/Joern'):
        os.symlink(os.path.abspath('../Grace-Code-Based/Joern'), 'Joern')
        print('[OK] Đã tạo symlink Joern -> Grace-Code-Based/Joern')
    else:
        raise FileNotFoundError('Không tìm thấy thư mục Joern!')

joern_dir = 'Joern/joern'
if not os.path.exists(joern_dir):
    import zipfile
    print('Đang giải nén Joern...')
    with zipfile.ZipFile('Joern/joern.zip', 'r') as z:
        z.extractall('Joern/')
    print('[OK] Đã giải nén Joern')
else:
    print('[OK] Joern đã sẵn sàng')

JOERN_PARSE = './Joern/joern/joern/joern/joern-parse'
os.chmod(JOERN_PARSE, 0o755)


def extract_cpg_worker(args):
    """Worker trích xuất CPG (nodes + edges) cho 1 hàm."""
    func_code, idx = args
    tmp_dir = f'_joern_tmp_{idx}'
    out_dir = f'_joern_out_{idx}'

    for d in [tmp_dir, out_dir]:
        if os.path.exists(d):
            shutil.rmtree(d, ignore_errors=True)
    os.makedirs(tmp_dir, exist_ok=True)

    func_file = os.path.join(tmp_dir, f'func_{idx}.c')
    with open(func_file, 'w', encoding='utf-8') as f:
        f.write(func_code)

    try:
        subprocess.run([JOERN_PARSE, tmp_dir, out_dir],
                       capture_output=True, text=True, timeout=15)
    except Exception:
        for d in [tmp_dir, out_dir]:
            if os.path.exists(d):
                shutil.rmtree(d, ignore_errors=True)
        return idx, '', ''

    node_csv = os.path.join(out_dir, tmp_dir, f'func_{idx}.c', 'nodes.csv')
    edge_csv = os.path.join(out_dir, tmp_dir, f'func_{idx}.c', 'edges.csv')

    node_str, edge_str = '', ''

    if os.path.exists(node_csv):
        try:
            df = pd.read_csv(node_csv, sep='\t', on_bad_lines='skip', engine='python').fillna('')
            parts = []
            for _, row in df.iterrows():
                ntype = str(row.get('type', ''))
                ncode = str(row.get('code', '')).replace('\n', ' ').strip()
                parts.append(f'{ntype}({ncode})' if ncode else ntype)
            node_str = ' '.join(parts)
        except Exception:
            pass

    if os.path.exists(edge_csv):
        try:
            df = pd.read_csv(edge_csv, sep='\t', on_bad_lines='skip', engine='python').fillna('')
            parts = []
            for _, row in df.iterrows():
                s = str(row.get('start', ''))
                e = str(row.get('end', ''))
                t = str(row.get('type', ''))
                parts.append(f'{s}->{e}[{t}]')
            edge_str = ' '.join(parts)
        except Exception:
            pass

    for d in [tmp_dir, out_dir]:
        if os.path.exists(d):
            shutil.rmtree(d, ignore_errors=True)

    return idx, node_str, edge_str


def run_cpg_extraction(code_list, start_idx=0, max_workers=16):
    results = [None] * len(code_list)
    tasks = [(code, start_idx + i) for i, code in enumerate(code_list)]

    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(extract_cpg_worker, task): i for i, task in enumerate(tasks)}
        for future in tqdm(concurrent.futures.as_completed(futures), total=len(tasks)):
            list_idx = futures[future]
            try:
                _, node_str, edge_str = future.result()
                results[list_idx] = (node_str, edge_str)
            except Exception:
                results[list_idx] = ('', '')

    return [r[0] for r in results], [r[1] for r in results]


# === Trích xuất CPG cho TEST (có cache) ===
cpg_cache = 'cpg_test_cache.pkl'
if os.path.exists(cpg_cache):
    print(f'Đang tải CPG từ cache: {cpg_cache}')
    with open(cpg_cache, 'rb') as f:
        cache = pickle.load(f)
        test_node_list = cache['test_node_list']
        test_edge_list = cache['test_edge_list']
else:
    print('=== Trích xuất CPG cho tập TEST (16 cores) ===')
    test_node_list, test_edge_list = run_cpg_extraction(
        test_code_list, start_idx=0, max_workers=16)
    with open(cpg_cache, 'wb') as f:
        pickle.dump({'test_node_list': test_node_list, 'test_edge_list': test_edge_list}, f)

print(f'[OK] Test: {sum(1 for n in test_node_list if n)}/{NUM_TEST} hàm có CPG')


# ===== CELL 9 =====
import tree_sitter_c as tsc
from tree_sitter import Language, Parser

# === Khởi tạo tree-sitter parser cho C ===
C_LANGUAGE = Language(tsc.language())
parser = Parser(C_LANGUAGE)


def build_simsbt_treesitter(code_str):
    """
    SimSBT: Structure-Based Traversal trên type nodes của AST.
    Output: '(function_definition (parameter_list (parameter_declaration )parameter_declaration )parameter_list )function_definition'
    """
    try:
        tree = parser.parse(code_str.encode('utf-8'))
    except Exception:
        return ''

    def dfs(node, depth=0):
        if depth > 100:
            return ''
        ntype = node.type
        result = f'({ntype} '
        for child in node.children:
            result += dfs(child, depth + 1)
        result += f'){ntype} '
        return result

    return dfs(tree.root_node).strip()


# === Sinh SimSBT cho train set (có cache) ===
sbt_cache = 'train_sbt_cache.pkl'
if os.path.exists(sbt_cache):
    print(f'Đang tải SimSBT từ cache: {sbt_cache}')
    with open(sbt_cache, 'rb') as f:
        train_sbt_list = pickle.load(f)
else:
    print('Đang sinh SimSBT cho train set bằng tree-sitter...')
    train_sbt_list = []
    for code_str in tqdm(train_code_list, desc='SimSBT'):
        train_sbt_list.append(build_simsbt_treesitter(code_str))
    with open(sbt_cache, 'wb') as f:
        pickle.dump(train_sbt_list, f)

print(f'[OK] Train: {sum(1 for s in train_sbt_list if s)}/{NUM_TRAIN} hàm có SimSBT')
print(f'Ví dụ SimSBT (200 ký tự đầu): {train_sbt_list[0][:200]}...')


# ===== CELL 11 =====
# Sinh SimSBT cho test set
sbt_test_cache = 'test_sbt_cache.pkl'
if os.path.exists(sbt_test_cache):
    print(f'Đang tải SimSBT test từ cache: {sbt_test_cache}')
    with open(sbt_test_cache, 'rb') as f:
        test_sbt_list = pickle.load(f)
else:
    print('Đang sinh SimSBT cho test set...')
    test_sbt_list = []
    for code_str in tqdm(test_code_list, desc='SimSBT-test'):
        test_sbt_list.append(build_simsbt_treesitter(code_str))
    with open(sbt_test_cache, 'wb') as f:
        pickle.dump(test_sbt_list, f)

print(f'[OK] Test: {sum(1 for s in test_sbt_list if s)}/{NUM_TEST} hàm có SimSBT')


# ===== CELL 13 =====
from FlagEmbedding import FlagModel
import torch

# === Tải BGE-Code-v1 ===
print('Đang tải BGE-Code-v1...')
DEVICE = 'cuda' if torch.cuda.is_available() else 'cpu'
bge_model = FlagModel(
    'BAAI/bge-code-v1',
    query_instruction_for_retrieval='',  # Không cần instruction prefix cho code
    use_fp16=(DEVICE == 'cuda')
)
print(f'[OK] BGE-Code-v1 loaded on {DEVICE}')


def encode_with_bge(code_list, batch_size=32):
    """Encode danh sách code thành vectors bằng BGE-Code-v1."""
    all_vecs = []
    for i in tqdm(range(0, len(code_list), batch_size), desc='Encoding'):
        batch = code_list[i:i + batch_size]
        # Truncate mỗi code snippet để vừa context window
        batch = [c[:4000] for c in batch]
        vecs = bge_model.encode(batch)
        all_vecs.append(vecs)
    return np.vstack(all_vecs)


# === Encode (có cache) ===
bge_cache = 'bge_vectors_cache.npz'
if os.path.exists(bge_cache):
    print(f'Đang tải vectors từ cache: {bge_cache}')
    data = np.load(bge_cache)
    train_vecs = data['train_vecs']
    test_vecs = data['test_vecs']
else:
    print('Encoding train code...')
    train_vecs = encode_with_bge(train_code_list)
    print('Encoding test code...')
    test_vecs = encode_with_bge(test_code_list)
    print('Lưu vectors vào cache...')
    np.savez(bge_cache, train_vecs=train_vecs, test_vecs=test_vecs)

print(f'Train vectors: {train_vecs.shape}')
print(f'Test vectors: {test_vecs.shape}')


# ===== CELL 15 =====
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance, PointStruct
from rank_bm25 import BM25Okapi
import numpy as np
import pickle
import os

def sbt_to_trigrams(sbt_str):
    """Chuyển SimSBT sequence thành trigrams."""
    tokens = sbt_str.split()
    if len(tokens) < 3:
        return tokens
    return [' '.join(tokens[i:i+3]) for i in range(len(tokens) - 2)]

COLLECTION_NAME = 'reveal_train'
QDRANT_DB_PATH = './qdrant_db'
BM25_CACHE = 'bm25_cache.pkl'

# 1. Khởi tạo Qdrant (Persistent thay vì memory để không mất dữ liệu)
qdrant = QdrantClient(path=QDRANT_DB_PATH)

try:
    collection_info = qdrant.get_collection(COLLECTION_NAME)
    print(f'[OK] Đã kết nối Qdrant collection: {COLLECTION_NAME}')
    skip_qdrant = True
except Exception:
    print(f'Collection {COLLECTION_NAME} chưa tồn tại, chuẩn bị tạo mới...')
    skip_qdrant = False

VEC_DIM = train_vecs.shape[1]
if not skip_qdrant:
    print('Đang build Qdrant Index (Semantic)...')
    qdrant.recreate_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(size=VEC_DIM, distance=Distance.COSINE)
    )
    points = []
    for i in tqdm(range(NUM_TRAIN), desc='Qdrant Upsert'):
        points.append(
            PointStruct(
                id=i,
                vector=train_vecs[i].tolist(),
                payload={'label': train_target_list[i], 'index': i}
            )
        )
    qdrant.upsert(collection_name=COLLECTION_NAME, points=points)
    print('[OK] Đã lưu Qdrant vào ổ cứng.\n')

if os.path.exists(BM25_CACHE):
    print(f'Đang tải BM25 từ cache: {BM25_CACHE}')
    with open(BM25_CACHE, 'rb') as f:
        bm25_data = pickle.load(f)
        bm25_lexical = bm25_data['lexical']
        bm25_syntactic = bm25_data['syntactic']
else:
    print('Đang build BM25 Index (Lexical)...')
    train_tokens = [code.split() for code in train_code_list]
    bm25_lexical = BM25Okapi(train_tokens)

    print('Đang build BM25 Index (Syntactic)...')
    train_trigrams = [sbt_to_trigrams(sbt) for sbt in train_sbt_list]
    bm25_syntactic = BM25Okapi(train_trigrams)
    
    print('\nĐang lưu BM25 vào ổ cứng...')
    with open(BM25_CACHE, 'wb') as f:
        pickle.dump({'lexical': bm25_lexical, 'syntactic': bm25_syntactic}, f)
    print('[OK] Đã lưu xong BM25.')

print('\n[OK] Đã build xong tất cả Indexes (Qdrant + BM25x2) sẵn sàng cho Retrieval!')


# ===== CELL 17 =====
import pickle
import os
cache_file = 'stratified_retrieval_cache.pkl'

demonstrations = []
start_idx = 0
if os.path.exists(cache_file):
    print(f'Đang tải kết quả Retrieval từ cache: {cache_file}')
    with open(cache_file, 'rb') as f:
        demonstrations = pickle.load(f)
    start_idx = len(demonstrations)
    print(f'Đã có sẵn {start_idx}/{NUM_TEST} kết quả. Đang tiếp tục...')

if start_idx < NUM_TEST:
    # === Phân pool theo nhãn (C2) ===
    vuln_indices = [i for i in range(NUM_TRAIN) if train_target_list[i] == 1]
    nonvuln_indices = [i for i in range(NUM_TRAIN) if train_target_list[i] == 0]
    if start_idx == 0:
        print(f'Pool Vulnerable: {len(vuln_indices)} hàm')
        print(f'Pool Non-vulnerable: {len(nonvuln_indices)} hàm')
    
    # === Weighted RRF parameters ===
    W_SEMANTIC = 0.5
    W_LEXICAL = 0.25
    W_SYNTACTIC = 0.25
    RRF_K = 60
    TOP_K_PER_SIGNAL = 50
    
    from qdrant_client.models import Filter, FieldCondition, MatchValue
    
    def weighted_rrf(semantic_ranks, lexical_ranks, syntactic_ranks, candidate_ids):
        scores = {}
        for cid in candidate_ids:
            sem_r = semantic_ranks.get(cid, 9999)
            lex_r = lexical_ranks.get(cid, 9999)
            syn_r = syntactic_ranks.get(cid, 9999)
            scores[cid] = W_SEMANTIC / (RRF_K + sem_r) + W_LEXICAL / (RRF_K + lex_r) + W_SYNTACTIC / (RRF_K + syn_r)
        return scores
    
    def retrieve_from_pool_optimized(test_idx, pool_indices, pool_label, lex_scores, syn_scores, top_k=5):
        qdrant_results = qdrant.query_points(
            collection_name=COLLECTION_NAME,
            query=test_vecs[test_idx].tolist(),
            limit=TOP_K_PER_SIGNAL,
            query_filter=Filter(
                must=[FieldCondition(key='label', match=MatchValue(value=pool_label))]
            )
        )
        sem_candidates = [(r.id, r.score) for r in getattr(qdrant_results, 'points', qdrant_results)]
        semantic_ranks = {cid: rank for rank, (cid, _) in enumerate(sem_candidates)}
    
        lex_pool_scores = [(idx, lex_scores[idx]) for idx in pool_indices]
        lex_pool_scores.sort(key=lambda x: x[1], reverse=True)
        lexical_ranks = {cid: rank for rank, (cid, _) in enumerate(lex_pool_scores[:TOP_K_PER_SIGNAL])}
    
        syn_pool_scores = [(idx, syn_scores[idx]) for idx in pool_indices]
        syn_pool_scores.sort(key=lambda x: x[1], reverse=True)
        syntactic_ranks = {cid: rank for rank, (cid, _) in enumerate(syn_pool_scores[:TOP_K_PER_SIGNAL])}
    
        all_candidates = set(semantic_ranks.keys()) | set(lexical_ranks.keys()) | set(syntactic_ranks.keys())
        rrf_scores = weighted_rrf(semantic_ranks, lexical_ranks, syntactic_ranks, all_candidates)
    
        sorted_candidates = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
        return sorted_candidates[:top_k]
    
    print('\nĐang thực hiện Stratified Demonstration Retrieval (Optimized & Checkpointed)...')
    
    for i in tqdm(range(start_idx, NUM_TEST), desc='Retrieval', initial=start_idx, total=NUM_TEST):
        test_tokens = list(set(test_code_list[i].split()))[:300]
        test_trigrams = list(set(sbt_to_trigrams(test_sbt_list[i])))[:300]
        
        lex_scores = bm25_lexical.get_scores(test_tokens)
        syn_scores = bm25_syntactic.get_scores(test_trigrams)
        
        vuln_top = retrieve_from_pool_optimized(i, vuln_indices, pool_label=1, lex_scores=lex_scores, syn_scores=syn_scores, top_k=1)
        nonvuln_top = retrieve_from_pool_optimized(i, nonvuln_indices, pool_label=0, lex_scores=lex_scores, syn_scores=syn_scores, top_k=1)
    
        demos = []
        if vuln_top:
            idx = vuln_top[0][0]
            demos.append({'code': train_code_list[idx], 'label': 'Vulnerable', 'score': vuln_top[0][1]})
        if nonvuln_top:
            idx = nonvuln_top[0][0]
            demos.append({'code': train_code_list[idx], 'label': 'Non-vulnerable', 'score': nonvuln_top[0][1]})
    
        demonstrations.append(demos)
    
        # Checkpoint mỗi 100 bước
        if (i + 1) % 100 == 0:
            with open(cache_file, 'wb') as f:
                pickle.dump(demonstrations, f)
    
    # Lưu cache chốt hạ ở cuối cùng
    with open(cache_file, 'wb') as f:
        pickle.dump(demonstrations, f)

print(f'\n[OK] Đã retrieval demonstrations cho {len(demonstrations)} test functions')
print(f'Avg demos per test: {np.mean([len(d) for d in demonstrations]):.1f}')


# ===== CELL 19 =====
output_data = []
for i in range(NUM_TEST):
    record = {
        'func': test_code_list[i],
        'target': test_target_list[i],
        'node': test_node_list[i],
        'edge': test_edge_list[i],
        'demonstrations': demonstrations[i],
        # Backward-compatible: cũng lưu example đơn (demo đầu tiên)
        'example': demonstrations[i][0]['code'] if demonstrations[i] else '',
        'example_label': demonstrations[i][0]['label'] if demonstrations[i] else '',
    }
    output_data.append(record)

with open('reveal_test_processed.json', 'w', encoding='utf-8') as f:
    json.dump(output_data, f)

print(f'[OK] Đã tạo reveal_test_processed.json với {len(output_data)} hàm')
print(f'Vuln: {sum(1 for d in output_data if d["target"] == 1)}')
print(f'Non-vuln: {sum(1 for d in output_data if d["target"] == 0)}')
print(f'Avg demonstrations per function: {np.mean([len(d["demonstrations"]) for d in output_data]):.1f}')


# ===== CELL 21 =====
import vertexai
from vertexai.generative_models import GenerativeModel

vertexai.init(project='grace-enhanced', location='global')
llm_model = GenerativeModel('publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas')

try:
    response = llm_model.generate_content('Say hello!')
    print(f'Response: {response.text}')
    print('[OK] Vertex AI đã sẵn sàng')
except Exception as e:
    print(f'[LỖI] {e}')
    print('Hãy kiểm tra lại project ID và quyền truy cập.')


# ===== CELL 23 =====
# === basep.py (Baseline) ===
basep_code = '''import vertexai
from vertexai.generative_models import GenerativeModel
import json
import csv
import logging
import math

vertexai.init(project="grace-enhanced", location="global")
model = GenerativeModel("publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas")

templates = {
    1: ("In the above code snippet, check for potential security vulnerabilities "
        "and output either 'Vulnerable' or 'Non-vulnerable'. "
        "You are now an excellent programmer."
        "You are conducting a function vulnerability detection task for C/C++ language."),
}

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
fh = logging.FileHandler('revealmetrics_basep.log')
fh.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logger.addHandler(fh)


def extract_prediction(text):
    text_lower = text.strip().lower()
    if 'non-vulnerable' in text_lower or 'non vulnerable' in text_lower:
        return 0
    elif 'vulnerable' in text_lower:
        return 1
    text_clean = text.strip().replace('`', '').strip()
    if text_clean == '0':
        return 0
    elif text_clean == '1':
        return 1
    return 2


def calculate_mcc(preds, truths):
    """Matthews Correlation Coefficient (C4)."""
    tp = sum(1 for p, t in zip(preds, truths) if p == t == 1)
    tn = sum(1 for p, t in zip(preds, truths) if p == t == 0)
    fp = sum(1 for p, t in zip(preds, truths) if p == 1 and t == 0)
    fn = sum(1 for p, t in zip(preds, truths) if p == 0 and t == 1)
    denom = math.sqrt((tp+fp)*(tp+fn)*(tn+fp)*(tn+fn))
    if denom == 0:
        return 0.0
    return (tp*tn - fp*fn) / denom


def main():
    with open('reveal_test_processed.json', 'r') as f:
        data = json.load(f)

    def calculate_metrics(preds, truths):
        tp = sum(1 for p, t in zip(preds, truths) if p == t == 1)
        tn = sum(1 for p, t in zip(preds, truths) if p == t == 0)
        fp = sum(1 for p, t in zip(preds, truths) if p == 1 and t == 0)
        fn = sum(1 for p, t in zip(preds, truths) if p == 0 and t == 1)
        n = len(preds)
        acc = (tp + tn) / n if n else 0
        prec = tp / (tp + fp) if (tp + fp) else 0
        rec = tp / (tp + fn) if (tp + fn) else 0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0
        return acc, prec, rec, f1

    prediction_ls = []
    ground_truth = []

    for row in data:
        inputCode = row['func'][:4000]
        prompt = inputCode + templates[1]

        try:
            response = model.generate_content(prompt)
            raw = response.text.strip()
        except Exception as e:
            logger.error(f"Error: {e}")
            raw = ""

        prediction = extract_prediction(raw)
        print(f"Raw: {raw[:80]}... => {prediction}")

        prediction_ls.append(prediction)
        ground_truth.append(row['target'])

        with open('revealresults_basep.csv', 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['Prediction', 'Groundtruth'])
            writer.writerows(zip(prediction_ls, ground_truth))

        acc, prec, rec, f1 = calculate_metrics(prediction_ls, ground_truth)
        mcc = calculate_mcc(prediction_ls, ground_truth)
        msg = f"[{len(prediction_ls)}/{len(data)}] Acc:{acc:.4f} P:{prec:.4f} R:{rec:.4f} F1:{f1:.4f} MCC:{mcc:.4f}"
        print(msg)
        logger.info(msg)


if __name__ == '__main__':
    main()
'''

with open('basep.py', 'w', encoding='utf-8') as f:
    f.write(basep_code)
print('[OK] Đã tạo basep.py')

# === llmpre.py (GRACE Enhanced) ===
llmpre_code = '''import vertexai
from vertexai.generative_models import GenerativeModel
import json
import csv
import logging
import math

vertexai.init(project="grace-enhanced", location="global")
model = GenerativeModel("publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas")

templates = {
    1: ("In the above code snippet, check for potential security vulnerabilities "
        "and output either 'Vulnerable' or 'Non-vulnerable'. "
        "You are now an excellent programmer."
        "You are conducting a function vulnerability detection task for C/C++ language."),
    2: "The node information of the function is as follows:",
    3: "The edge information of the function is as follows:",
    4: "Here is an example for you to learn from:",
}

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
fh = logging.FileHandler('revealmetrics_llmpre.log')
fh.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logger.addHandler(fh)


def extract_prediction(text):
    text_lower = text.strip().lower()
    if 'non-vulnerable' in text_lower or 'non vulnerable' in text_lower:
        return 0
    elif 'vulnerable' in text_lower:
        return 1
    text_clean = text.strip().replace('`', '').strip()
    if text_clean == '0':
        return 0
    elif text_clean == '1':
        return 1
    return 2


def calculate_mcc(preds, truths):
    """Matthews Correlation Coefficient (C4)."""
    tp = sum(1 for p, t in zip(preds, truths) if p == t == 1)
    tn = sum(1 for p, t in zip(preds, truths) if p == t == 0)
    fp = sum(1 for p, t in zip(preds, truths) if p == 1 and t == 0)
    fn = sum(1 for p, t in zip(preds, truths) if p == 0 and t == 1)
    denom = math.sqrt((tp+fp)*(tp+fn)*(tn+fp)*(tn+fn))
    if denom == 0:
        return 0.0
    return (tp*tn - fp*fn) / denom


def main():
    with open('reveal_test_processed.json', 'r') as f:
        data = json.load(f)

    def calculate_metrics(preds, truths):
        tp = sum(1 for p, t in zip(preds, truths) if p == t == 1)
        tn = sum(1 for p, t in zip(preds, truths) if p == t == 0)
        fp = sum(1 for p, t in zip(preds, truths) if p == 1 and t == 0)
        fn = sum(1 for p, t in zip(preds, truths) if p == 0 and t == 1)
        n = len(preds)
        acc = (tp + tn) / n if n else 0
        prec = tp / (tp + fp) if (tp + fp) else 0
        rec = tp / (tp + fn) if (tp + fn) else 0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0
        return acc, prec, rec, f1

    prediction_ls = []
    ground_truth = []

    for row in data:
        inputCode = row['func'][:4000]
        inputnode = row.get('node', '')[:2000]
        inputedge = row.get('edge', '')[:2000]

        # === C2: Stratified Demonstrations ===
        demos = row.get('demonstrations', [])
        demo_text = ""
        for demo in demos:
            demo_code = demo.get('code', '')[:3000]
            demo_label = demo.get('label', '')
            demo_text += f"""\n{templates[4]}\n{demo_code}\nThis example is {demo_label}.\n"""

        # Fallback: backward-compatible single example
        if not demo_text:
            inputex = row.get('example', '')[:4000]
            example_label = row.get('example_label', '')
            demo_text = f"""\n{templates[4]}\n{inputex}\nThis example is {example_label}.\n"""

        # === Prompt: code + task + graph + demonstrations ===
        prompt = (
            inputCode + templates[1]
            + templates[2] + inputnode
            + templates[3] + inputedge
            + demo_text
        )

        try:
            response = model.generate_content(prompt)
            raw = response.text.strip()
        except Exception as e:
            logger.error(f"Error: {e}")
            raw = ""

        prediction = extract_prediction(raw)
        print(f"Raw: {raw[:80]}... => {prediction}")

        prediction_ls.append(prediction)
        ground_truth.append(row['target'])

        with open('revealresults_llmpre.csv', 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['Prediction', 'Groundtruth'])
            writer.writerows(zip(prediction_ls, ground_truth))

        acc, prec, rec, f1 = calculate_metrics(prediction_ls, ground_truth)
        mcc = calculate_mcc(prediction_ls, ground_truth)
        msg = f"[{len(prediction_ls)}/{len(data)}] Acc:{acc:.4f} P:{prec:.4f} R:{rec:.4f} F1:{f1:.4f} MCC:{mcc:.4f}"
        print(msg)
        logger.info(msg)


if __name__ == '__main__':
    main()
'''

with open('llmpre.py', 'w', encoding='utf-8') as f:
    f.write(llmpre_code)
print('[OK] Đã tạo llmpre.py')


# ===== CELL 25 =====
#%run basep.py


# ===== CELL 27 =====
#%run llmpre.py


# ===== CELL 29 =====
import math
from sklearn.metrics import matthews_corrcoef, accuracy_score, precision_score, recall_score, f1_score


def load_results(csv_path):
    """Đọc kết quả từ CSV file."""
    preds, truths = [], []
    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            p = int(row['Prediction'])
            t = int(row['Groundtruth'])
            if p in (0, 1):  # Bỏ qua prediction = 2 (invalid)
                preds.append(p)
                truths.append(t)
    return preds, truths


def compute_all_metrics(preds, truths):
    """Tính tất cả metrics bao gồm MCC (C4)."""
    return {
        'Accuracy': accuracy_score(truths, preds),
        'Precision': precision_score(truths, preds, zero_division=0),
        'Recall': recall_score(truths, preds, zero_division=0),
        'F1': f1_score(truths, preds, zero_division=0),
        'MCC': matthews_corrcoef(truths, preds),
    }


# === Load and compare ===
results = {}

for name, csv_path in [('Baseline', 'revealresults_basep.csv'),
                        ('GRACE Enhanced', 'revealresults_llmpre.csv')]:
    if os.path.exists(csv_path):
        preds, truths = load_results(csv_path)
        metrics = compute_all_metrics(preds, truths)
        results[name] = metrics
        print(f'\n=== {name} ({len(preds)} valid predictions) ===')
        for k, v in metrics.items():
            print(f'  {k}: {v:.4f}')
    else:
        print(f'[SKIP] {csv_path} chưa tồn tại')

# === Bảng so sánh ===
if len(results) == 2:
    print('\n' + '='*70)
    print(f'{"Metric":<15} {"Baseline":>12} {"GRACE Enhanced":>16} {"Δ":>10}')
    print('-'*70)
    for metric in ['Accuracy', 'Precision', 'Recall', 'F1', 'MCC']:
        base = results['Baseline'][metric]
        enhanced = results['GRACE Enhanced'][metric]
        delta = enhanced - base
        arrow = '↑' if delta > 0 else ('↓' if delta < 0 else '=')
        print(f'{metric:<15} {base:>12.4f} {enhanced:>16.4f} {delta:>+9.4f} {arrow}')
    print('='*70)


