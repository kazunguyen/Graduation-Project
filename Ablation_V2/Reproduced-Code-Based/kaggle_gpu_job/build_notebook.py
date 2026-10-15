"""Build a standalone notebook with pinned provenance and exact engine source."""
from pathlib import Path
import hashlib, json

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent
ROOT = ENGINE.parents[2]
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
old = json.loads((ENGINE / 'gpu_embedding_job/runtime/payload/input_manifest.json').read_text())
contract = ROOT / 'Graduation-Project/STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml'
dm = ROOT / 'Graduation-Project/Grace-with-filters-v2/[CONTRACT]/datasets/dataset_manifest.json'
frozen = ENGINE / 'gpu_embedding_job/runtime/payload/inputs/devign/validation.jsonl'
pin = dict(schema='grace_kaggle_pinned_v1', contract_sha256=sha(contract),
    worker_sha256=sha(HERE / 'worker.py'),
    full_devign_validation_identity='040fe1b91b740402485a2a81fd737fe27aa0e37eadd2681f9b5f82e3586f2acb',
    contract_text=contract.read_text(encoding='utf-8'), dataset_manifest_sha256=sha(dm),
    dataset_manifest=json.loads(dm.read_text()), source_pipeline_sha256=sha(ENGINE / 'reproduction_pipeline.py'),
    checkpoint_revision=old['checkpoint_revision'],
    checkpoint={p.split('/', 1)[1]: h for p, h in old['files'].items() if p.startswith('model/')},
    cohorts=old['datasets'], devign_validation_frozen=[(r['record_id'], r['code_sha256'])
        for r in map(json.loads, frozen.read_text(encoding='utf-8').splitlines())],
    sources={'devign': {'repo': 'DetectVul/devign', 'revision': 'db50acfa25d02fe99e9d50064b613fae3e934b11'},
             'reveal': {'repo': 'claudios/ReVeal', 'revision': '71f62e1e6e2053173e7de31a342d2c38b3fe2dcc'}})
assert len(pin['devign_validation_frozen']) == 2604
assert pin['source_pipeline_sha256'] == old['source_pipeline_sha256']
pin = json.loads(json.dumps(pin))  # identical JSON types in notebook, export and importer
(HERE / 'pinned_manifest.json').write_text(json.dumps(pin, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def cell(text, kind='code'):
    result = dict(cell_type=kind, metadata={}, source=text.splitlines(keepends=True),
                  id=hashlib.sha256(text.encode()).hexdigest()[:12])
    if kind == 'code': result.update(execution_count=None, outputs=[])
    return result

embedded = {'reproduction_pipeline.py': (ENGINE / 'reproduction_pipeline.py').read_text(encoding='utf-8'),
            'worker.py': (HERE / 'worker.py').read_text(encoding='utf-8')}
cells = [
cell('''# GRACE Code/Paper — Kaggle GPU, full pinned Devign + ReVeal

Kaggle: **Settings → Accelerator → GPU**, bật **Internet**, rồi **Run All**.
Notebook tự chứa worker và source engine; không cần upload repo/dataset/model.

Tải đúng commit HF và kiểm tra SHA256 từng Parquet và checkpoint CodeT5 trước khi chạy.
Devign: train **21854**, validation **2732**, test **2732**.
ReVeal: train **18187**, validation **2273**, test **2274**.
Ngoài full validation Devign, xuất thêm cache cohort **2604** mẫu của pipeline cũ (đúng ID, thứ tự, code hash).
Không resplit, balance, sample hay lấy nhãn target để fit model/projection.

CodeT5 dùng một GPU, FP32, masked mean, max_length=512, seed=42; cùng cache cho code/paper.
Whitening train-only và t-SNE transductive train+full target được chạy bằng đúng NumPy/sklearn của engine.
GPU cuML t-SNE không thay thế sklearn Barnes–Hut vì khác thuật toán.
Joern/AST/SimSBT chạy CPU ở local; Qwen theo contract gọi Vertex API, không phải model chạy trên Kaggle GPU.
Notebook không sinh prompt hoặc gọi LLM.
''', 'markdown'),
cell('''# Cài trước khi import thư viện. Giữ bản torch CUDA của Kaggle.
import subprocess, sys
subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q',
    'transformers==5.5.3', 'scikit-learn==1.8.0', 'pyarrow==23.0.1', 'huggingface_hub>=1.5,<2'])
'''),
cell('''from pathlib import Path
import os, json, sys
os.environ['CUBLAS_WORKSPACE_CONFIG'] = ':4096:8'
os.environ['TOKENIZERS_PARALLELISM'] = 'false'
os.environ['OMP_NUM_THREADS'] = '4'
os.environ['OPENBLAS_NUM_THREADS'] = '4'
DATASETS = ('devign', 'reveal')
BATCH_SIZE = 16             # tự giảm batch khi GPU OOM; giữ đủ tất cả mẫu
CHECKPOINT_BATCHES = 50
RUN_PROJECTIONS = True     # exact whitening + sklearn t-SNE trên CPU Kaggle
PROJECTION_ROLES = ('test', 'validation')
RESUME_FROM = None         # ví dụ '/kaggle/input/my-grace-output/grace_kaggle_output'
OUTPUT = Path('/kaggle/working/grace_kaggle_output')
SOURCE = Path('/kaggle/working/grace_kaggle_source')
SOURCE.mkdir(parents=True, exist_ok=True)
'''),
cell('EMBEDDED = ' + repr(embedded) + '\nPINNED = ' + repr(pin) + '''
for name, source in EMBEDDED.items():
    (SOURCE / name).write_bytes(source.encode('utf-8'))
sys.path.insert(0, str(SOURCE))
from reproduction_pipeline import file_hash
assert file_hash(SOURCE / 'reproduction_pipeline.py') == PINNED['source_pipeline_sha256']
assert file_hash(SOURCE / 'worker.py') == PINNED['worker_sha256']
import torch
assert torch.cuda.is_available(), 'Bật Accelerator GPU trong Kaggle Settings'
assert tuple(map(int, torch.__version__.split('+')[0].split('.')[:2])) >= (2, 6), 'Cần torch >=2.6 để load checkpoint .bin an toàn'
print('GPU:', torch.cuda.get_device_name(0), '| torch:', torch.__version__)
from worker import Job
job = Job(PINNED, OUTPUT, BATCH_SIZE, CHECKPOINT_BATCHES, RESUME_FROM)
'''),
cell('''# Devign trước, ReVeal sau. Cache train dùng chung test/validation/code/paper.
job.run(DATASETS, project=RUN_PROJECTIONS, projection_roles=PROJECTION_ROLES)
'''),
cell('''from IPython.display import FileLink, display
for artifact in sorted(OUTPUT.parent.glob('grace_kaggle_*.*')):
    if artifact.suffix not in ('.zip', '.json'): continue
    display(FileLink(str(artifact)))
print(json.dumps(job.status, ensure_ascii=False, indent=2)[:6000])
'''),
cell('''## Checkpoint và đưa kết quả về local

Download `grace_kaggle_all.zip` và sidecar `.json` trong Output; notebook còn xuất milestone Devign/ReVeal.
`shared_cache/codet5` chứa `.npy` FP32, metadata `.json`, ordered `.index.jsonl`.
`shared_cache/projections` chứa whitening/t-SNE `.npy` + metadata, tương thích engine hiện tại.
`status.json` ghi dataset/cohort, model, source, runtime, GPU và SHA256 của từng artifact.

Checkpoint batch nằm trong `grace_kaggle_output/checkpoints` và `.partial.npy`.
Rerun cùng session tự resume. Để resume session khác, lưu Output thành Kaggle Dataset,
Add Input vào notebook mới rồi đặt `RESUME_FROM` tới folder `grace_kaggle_output`.
Notebook xác minh prefix hoàn tất, spec và runtime trước khi resume; không coi phần chưa checkpoint là hoàn tất.
Kaggle không bảo đảm giữ file working nếu session bị mất trước khi bạn lưu Output.
Projection t-SNE checkpoint theo từng cohort hoàn chỉnh; ngắt giữa fit thì chạy lại cohort đó.

Ở WSL của repo, chạy:
```
python3 Graduation-Project/Ablation_V2/Reproduced-Code-Based/kaggle_gpu_job/import_results.py /path/to/grace_kaggle_all.zip
```
Importer xác minh archive, contract/model/source/data/ID và từng cache trước khi publish vào cache dùng chung.
Sau đó dùng lại hai notebook full-pipeline local; CPG/Joern và inference vẫn theo contract local.
Xóa `/kaggle/working/downloads` khi đã tải/lưu Output nếu cần tiết kiệm đĩa. Không xóa checkpoints trước khi resume xong.
''', 'markdown')]
notebook = dict(cells=cells, metadata=dict(kernelspec=dict(display_name='Python 3', language='python', name='python3'),
    language_info=dict(name='python', version='3.11'), kaggle=dict(isInternetEnabled=True, accelerator='gpu',
    isGpuEnabled=True)), nbformat=4, nbformat_minor=5)
(HERE / 'grace-kaggle-gpu.ipynb').write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print('Built standalone notebook:', HERE / 'grace-kaggle-gpu.ipynb')
