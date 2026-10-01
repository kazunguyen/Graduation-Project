# Runbook — chạy lại pipeline GRACE hai đầu với Devign

Tài liệu này hướng dẫn chạy lại pipeline hiện có từ Devign source đến GRACE
staged, kiểm toán dữ liệu reliability và các cổng kiểm tra trước khi huấn luyện
model reliability. “Hai đầu” nghĩa là:

```text
Devign code
  -> pre-filter P(vulnerable)                 # model đầu vào
  -> GRACE: retrieval + GraphVerb + LLM
  -> reliability P(GRACE đúng)                # model đầu ra, chưa train
```

Kế hoạch khoa học đầy đủ nằm ở
[end_to_end_grace_two_filter_plan.md](end_to_end_grace_two_filter_plan.md).
Runbook này chỉ mô tả code đã có tới `step_08_reliability_data`; reliability
model, verifier và final cascade test chưa có implementation hoàn chỉnh trong
repository này.

> **Không leakage.** Dùng đúng `step_01_manifest` đã tạo cho toàn bộ các bước.
> Không dùng historical V1/V2 test predictions để tune, không chọn threshold
> sau khi xem test, và không train reliability bằng GRACE prediction in-sample.

## 1. Phạm vi, môi trường và quy ước

Mở PowerShell tại thư mục gốc workspace rồi vào project:

```powershell
Set-Location C:\MY-FILES\LAB-THAY-THO\Graduation-Project\GRACE-with-filters
```

Các phần chạy ở môi trường khác nhau:

| Phần | Môi trường | Tài nguyên chính |
| --- | --- | --- |
| Step 01, 02 | Windows/Python | CPU, disk |
| Step 03 | Vertex GPU hoặc local GPU | BGE-Code embedding, RAM/VRAM |
| Step 04 | Vertex CPU hoặc local CPU | RAM/CPU |
| Step 05, 06, 08 | WSL/Python hoặc Windows Python | CPU, disk |
| Step 07 retrieval | Kaggle GPU | GPU/VRAM |
| Step 07 GraphVerb | WSL ext4 + Joern | CPU/RAM/disk |
| Step 07 LLM | Jupyter + Vertex AI | network, quota, chi phí token |

Mọi lệnh dưới đây giả định current directory là `GRACE-with-filters`, trừ khi
được ghi khác. Dùng Python environment riêng, ví dụ `.venv`, và không commit
`.env.gcloud` hay service-account key.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
py -3 -m pip install --upgrade pip
```

Trong WSL, kích hoạt environment tương ứng và đi tới đường dẫn `/mnt/c/...`.
Nếu dùng Vertex/Google Cloud, tạo `.env.gcloud` từ `.env.gcloud.example`, rồi
điền ít nhất `GCP_PROJECT_ID`, bucket/output URI phù hợp. Đăng nhập bằng `gcloud
auth application-default login` hoặc cơ chế credentials đã được tổ chức cấp.

## 2. Trước khi chạy lại

### 2.1 Bảo toàn artifact cũ

Các script cố ý từ chối ghi đè output hiện có. Khi muốn chạy **thí nghiệm mới**,
ưu tiên dùng output/run prefix mới thay vì `--overwrite`. Chỉ dùng
`--overwrite` sau khi xác nhận chính xác thư mục đích có thể thay thế.

Không xóa các file sau nếu muốn resume Stage 07 LLM:

```text
step_07_grace_staged/output/devign/05_llm_responses/responses.shard_00_of_01.jsonl
step_07_grace_staged/output/devign/05_llm_responses/_parallel_4/
```

### 2.2 Input Devign bất biến

Nguồn Devign chuẩn là:

```text
step_01_manifest/input/devign/function.json
```

Mỗi record phải có `project`, `commit_id`, `target` (0 hoặc 1), và `func`.
Không chỉnh sửa file này giữa các bước. Các cache historical ở Step 02 chỉ được
dùng theo `code_hash`; retrieval và SimSBT historical không được tái dùng để
tránh leakage.

### 2.3 Dependency theo bước

```powershell
py -3 -m pip install -r step_01_manifest/requirements.txt
py -3 -m pip install -r step_03_prefilter_features/requirements.txt
py -3 -m pip install -r step_04_prefilter_training/requirements.txt
py -3 -m pip install -r step_07_grace_staged/requirements.txt
```

Step 02 chỉ cần dependency có trong source của nó (`numpy`). Step 03 local sẽ
tải `BAAI/bge-code-v1` khi dùng `--execute`; cần cache mạng/Hugging Face phù hợp.

## 3. Step 01 — tạo manifest và split chống duplicate

```powershell
py -3 step_01_manifest/src/build_manifest.py
```

Để chủ động tạo lại output cũ, chỉ khi đã kiểm tra đích:

```powershell
py -3 step_01_manifest/src/build_manifest.py --overwrite
```

Kiểm tra các file bắt buộc:

```text
step_01_manifest/output/manifest.jsonl
step_01_manifest/output/fold_assignments.csv
step_01_manifest/output/split_summary.json
step_01_manifest/output/normalization_spec.json
```

Copy manifest sang input của Step 02. Đây là copy lineage, không biến đổi data:

```powershell
Copy-Item step_01_manifest/output/manifest.jsonl `
  step_02_feature_store/input/devign/manifest.jsonl -Force
```

Kiểm tra `split_summary.json`: group có cùng `code_hash` không được nằm ở hơn
một split.

## 4. Step 02 — audit cache và static feature index

Input cache phải có trong `step_02_feature_store/input/devign/`, bao gồm
`function.json`, manifest mới, `v2_step2_data.pkl`, `v2_step5_bge.npz`, các
file SimSBT/CPG và retrieval historical để audit.

```powershell
py -3 step_02_feature_store/src/build_feature_index.py
```

Output cần kiểm tra:

```text
step_02_feature_store/output/feature_index.jsonl
step_02_feature_store/output/missing_artifacts.jsonl
step_02_feature_store/output/cache_reuse_summary.json
step_02_feature_store/output/cache_provenance.json
```

Chuẩn bị input cho Step 03:

```powershell
Copy-Item step_01_manifest/input/devign/function.json `
  step_03_prefilter_features/input/devign/function.json -Force
Copy-Item step_01_manifest/output/manifest.jsonl `
  step_03_prefilter_features/input/devign/manifest.jsonl -Force
Copy-Item step_02_feature_store/output/feature_index.jsonl `
  step_03_prefilter_features/input/devign/feature_index.jsonl -Force
```

## 5. Step 03 — materialize BGE và SimSBT trước GRACE

Chạy audit không tải model trước:

```powershell
py -3 step_03_prefilter_features/src/materialize_prefilter_features.py --dry-run
```

Nếu plan hợp lệ, chạy local GPU/CPU (có thể tốn nhiều thời gian) hoặc dùng
Vertex như phần 5.2:

```powershell
py -3 step_03_prefilter_features/src/materialize_prefilter_features.py --execute
```

Output local cần có:

```text
step_03_prefilter_features/output/artifacts/manifest_order.jsonl
step_03_prefilter_features/output/artifacts/bge_vectors.npy
step_03_prefilter_features/output/artifacts/simsbt.jsonl
step_03_prefilter_features/output/reports/materialization_summary.json
```

### 5.1 Chạy Step 03/04 trên Vertex (khuyến nghị khi local không có GPU)

Thiết lập `.env.gcloud`, sau đó trong WSL/Bash:

```bash
chmod +x deployment/build_and_push.sh deployment/upload_step03_input.sh
./deployment/build_and_push.sh
./deployment/upload_step03_input.sh
chmod +x deployment/submit_step03_vertex.sh
./deployment/submit_step03_vertex.sh
```

Lưu URI output timestamped của Step 03 vào `STEP03_OUTPUT_URI`. Xem trạng thái
job trên Vertex AI trước khi dùng artifact. Không chạy local `--execute` và
Vertex cho cùng output cùng lúc.

### 5.2 Đưa artifact Step 03 vào Stage 07

Tạo thư mục input Stage 07, rồi copy từ output local **hoặc** tải đúng prefix
đã hoàn thành trên GCS. Ví dụ local:

```powershell
New-Item -ItemType Directory -Force step_07_grace_staged/input/step03 | Out-Null
Copy-Item step_03_prefilter_features/output/artifacts/manifest_order.jsonl `
  step_07_grace_staged/input/step03/manifest_order.jsonl -Force
Copy-Item step_03_prefilter_features/output/artifacts/bge_vectors.npy `
  step_07_grace_staged/input/step03/bge_vectors.npy -Force
Copy-Item step_03_prefilter_features/output/artifacts/simsbt.jsonl `
  step_07_grace_staged/input/step03/simsbt.jsonl -Force
```

Ví dụ GCS trong WSL; thay URI bằng output Step 03 thực tế:

```bash
mkdir -p step_07_grace_staged/input/step03
gcloud storage cp "$STEP03_OUTPUT_URI/artifacts/manifest_order.jsonl" step_07_grace_staged/input/step03/
gcloud storage cp "$STEP03_OUTPUT_URI/artifacts/bge_vectors.npy" step_07_grace_staged/input/step03/
gcloud storage cp "$STEP03_OUTPUT_URI/artifacts/simsbt.jsonl" step_07_grace_staged/input/step03/
```

## 6. Step 04 — train/calibrate pre-filter

Chạy local với artifact Step 03 local:

```powershell
py -3 step_04_prefilter_training/src/train_prefilter.py `
  --feature-index step_03_prefilter_features/input/devign/feature_index.jsonl `
  --artifacts-dir step_03_prefilter_features/output/artifacts `
  --output-dir step_04_prefilter_training/output/devign_run
```

Hoặc dùng Vertex CPU sau khi `STEP03_OUTPUT_URI` trỏ tới run Step 03 hoàn thành:

```bash
./deployment/build_and_push.sh
chmod +x deployment/submit_step04_vertex.sh
./deployment/submit_step04_vertex.sh
```

Lưu prefix output Step 04 thành `STEP04_OUTPUT_URI`. Artifact cần có:

```text
models/prefilter_bundle.joblib
reports/training_config.json
reports/validation_selection.json
predictions/prefilter_predictions.jsonl
```

`test_metrics.json` chỉ để báo cáo một lần cho run đã freeze; không dùng nó để
chọn threshold.

## 7. Step 05 — validation-only threshold policy

Trong WSL, tải ba input từ `STEP04_OUTPUT_URI` như README Step 05 mô tả, rồi
chạy sweep:

```bash
python3 step_05_threshold_policy/src/select_threshold_policy.py \
  --predictions step_05_threshold_policy/input/prefilter_predictions.jsonl \
  --output-dir step_05_threshold_policy/output/validation_sweep
```

Đọc `reports/threshold_sweep.csv`. Chọn một policy bằng validation, rồi freeze
nó; ví dụ policy cho phép tối đa một vulnerable bị skip:

```bash
python3 step_05_threshold_policy/src/select_threshold_policy.py \
  --predictions step_05_threshold_policy/input/prefilter_predictions.jsonl \
  --output-dir step_05_threshold_policy/output/validation_sweep \
  --freeze-policy at_most_1_missed \
  --prefilter-bundle step_05_threshold_policy/input/prefilter_bundle.joblib \
  --training-config step_05_threshold_policy/input/training_config.json \
  --overwrite
```

Chỉ freeze `strict_zero_missed`, `at_most_1_missed` hoặc policy được nhóm chấp
nhận. Không freeze `target_*` chỉ vì giảm call, trừ khi đã có phê duyệt rõ ràng
và dùng `--allow-unsafe-cost-policy`.

## 8. Step 06 — freeze GRACE contract và OOF population

Step này tạo contract/provenance, không gọi Joern hay LLM. Cần source GRACE V2
thật tại `../GRACE_V2_CoT_GraphVerb/devign/scripts/v2_grace.py` hoặc chỉnh
đường dẫn cho đúng workspace.

```bash
python3 step_06_grace_contract/src/prepare_grace_contract.py \
  --manifest step_01_manifest/output/manifest.jsonl \
  --routing-policy step_05_threshold_policy/output/validation_sweep/routing_policy.json \
  --grace-source-script ../GRACE_V2_CoT_GraphVerb/devign/scripts/v2_grace.py \
  --output-dir step_06_grace_contract/output/devign_oof_contract
```

Giữ nguyên các file contract sau khi bắt đầu GRACE. Chúng xác định prompt,
retrieval pool, cache key, source snapshot và OOF execution population.

## 9. Step 07 — staged GRACE cho Devign

Stage 07 có sáu artifact theo thứ tự:

```text
01_units -> 02_retrieval -> 03_graphverb -> 04_llm_requests
         -> 05_llm_responses -> 06_predictions
```

Notebook điều phối CPU là
`step_07_grace_staged/notebooks/01_cpu_staged_grace.ipynb`.

> **Phân biệt quan trọng:** Stage 07 staged hiện xử lý toàn bộ manifest usable
> để tạo GRACE artifact. Reliability training chỉ hợp lệ sau khi Step 08 audit
> xác nhận coverage, OOF retrieval isolation và frozen provenance; không suy
> diễn tính OOF chỉ từ việc Stage 07 chạy thành công.

### 9.1 Stage 07.01 — prepare units

Mở notebook từ bên trong project hoặc Stage 07. Chạy cell setup, sau đó cell
`01 — Prepare all usable records`. Nó tạo:

```text
step_07_grace_staged/output/devign/01_units/units.jsonl
```

### 9.2 Stage 07.02 — GPU retrieval trên Kaggle

Tạo Kaggle dataset input với đúng layout:

```text
grace-step07-input/
├── units.jsonl
├── bge_vectors.npy
└── simsbt.jsonl

grace-step07-code/
└── build_retrieval_candidates_gpu.py
```

Chạy `notebooks/02_kaggle_gpu_retrieval.ipynb` với GPU. Sau khi hoàn tất,
download `retrieval_candidates.jsonl` về:

```text
step_07_grace_staged/output/devign/02_retrieval/retrieval_candidates.jsonl
```

Không dùng CPU fallback cho dense retrieval. Notebook Kaggle checkpoint mỗi
256 query và có thể resume trên file output hiện có.

### 9.3 Stage 07.03 — GraphVerb/Joern trên WSL ext4

Trong `.env` đặt `JOERN_HOME` tới thư mục Joern có executable `joern-parse`.
Script `run_graphverb_wsl_ext4.sh` đang có biến `WORKSPACE`, `RUN_ROOT` và
đường dẫn Python hard-code; kiểm tra/chỉnh chúng cho máy đang chạy trước khi
thực thi. `RUN_ROOT` phải nằm trên ext4 WSL, không phải `/mnt/c`.

Trong notebook, chạy cell `03 — GraphVerb`, hoặc trực tiếp:

```bash
bash step_07_grace_staged/run_graphverb_wsl_ext4.sh
```

Nó tạo/resume:

```text
step_07_grace_staged/output/devign/03_graphverb/graphverb.jsonl
```

Không chạy nhiều bản GraphVerb ghi cùng một output. Có thể đặt
`GRAPHVERB_WORKERS=3` (hoặc phù hợp RAM/CPU) trước lệnh.

### 9.4 Stage 07.04 — build LLM requests

Trong notebook, chạy cell `04 — Build prompts`. Output là:

```text
step_07_grace_staged/output/devign/04_llm_requests/llm_requests.jsonl
```

Cell này không gọi LLM.

### 9.5 Stage 07.05 — gọi Vertex LLM với bốn shard

Trong `.env.gcloud`, đặt `GCP_PROJECT_ID` hợp lệ. Notebook nạp file này vào
Python kernel; không dùng `!source` vì shell child không thể thay đổi
environment của kernel.

Giữ cell LLM single-process cũ làm fallback. Để chạy chuẩn, chỉ chạy cell
`05b — Call LLM with four parallel shards`; **không chạy cell 05 cũ cùng lúc**.

Cell 05b gọi 4 worker và in tiến độ không có request ID:

```text
[shard 1/4] [12/6800] status=ok
[shard 3/4] [11/6750] status=llm_failed
```

Worker output:

```text
output/devign/05_llm_responses/_parallel_4/responses.worker_00_of_04.jsonl
...
output/devign/05_llm_responses/_parallel_4/responses.worker_03_of_04.jsonl
```

Canonical output được merge theo thứ tự `llm_requests.jsonl`:

```text
output/devign/05_llm_responses/responses.shard_00_of_01.jsonl
```

Resume rules:

- Chỉ request có `status="ok"` mới được xem là hoàn thành.
- `llm_failed` hoặc request thiếu được retry ở lần chạy sau.
- Worker retry tối đa 8 lần với exponential backoff + jitter, cap 120 giây,
  và các worker bắt đầu lệch 2 giây để giảm 429 rate-limit spike.
- Bấm Interrupt Cell 05b: parent dừng worker rồi merge kết quả bền vững.
- Kernel kill cứng/mất điện không thể chạy merge ngay, nhưng file shard còn;
  chạy lại Cell 05b sẽ merge shard trước rồi resume.

Không xóa canonical hay shard output nếu muốn resume. Kiểm tra quota/cost Vertex
trước khi chạy; 4 worker nghĩa là tối đa 4 request LLM đang chờ cùng lúc.

### 9.6 Stage 07.06 — parse và validate prediction

Sau khi Cell 05b báo tất cả request cần thiết đã `ok`, chạy cell
`06 — Parse and validate`. Hoặc chạy:

```bash
python3 step_07_grace_staged/src/parse_predictions.py \
  --units step_07_grace_staged/output/devign/01_units/units.jsonl \
  --responses step_07_grace_staged/output/devign/05_llm_responses \
  --output step_07_grace_staged/output/devign/06_predictions/grace_predictions.jsonl
```

Kết quả phải có một prediction cho mọi execution unit trước khi đi tiếp.

## 10. Step 08 — audit và materialize reliability data

Audit không gọi API/GPU/Joern và phải chạy trước khi dùng Stage 07 để train
reliability model:

```bash
python3 step_08_reliability_data/src/audit_staged_grace.py \
  --stage07-dir step_07_grace_staged \
  --contract-dir step_06_grace_contract/output/devign_oof_contract \
  --output step_08_reliability_data/output/staged_grace_audit.json \
  --overwrite
```

Đọc report. Chỉ materialize table dùng cho final claim khi audit xác nhận
`provenance_verified: true` và không có lỗi coverage/OOF isolation. Nếu report
báo `status=ok` nhưng prediction không binary, sửa caller/rerun Cell 05b và
Stage 07.06 trước; không train reliability với label `2` hay response lỗi.

Với mục đích **exploratory only**, có thể tạo table khi provenance chưa xác
minh, nhưng không dùng nó cho báo cáo cuối:

```bash
python3 step_08_reliability_data/src/materialize_reliability_table.py \
  --stage07-dir step_07_grace_staged \
  --audit-report step_08_reliability_data/output/staged_grace_audit.json \
  --output-dir step_08_reliability_data/output/reliability_table_exploratory \
  --allow-unverified-provenance
```

Thêm `--resume` chỉ khi input hash và tùy chọn không đổi. Không thêm
`--include-test-features` cho tới khi thiết kế reliability/routing đã freeze.

## 11. Cổng kiểm tra trước bước tiếp theo

Chỉ bắt đầu implementation/fit reliability model khi tất cả điều kiện sau đúng:

1. Manifest/split hash đã freeze và duplicate không leakage.
2. Step 05 có `routing_policy.json` được chọn bằng validation.
3. Step 06 contract và source snapshot tồn tại.
4. Stage 07 có coverage đầy đủ và `06_predictions/grace_predictions.jsonl` hợp lệ.
5. Step 08 audit xác nhận OOF retrieval isolation và frozen provenance.
6. Reliability target được tạo là `grace_prediction == target` trên OOF outer-train.

Sau đó mới theo thứ tự trong kế hoạch: materialize OOF reliability table, train
và calibrate reliability trên outer-train/validation, freeze threshold
keep/review/flip, tích hợp verifier, rồi chạy **một** final test experiment.

## 12. Checklist nhanh khi resume hoặc debug

| Triệu chứng | Kiểm tra/khôi phục an toàn |
| --- | --- |
| Step 01/02/03 từ chối output tồn tại | Dùng output run mới; chỉ `--overwrite` sau khi xác nhận đích. |
| Step 03 thiếu vector/SimSBT | Chạy lại `--dry-run`, sau đó `--execute` hoặc tải đúng GCS prefix. |
| Kaggle retrieval dừng | Giữ checkpoint output và rerun notebook GPU. |
| GraphVerb dừng | Giữ `graphverb.jsonl`; script WSL ext4 tự resume execution unit hoàn chỉnh. |
| LLM bị 429/interrupt | Chạy lại Cell 05b; `ok` không gọi lại, failed/missing được retry. |
| Stage 07 parse thiếu row | Không tạo prediction partial; hoàn tất LLM shard trước. |
| Step 08 provenance false | Không train/final-report; sửa trace/contract lineage hoặc rerun theo contract freeze. |

## 13. Artifact tối thiểu cần lưu cho một run tái lập

```text
Step 01: manifest.jsonl, fold_assignments.csv, normalization_spec.json
Step 02: feature_index.jsonl, cache_provenance.json
Step 03: manifest_order.jsonl, bge_vectors.npy, simsbt.jsonl, summary
Step 04/05: prefilter_bundle.joblib, training_config.json, routing_policy.json
Step 06: grace_execution_contract.json, source snapshot, OOF manifests
Step 07: units, retrieval, GraphVerb, requests, canonical responses, predictions
Step 08: staged_grace_audit.json, reliability table manifest (nếu hợp lệ)
```

Lưu hash/URI của mỗi artifact cùng `GCP_PROJECT_ID`, model ID, prompt/config
version, policy ID và ngày chạy. Không đưa secrets vào report hay Git.
