# GRACE V4 — Enhanced V2, contract-controlled reimplementation

V4 tái lập Enhanced V2 trên nền V3: **C5 graph verbalization, C6 graph
slicing, C7 security-CoT và C8 MMR demo selection**. Mỗi claim cần ablation chỉ
đổi một biến trên cùng target IDs, candidate pool, prompt budget, model và evaluator.

V4 dùng contract tại `../STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`
và snapshot tại `../Grace-with-filters-v2/[CONTRACT]/`. Nó không ghi đè artifact
V1/V2 lịch sử. Mỗi stage có `input/`, `output/`, `code/`, `notebooks/`.

```text
[src]/
├── 00_contract_audit/       # contract/parser/provenance
├── 01_target_manifest/      # target công khai + sealed labels
├── 02_graph_evidence/       # Joern export, raw graph, graph slicing
├── 03_v2_retrieval/         # C1/C2 baseline và C8 MMR control
├── 04_prompt_freeze/        # C5/C7 prompt variants, prompt hashes
├── 05_inference/            # contract-locked raw responses
├── 06_evaluation/           # strict parser, metric, paired comparison
└── 07_ablation_protocol/    # graph/prompt/MMR/order/label-flip controls
```

Không dùng graph placeholder. V4 chỉ graph-grounded khi Joern export thành công
và graph thực xuất hiện trong rendered prompt.
Xem lệnh chạy và ma trận tái sử dụng artifact ở `../GRACE_V3_V4_RUNBOOK.md`.

## Chạy notebook

```powershell
python -m pip install -r requirements-cpu.txt
jupyter lab "[notebooks]/run_full_v4.ipynb"
```

Notebook chỉ nhận một YAML đã đóng băng trong `[CONTRACT]/runs/`; không có cell
để đổi dataset/split/limit/MMR/graph view/model/seed/parser. Mặc định là
`devign_test_full.yaml` và chạy toàn bộ test Devign; dùng `reveal_test_full.yaml`
để chạy test ReVeal riêng. Hai YAML smoke validation 25 mẫu vẫn được giữ để kiểm
tra kỹ thuật. Đặt `JOERN_HOME`, `VERTEX_PROJECT`, `VERTEX_LOCATION` trong
environment của máy chạy; chúng là thông tin triển khai và được ghi vào ledger,
không phải biến thí nghiệm. Pipeline không có notebook GPU hoặc Kaggle: Joern
chạy local/WSL/Linux bằng CPU/RAM và inference gọi Vertex từ xa. Một ablation phải
có YAML mới được review để chỉ thay đúng một biến.

Riêng stage MMR retrieval, notebook đặt `RETRIEVAL_WORKERS = 4`: bốn process
CPU xử lý các target song song; scoring, candidate pool, công thức MMR và số
demo không đổi. Train-demo features được cache một lần thay vì tính lại cho mỗi
target. Checkpoint vẫn ghi từng target và ledger ghi số worker. Khi đổi code,
notebook chỉ migrate checkpoint single-worker cũ nếu config, input hashes và
fingerprint legacy đã biết khớp; nếu không thì không resume nhầm.
