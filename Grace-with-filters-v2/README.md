# Delta-GRACE: sàng lọc lỗ hổng theo quan hệ nhân quả của bản vá và đồ thị

Delta-GRACE là pipeline thử nghiệm mới cho GRACE. Hướng này **không** thêm đầu
dự đoán thứ hai và không dùng chính sách đảo nhãn trực tiếp. Thay vào đó, nó
thay các ví dụ neo theo nhãn bằng bằng chứng rút từ những bản vá lỗ hổng thật:

```text
Cặp hàm trước/sau bản vá của Big-Vul (train)
  -> thẻ bằng chứng bản vá (diff + sink/guard + độ lệch CPG/PDG)
  -> truy hồi không dùng nhãn cho hàm mục tiêu
  -> một LLM: trước vá không an toàn, sau vá an toàn, hoặc chưa đủ bằng chứng
  -> parser dùng chung nghiêm ngặt + đánh giá có xét độ bao phủ
```

Giả thuyết có thể bác bỏ: **độ lệch bản vá thật nối điều kiện bảo vệ (`guard`)
với điểm sử dụng nguy hiểm (`sink`) giúp phân biệt nhân quả tốt hơn các ví dụ
chỉ tương đồng mã nguồn**. F1 đơn lẻ không phải bằng chứng thành công; MCC và
balanced accuracy kèm khoảng tin cậy ghép cặp là tiêu chí ra quyết định chính.

## Nguyên tắc bắt buộc cho mọi lần chạy

- `[CONTRACT]/` là đầu vào dùng chung, bất biến. Không tải lại dữ liệu từ
  `@main`, không sửa nhãn, không thay parser nghiêm ngặt.
- Big-Vul `train` là kho tri thức bản vá. Không được đưa cặp validation/test
  vào kho; khi truy hồi phải loại cùng commit và mã nguồn khớp hoàn toàn.
- Nhãn mục tiêu chỉ được giữ ở `sealed_label` để đánh giá. Xếp hạng thẻ và tạo
  prompt tuyệt đối không được đọc nhãn này.
- Phản hồi LLM không hợp lệ vẫn là không hợp lệ, không ép về lớp `0`; phải báo
  cáo tỷ lệ này như độ bao phủ.
- Thẻ có `graph_status` khác `joern_exported` chỉ dùng cho dry-run/duyệt thủ
  công. Kết luận có cơ sở đồ thị phải dùng artifact thẻ đã export.
- Cố định model, ID mục tiêu, tập thẻ, prompt, ngân sách và tham số lấy mẫu trên
  split phát triển trước khi xem bất kỳ kết quả test cuối cùng nào.

## Cấu trúc thư mục

```text
Grace-with-filters-v2/
├── [CONTRACT]/                         # dữ liệu, schema, parser, prompt đã chốt
├── [data]/                             # mount cục bộ tùy chọn, không là đầu vào ẩn
├── [docs]/                             # ghi chú nghiên cứu và rubric duyệt thủ công
├── [src]/
│   ├── _shared/delta_common.py          # adapter/helper xác định được
│   ├── 00_target_manifest/              # input/ output/ code/ notebook
│   ├── 01_contract_audit/               # input/ output/ code/ notebook
│   ├── 02_patch_pair_index/             # input/ output/ code/ notebook
│   ├── 03_patch_evidence/               # input/ output/ code/ notebook
│   ├── 04_causal_retrieval/             # input/ output/ code/ notebook
│   ├── 05_causal_inference/             # input/ output/ code/ notebook Vertex
│   ├── 06_evaluation/                   # input/ output/ code/ notebook
│   └── 07_v1_v2_protocol/               # cohort registry Devign/ReVeal × V1/V2
└── requirements-cpu.txt
```

Mỗi bước đánh số đều có `input`, `output`, `code` và notebook có thể chạy.
Notebook chỉ là bộ khởi chạy mỏng; logic nằm trong `code/` để cùng một lệnh có
thể chạy cục bộ hoặc trên CI. File runtime trong `output/` bị Git bỏ qua; hãy
lưu thư mục chạy đã chọn cùng manifest của nó.

## Điều kiện chuẩn bị

Chạy tại thư mục này:

```bash
python3 -m pip install -r requirements-cpu.txt
python3 "[CONTRACT]/verify_contract.py"
```

Các bước CPU cần Python 3.10+ và `pyarrow`. Lần chạy cuối có cơ sở đồ thị cần
một bản **Joern cho Linux/WSL** đã ghim phiên bản, chứa `joern-parse` và
`joern-export`. Script export tự đọc `JOERN_HOME` từ
`Graduation-Project/.env` (chỉ dùng biến môi trường hiện tại nếu file này
không khai báo); `--joern-home` dùng khi muốn ghi đè. Biến này có thể trỏ tới thư mục chứa binary, thư mục
cha có `joern-cli/`, hoặc thư mục gốc của bundle Joern Linux/WSL. Không truyền
đường dẫn Windows như `D:\tools\joern`. Bước 05 cần Application Default
Credentials cho Vertex AI, cùng project/location nơi backbone đã ghim trong
contract được bật.

Joern là tác vụ nặng **CPU/RAM trên Linux/WSL**. Chạy export trực tiếp bằng
notebook hoặc lệnh của bước 03; runner checkpoint từng card để có thể resume
sau khi dừng. Card lỗi export không được thay bằng graph rỗng.

## Chạy pipeline

### 01 — Kiểm tra contract và parser

```bash
python3 "[src]/01_contract_audit/code/audit_contract.py"
python3 "[src]/01_contract_audit/code/audit_legacy_dung_runs.py"
```

Hai lệnh ghi hash file, kiểm tra cột dữ liệu và các ca kiểm thử parser nghiêm
ngặt. Lệnh thứ hai chỉ đọc artifact V1/V2 cũ của Dũng: nó ghi khả năng
re-parse, graph thực sự đã vào prompt hay chưa, và độ tập trung của demo.
Không chuyển sang bước suy luận mới nếu contract audit thất bại hoặc báo cáo
legacy còn chỉ ra artifact chưa truy vết được.

### 00 — Tách nhãn đánh giá khỏi target công khai

```bash
python3 "[src]/00_target_manifest/code/build_target_manifest.py" \
  --dataset devign --split validation \
  --output-dir "[src]/00_target_manifest/output/devign_validation"
python3 "[src]/00_target_manifest/code/build_target_manifest.py" \
  --dataset reveal --split validation \
  --output-dir "[src]/00_target_manifest/output/reveal_validation"
```

Lệnh này tạo `targets.jsonl` không có nhãn cho retrieval/prompt và
`sealed_labels.jsonl` chỉ dành cho evaluator. Không đưa file nhãn vào bước 04
hoặc 05.

### 07 — Khóa cohort V1/V2 trước inference

Stage này không chạy LLM và không đọc nhãn. Nó tạo run card cho bốn ô Devign /
ReVeal × V1 / V2, buộc hai version trong cùng dataset dùng chung target ID.

```bash
python3 "[src]/07_v1_v2_protocol/code/build_experiment_registry.py" \
  --devign-targets "[src]/00_target_manifest/output/devign_validation/targets.jsonl" \
  --reveal-targets "[src]/00_target_manifest/output/reveal_validation/targets.jsonl" \
  --output-dir "[src]/07_v1_v2_protocol/output/validation"
```

Trước khi chạy V1, điền vào run ledger mapping chính xác implementation GRACE
baseline, retriever, prompt và fallback đang dùng. V2 là Delta-GRACE. Không
được gọi `experiment_registry.json` là kết quả inference; đây chỉ là preflight
artifact để ngăn hai version chạy lệch cohort. Devign và ReVeal luôn được báo
cáo riêng, không gộp metric.

### 02 — Lập chỉ mục cặp bản vá thật

```bash
# Toàn bộ kho tri thức bản vá: chỉ dùng train theo contract
python3 "[src]/02_patch_pair_index/code/build_patch_pairs.py"
```

Chỉ dòng Big-Vul có `vul=1` và `func_before` khác `func_after` mới vào
`patch_pairs.jsonl`. Các cặp trùng hoàn toàn bị loại; CVE/project/commit được
giữ làm metadata kiểm soát rò rỉ.

### 03 — Tạo bằng chứng bản vá và export đồ thị

```bash
python3 "[src]/03_patch_evidence/code/build_evidence_cards.py"

# Tự đọc JOERN_HOME trong Graduation-Project/.env.
python3 "[src]/03_patch_evidence/code/export_joern_cpg.py" && \
  python3 "[src]/03_patch_evidence/code/attach_joern_graph.py" --only-exported
```

Export Joern mặc định chạy tối đa hai thẻ song song, in tiến độ sau mỗi 10 thẻ
và checkpoint từng thẻ vào `cpg_export_manifest.jsonl`. Nếu bị dừng, chạy lại
chính lệnh trên để tiếp tục; các thẻ đã có checkpoint không bị chạy lại. Khi
WSL thiếu RAM, giảm xuống một worker bằng `--workers 1`. Chỉ dùng
`--limit N` để chạy thêm tối đa N thẻ mới khi smoke test.

Thứ tự bắt buộc là `joern-parse -> joern-export`. Lệnh, stderr và return code
được lưu cho từng hàm trước/sau; lỗi không thể biến thành đồ thị rỗng giả. Lệnh
cuối tạo `patch_evidence_cards_with_cpg.jsonl`, là file thẻ duy nhất được phép
dùng trong lần chạy LLM có cơ sở đồ thị.

Trước suy luận, hãy duyệt độc lập một mẫu thẻ đã làm mù: sink, biến liên quan,
guard, guard có thật sự bảo vệ sink hay không, và bằng chứng dòng mã. So sánh
với thẻ chọn ngẫu nhiên; không xác thực truy hồi bằng chính điểm số xếp hạng.

### 04 — Truy hồi bằng chứng bản vá không dùng nhãn

```bash
python3 "[src]/00_target_manifest/code/build_target_manifest.py" \
  --dataset devign --split validation --max-targets 25 \
  --output-dir "[src]/00_target_manifest/output/dry_run_25"

# Dry-run nhỏ trên tập phát triển
python3 "[src]/04_causal_retrieval/code/retrieve_patch_cards.py" \
  --targets-jsonl "[src]/00_target_manifest/output/dry_run_25/targets.jsonl" \
  --cards "[src]/03_patch_evidence/output/patch_evidence_cards_with_cpg.jsonl" \
  --dataset devign --split validation --max-targets 25

# Lần chạy phát triển đã cố định
python3 "[src]/00_target_manifest/code/build_target_manifest.py" \
  --dataset devign --split validation
python3 "[src]/04_causal_retrieval/code/retrieve_patch_cards.py" \
  --cards "[src]/03_patch_evidence/output/patch_evidence_cards_with_cpg.jsonl" \
  --dataset devign --split validation --top-k 2
```

Bộ xếp hạng chỉ dùng token mã, độ chồng lấp call/sink và guard. Nó không phân
tầng theo nhãn mục tiêu, cũng không ép mỗi lớp phải có một ví dụ. Toàn bộ ID
thẻ và thành phần điểm số được ghi để duyệt mù. Rò rỉ cùng commit và mã khớp
hoàn toàn đã bị chặn; vẫn phải audit project/near-duplicate trước khi kết luận
liên bộ dữ liệu.

Trước inference, tạo mẫu review mù và kiểm tra các selected card có cùng commit,
mã trùng hoặc near-duplicate hay không:

```bash
python3 "[src]/04_causal_retrieval/code/audit_retrieval.py" \
  --retrievals "[src]/04_causal_retrieval/output/devign_validation/retrievals.jsonl" \
  --cards "[src]/03_patch_evidence/output/patch_evidence_cards_with_cpg.jsonl" \
  --output-dir "[src]/04_causal_retrieval/output/devign_validation/audit"
```

### 05 — Đóng băng prompt và suy luận Vertex theo contract

```bash
python3 "[src]/05_causal_inference/code/build_prompts.py"
```

Mở `[src]/05_causal_inference/notebooks/05_vertex_inference.ipynb` trong môi
trường có Vertex Application Default Credentials. Runner đọc trực tiếp model,
provider, temperature, seed, số token tối đa và chính sách retry từ
`STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`; không cho ghi đè model.
Chạy:

```bash
python3 "[src]/05_causal_inference/code/run_vertex_inference.py" \
  --project "YOUR_VERTEX_PROJECT" --location "YOUR_VERTEX_LOCATION"
```

Bước suy luận chỉ gọi Vertex: không được tạo lại truy hồi hay prompt. Lưu
`raw_responses.jsonl` và manifest. Request hết retry được ghi không hợp lệ sau
năm lần exponential backoff theo contract. Template dùng chung và quy ước dòng
cuối `0`/`1` được dùng nguyên vẹn.

### 06 — Parse và đánh giá

```bash
python3 "[src]/06_evaluation/code/evaluate_predictions.py"

# Baseline đã cố định, có ID bản ghi tương ứng để so sánh ghép cặp.
python3 "[src]/06_evaluation/code/evaluate_predictions.py" \
  --baseline "path/to/baseline_predictions.jsonl"
```

Evaluator đọc nhãn từ `00_target_manifest/output/sealed_labels.jsonl`, không
đọc nhãn từ retrieval, prompt hay raw-response artifact. Với run pairwise,
truyền thêm `--sealed-labels "[src]/06_evaluation/output/pairwise_sealed_labels.jsonl"`.

Kết quả gồm trạng thái parser thô, độ bao phủ hợp lệ, confusion matrix,
Accuracy/Precision/Recall/F1/MCC/balanced accuracy, tỷ lệ dự đoán dương,
baseline luôn-dễ-tổn-thương / luôn-không-tổn-thương và (nếu có baseline)
khoảng tin cậy bootstrap ghép cặp cho chênh lệch F1/MCC.

Đối chứng hướng nhân quả: tạo mục tiêu Big-Vul trước/sau bản vá ở tập giữ lại,
rồi đưa chúng qua cùng retrieval, prompt, Vertex và đánh giá trong output riêng:

```bash
python3 "[src]/06_evaluation/code/build_pairwise_cases.py" --split validation --limit-pairs 50
python3 "[src]/04_causal_retrieval/code/retrieve_patch_cards.py" \
  --targets-jsonl "[src]/06_evaluation/output/pairwise_cases.jsonl" \
  --cards "[src]/03_patch_evidence/output/patch_evidence_cards_with_cpg.jsonl" \
  --dataset bigvul --split validation \
  --output-dir "[src]/04_causal_retrieval/output/pairwise"
python3 "[src]/05_causal_inference/code/build_prompts.py" \
  --retrievals "[src]/04_causal_retrieval/output/pairwise/retrievals.jsonl" \
  --output-dir "[src]/05_causal_inference/output/pairwise"
```

Chạy Vertex runner với file prompt pairwise rồi đánh giá raw response trong
`output/pairwise`. `metrics.json` có `pairwise_causal_accuracy`: tỷ lệ cặp hoàn
chỉnh mà trước vá không an toàn được dự đoán `1`, sau vá an toàn được dự đoán
`0`.

## Các ablation bắt buộc, có kiểm soát

Giữ cố định model, ID mục tiêu, tập ứng viên, số demo, ngân sách prompt, lấy
mẫu và evaluator. Không chạy toàn bộ ma trận ngay từ đầu.

1. Chỉ mã nguồn so với mã nguồn + đồ thị thật, không có demonstrations.
2. Cùng một cặp bản vá: source trước/sau thô so với thẻ bằng chứng nhân quả.
3. Cùng ID mục tiêu/ngân sách: ví dụ GRACE thường so với thẻ patch-causal.
4. Đảo thứ tự trước/sau và bỏ từ chỉ nhãn. Với baseline contrastive cũ, chạy
   demo-label-flip control theo yêu cầu của thầy.
5. Trên cặp bản vá giữ lại, tách theo CVE/commit/project: phân biệt trạng thái
   trước vá không an toàn với trạng thái sau vá an toàn.

Chỉ nâng cấp kết luận khi có cải thiện MCC/balanced accuracy đã đăng ký trước,
khoảng tin cậy 95% ghép cặp loại trừ 0, truy hồi vượt qua duyệt bằng chứng mù,
và được xác nhận trên test/dữ liệu ngoài chưa đụng tới. Nếu MCC vẫn gần 0 sau
các đối chứng này, ngừng thêm thành phần và báo cáo failure mode: nhiễu nhãn,
độ bao phủ đồ thị, lệch chuyển giao bản vá hoặc độ nhạy demonstrations.

## Nhật ký lần chạy

Với mỗi lần chạy được báo cáo, lưu: run ID, Git commit, contract hash, dataset/
split và file ID mục tiêu, file ID thẻ bản vá, phiên bản Joern/độ bao phủ đồ thị,
model/provider/revision, prompt hash, cấu hình retrieval, temperature/số token
tối đa/seed, chính sách cắt ngắn, đường dẫn raw response, phân bố parser, báo
cáo metric, chi phí và việc nhãn test đã từng được xem hay chưa.

Cấu trúc này đáp ứng yêu cầu của thầy: audit parser, một evaluator dùng chung,
lần chạy truy vết được, kiểm soát rò rỉ, xác thực retrieval độc lập, ablation có
kiểm soát và điều kiện dừng.
