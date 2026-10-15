"""Generate the six runnable entry notebooks without copying the engine."""
from pathlib import Path
import json
import hashlib

BASE = Path(__file__).resolve().parent.parent


def markdown(text):
    return {"cell_type":"markdown","id":hashlib.sha256(text.encode()).hexdigest()[:12],"metadata":{},"source":text.splitlines(keepends=True)}


def code(text):
    return {"cell_type":"code","id":hashlib.sha256(text.encode()).hexdigest()[:12],"execution_count":None,"metadata":{},"outputs":[],"source":text.splitlines(keepends=True)}


def notebook(variant, dataset):
    return {
        "nbformat":4,"nbformat_minor":5,
        "metadata":{"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python"}},
        "cells":[
            markdown(f"# GRACE reproduced {variant}-based — contract v2\n\nĐối chứng theo contract cho {dataset}. Đọc README và `RESEARCH.md` trước khi so sánh. Đây là tái lập có các thích nghi đã công khai; không phải khôi phục bit-for-bit run tác giả.\n\nNotebook dùng Python/WSL hiện có, Joern và CodeT5 local. Các stage ghi checkpoint/manifest riêng; hai profile dùng chung cache đã xác minh. Cấu hình hiện tại chạy full test, prepare, freeze và inference Vertex AI với tối đa 10 request đồng thời; Joern dùng 4 worker."),
            code(f'''from pathlib import Path
import sys, json, os
ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents]
            if (p / "GRACE-original-code").is_dir() and (p / "Graduation-Project").is_dir())
sys.path.insert(0, str(ROOT / "Graduation-Project/Ablation_V2/Reproduced-Code-Based"))
import importlib
import reproduction_pipeline
reproduction_pipeline = importlib.reload(reproduction_pipeline)
Config, Pipeline = reproduction_pipeline.Config, reproduction_pipeline.Pipeline

DATASET = {dataset!r}
SPLIT = "test"  # full frozen test cohort
MODEL_DIR = str(ROOT / (
    "Graduation-Project/Ablation_V2/Reproduced-Code-Based/"
    "kaggle_gpu_job/downloads/"
    "quangdung1111-grace-kaggle-gpu-ipynb/downloads/model"
))
BATCH_SIZE = 4  # lower peak RAM for CodeT5
WORKERS = 4  # up to four Joern processes at a time
INFERENCE_WORKERS = 10  # concurrent Vertex AI requests; independent of Joern
JOERN_SHARD_INDEX = int(os.environ.get("JOERN_SHARD_INDEX", "0"))
JOERN_SHARD_COUNT = int(os.environ.get("JOERN_SHARD_COUNT", "1"))
MAX_TARGETS = None  # full train and full frozen test cohort
RUN_PREPARE = True
FREEZE = True
RUN_INFERENCE = True
if JOERN_SHARD_COUNT > 1:
    FREEZE = False
    RUN_INFERENCE = False  # shards only build Joern graph caches; no Vertex calls
config = Config(variant={variant!r}, dataset=DATASET, split=SPLIT,
                root=ROOT, model_dir=MODEL_DIR, max_targets=MAX_TARGETS, batch_size=BATCH_SIZE,
                workers=WORKERS, inference_workers=INFERENCE_WORKERS,
                joern_shard_index=JOERN_SHARD_INDEX, joern_shard_count=JOERN_SHARD_COUNT,
                reuse_legacy_reveal_test_embeddings=(DATASET == "reveal"))
pipeline = Pipeline(config)
print("Python:", sys.executable)
print("Joern:", os.environ.get("JOERN_HOME"))
print("Output:", pipeline.output)
'''),
            markdown("## Cách chạy\n\nChọn **kernel venv WSL hiện có → Restart Kernel → Run All**. Notebook chạy trực tiếp trong venv được chọn; cell cấu hình in đường dẫn Python và Joern để đối chiếu. Cấu hình `.env` được nạp tự động. Không cần khởi động batch khi chạy notebook thủ công. Chạy từng notebook một trên cùng cache vì pipeline có khóa.\n\nCache/checkpoint hợp lệ được giữ và tái sử dụng khi Run All lại. Joern tối đa 4 worker; `INFERENCE_WORKERS=10` là riêng cho Vertex.\n\nĐể chia Joern qua nhiều máy, đặt cùng `JOERN_SHARD_COUNT=N` và mỗi máy đặt `JOERN_SHARD_INDEX` khác nhau từ 0 đến N-1. Mỗi máy dùng checkout/cache riêng; Run All sẽ chỉ tạo shard và tự tắt freeze/inference. Chuyển các file `joern_shard_*.zip` về một máy rồi chạy `python reproduction_pipeline.py merge-joern-shards --joern-shard-archives shard_000.zip ...`; sau đó chạy prepare đầy đủ không shard để hoàn tất prompts. Shard được chia theo SHA-256 code nên cùng hàm không bị parse hai lần."),
            markdown("## 1. Audit data và khả năng tái sử dụng\n\nXác minh SHA-256 parquet, cohort test đã freeze, ID/code hash, full train và source code cạnh CPG binary. Pool loại mọi bản sao code mục tiêu. ReVeal validation được tạo bằng adapter canonical, Devign validation giữ cohort của Full."),
            code('audit = pipeline.audit()\nprint(json.dumps(audit, ensure_ascii=False, indent=2))\n'),
            markdown("## 2. Chuẩn bị retrieval, whole CPG và prompt\n\nĐặt `RUN_PREPARE=True` ở cell cấu hình rồi chạy lại. Pipeline dùng cùng initial top-50 với Full, chọn semantic top-5, rerank lexical/syntactic rồi lấy một demo train có nhãn. Profile code: whitening/IP và sequence ratio trên AST edge strings; profile paper: t-SNE/L2 và Joern AST SimSBT. CodeT5 checkpoint và các lựa chọn paper chưa quy định được ghi vào manifest.\n\nCPG binary chỉ tái sử dụng khi source hash khớp; xuất whole GraphML/AST/CFG/PDG vào cache mới. CPG thiếu mới chạy Joern parse. CodeT5 dùng pooling CLS theo notebook gốc cho cả hai dataset/profile. Riêng ReVeal bật tái sử dụng test vector cũ sau khi kiểm tra code hash đúng thứ tự, tokenizer file trùng, và encoder notebook ghi nhận pooling CLS. Train được encode lại bằng checkpoint hiện tại để cùng cách pooling. Model weight revision cũ chưa xác minh và được đánh dấu giả định trong provenance. Devign không dùng positional cache cũ. GraphVerb đã slice không được cắm vào baseline. Lần đầu có thể tốn thời gian cho embedding và graph của các demo; lần sau dùng cache có fingerprint."),
            code('if RUN_PREPARE:\n    prepared = pipeline.prepare()\n    print("Prepared:", prepared["status"])\nelse:\n    print("Audit only. Set RUN_PREPARE=True to prepare all stages.")\n'),
            markdown("## 3. Freeze cấu hình và prompt\n\nSau khi xem prompt/manifest trên validation, chốt cấu hình. Nếu chuyển sang test, chạy audit và prepare trên toàn bộ test rồi freeze artefact đó. Freeze kiểm tra drift ở inference; nó không biến test đã dùng trước đây thành test mới."),
            code('if FREEZE:\n    frozen = pipeline.freeze()\n    print("Frozen:", pipeline.output / "freeze.json")\n'),
            markdown("## 4. Inference và evaluation chung\n\nChạy sau prepare + freeze. Thiết lập `VERTEX_PROJECT` và `VERTEX_LOCATION` trong môi trường trước khi mở notebook. `INFERENCE_WORKERS=10` giới hạn số request Vertex đồng thời; mỗi worker tái sử dụng client riêng, một luồng ghi checkpoint khi từng request hoàn thành. Model, temperature, seed, max tokens và retry lấy trực tiếp từ contract. Checkpoint chỉ tái sử dụng nếu prompt và cấu hình inference trùng. File kết quả cuối giữ thứ tự target; label mục tiêu chỉ dùng tại evaluator."),
            code('if RUN_INFERENCE:\n    metrics = pipeline.infer()\n    print(json.dumps(metrics, ensure_ascii=False, indent=2))\nelse:\n    print("No API requests. RUN_INFERENCE=False.")\n'),
            markdown("## Cách diễn giải\n\nSo sánh Full với bản tái lập này cho tác động tổng hợp của phương pháp cải tiến trong điều kiện contract. Leave-one-out hiện tại trả lời đóng góp từng factor trong Full. Hai phép so sánh có mục đích khác nhau. Tắt mọi No-C hiện có không tự khôi phục GRACE: graph gốc phải còn, retrieval gốc phải được thay lại, và metric contract vẫn giữ.")
        ]
    }


if __name__ == "__main__":
    for variant,folder in (("code","Reproduced-Code-Based"),("paper","Reproduced-Paper-Based")):
        for dataset in ("devign","reveal"):
            path=BASE/folder/dataset/"full-pipeline.ipynb"
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(notebook(variant,dataset),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        (BASE/folder/"full-pipeline.ipynb").write_text(json.dumps(notebook(variant,"devign"),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
