# GRACE V3 — Enhanced V1, contract-controlled reimplementation

V3 tái lập cấu hình xác nhận của Enhanced V1: **C1 tri-signal retrieval + C2
stratified demonstration selection + C4 shared evaluation**. Nó không gồm
C3/GEPA trong cấu hình chính vì audit trước đó cho thấy class bias.

V3 chỉ đọc contract chung tại `../STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`
và snapshot ghim tại `../Grace-with-filters-v2/[CONTRACT]/`; không sao chép data
hoặc sửa nhãn. Mỗi stage có `input/`, `output/`, `code/`, `notebooks/`.

```text
[src]/
├── 00_contract_audit/       # contract, parser, provenance
├── 01_target_manifest/      # public target + sealed label sidecar
├── 02_graph_evidence/       # Joern raw nodes/edges, coverage audit
├── 03_v1_retrieval/         # C1/C2, không đọc target label khi rank
├── 04_prompt_freeze/        # prompt V1, hash + demo ID
├── 05_inference/            # raw response, retry/invalid theo contract
├── 06_evaluation/           # strict parser + metric + paired comparison
└── 07_ablation_protocol/    # controls, run ledger, test freeze
```

Trình tự: audit → validation Devign/ReVeal cùng protocol → manual review/random
control → chọn một config → freeze → test. Không gộp metric Devign/ReVeal.
Xem lệnh chạy và ma trận tái sử dụng artifact ở `../GRACE_V3_V4_RUNBOOK.md`.

## Chạy notebook

```bash
source /home/yungn/.venvs/lab-thay-tho-grace-v3/bin/activate
cd "/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/GRACE_V3_EnhancedV1_Contracted"
python -m jupyter lab "[notebooks]/run_full_v3.ipynb"
```

Notebook chỉ nhận một YAML đã đóng băng trong `[CONTRACT]/runs/`; không có cell
để đổi dataset/split/limit/model/seed/parser. Mặc định là `devign_test_full.yaml`
và chạy toàn bộ test Devign; dùng `reveal_test_full.yaml` để chạy test ReVeal
riêng. Hai YAML smoke validation 25 mẫu vẫn được giữ để kiểm tra kỹ thuật. Đặt
`JOERN_HOME` trong environment của máy chạy. Runner tự nạp `VERTEX_PROJECT` và
`VERTEX_LOCATION` từ `Graduation-Project/.env`; biến đã export trực tiếp sẽ được
ưu tiên hơn. Các giá trị này là thông tin triển khai và được ghi vào ledger,
không phải biến thí nghiệm.
Pipeline không có notebook GPU hoặc Kaggle: Joern chạy local/WSL/Linux bằng CPU/RAM
và inference gọi Vertex từ xa.

## Checkpoint và resume

Các stage `retrieve`, `prompts`, `infer` và `evaluate` ghi checkpoint JSONL sau
mỗi record hoàn tất, flush/fsync xuống đĩa, kèm file `*.progress.json`. Khi stage
thành công, output chuẩn (`retrievals.jsonl`, `prompts.jsonl`,
`raw_responses.jsonl`, `predictions.jsonl`) được dựng lại theo đúng thứ tự và
thay thế atomically. Nếu kernel/WSL bị dừng, chạy lại đúng cell stage đó trong
notebook: nó nạp các hàng đã checkpoint và chỉ tiếp tục phần còn thiếu. Không
xóa file checkpoint nếu muốn resume. Fingerprint ràng buộc checkpoint với code,
input và cấu hình; thay đổi chúng sẽ tạo checkpoint mới thay vì trộn kết quả
của hai lượt khác nhau. Với inference, response đã checkpoint sẽ không gọi
Vertex lần nữa khi resume.
