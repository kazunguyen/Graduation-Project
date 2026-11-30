# Tạo đầu vào cho LAVE (P_post)

Báo cáo dùng 149 feature: 34 SRC-34 + 10 điểm LLM + 3 tín hiệu prompt + 102 tương tác. Chạy các lệnh từ thư mục gốc `Graduation-Project`.

## Chuẩn bị đường dẫn

```powershell
$SUMMARY_ROOT = "LAVE/input/GRACE-summary"
$STEP6_ROOT = Join-Path $SUMMARY_ROOT "STEP6_supervised_anchors"

py -3.11 -m venv .venv-lave
.\.venv-lave\Scripts\Activate.ps1
python -m pip install -r LAVE/requirements.txt
```

Điểm LLM được đọc từ [`GRACE/benchmarking/output/benchmark_results.json`](../GRACE/benchmarking/output/benchmark_results.json), do [`GRACE/benchmarking/benchmark_grace_arms.ipynb`](../GRACE/benchmarking/benchmark_grace_arms.ipynb) tạo.

Trong đầu vào Ppost, file split `validation` là cohort huấn luyện/phát triển; file split `test` là test giữ riêng. Official train chỉ được dùng nội bộ ở Bước 1 để fit các view H3-B.

## Bước 0 — Dựng thư mục "Step 6" cho Bước 1–2

"Step 6" là bước 6 của quy trình tái lập đã đăng ký (GRACE-summary): các mô hình giám sát SUP-LR và SUP-MLP trên vector CodeT5 đóng băng, SUP-METRIC trên 26 số đo mã tĩnh. Các cột SUP/gate của LAVE lấy từ những view này, nên Bước 1 cần một thư mục `STEP6_supervised_anchors/` gồm `step6_lock.json` (hash của raw, manifest, donor bank đã đóng băng) và `cache/anchor_npz/` (vector CodeT5 theo từng ID dạng NPZ, kèm `adapter_manifest.json`).

Bước 0 dựng thư mục đó từ output chuẩn của pipeline GRACE trong README gốc, Phần I: freeze `GRACE/output/research_freeze_20261101` (Bước 2) và cache CodeT5 `GRACE/output/local_full/{devign,reveal}/embedding_cache/` (Bước 4). Hai thư mục này có thể tải từ bundle Drive hoặc tự chạy lại như README gốc. Script không chạy CodeT5 và không fit gì; nó kiểm tra từng split có cache với cùng ID và SHA-256 mã nguồn theo đúng thứ tự, đổi vector sang NPZ rồi ghi lock tối thiểu.

```powershell
python LAVE/step0_prepare_step6_root.py `
  --freeze-root GRACE/output/research_freeze_20261101 `
  --embedding-root GRACE/output/local_full `
  --output-root "$SUMMARY_ROOT"
```

Output: `LAVE/input/GRACE-summary/STEP6_supervised_anchors/` (`step6_lock.json`, `cache/anchor_npz/{devign,reveal}/{train,validation,test}.npz`, `adapter_manifest.json`). Lock này do script tạo, không phải `step6_lock.json` đã đăng ký trong GRACE-summary. Khi chạy trên cùng dữ liệu, NPZ có nội dung giống hệt bản của notebook gốc (chỉ khác byte do cách nén).

## Bước 1 — Fit/chạy các view SUP

```powershell
python LAVE/step1_train_sup.py `
  --step6-root "$STEP6_ROOT" `
  --h3b-root LAVE/vendor/h3b `
  --output-root LAVE/output/sup_predictions
```

Tạo tám cột SUP/gate cho validation và test: `LAVE/output/sup_predictions/{devign,reveal}/sup_validation.npz` và `sup_test.npz`. View `numeric` dùng 26 đặc trưng static nội bộ; chúng không được ghi vào file SUP. Không truyền `--seed-cache` để fit lại H3-B/OOF. Output directory phải mới hoặc rỗng.

## Bước 2 — Tính 26 đặc trưng mã tĩnh

```powershell
python LAVE/step2_compute_source_metrics.py `
  --summary-root "$SUMMARY_ROOT" `
  --output-dir LAVE/output/static_metrics
```

Tạo bốn CSV trong `LAVE/output/static_metrics/`, ứng với Devign/ReVeal × validation/test. Mỗi file có ID, SHA-256 code và 26 cột: hai đặc trưng kích thước và 24 đặc trưng từ token.

## Bước 3 — Tạo 10 điểm LLM từ benchmark

```powershell
python LAVE/step3_aggregate_llm_scores.py `
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json `
  --output-dir LAVE/output/llm_10
```

Tạo bốn CSV `*_llm_10.csv` và manifest. Script dùng xác suất liên tục trong `predictions[].score`; không dùng nhãn test hoặc metric/threshold benchmark để tạo feature.

## Bước 4 — Tạo ma trận 149 chiều

```powershell
python LAVE/step4_build_interaction_matrix.py `
  --sup-dir LAVE/output/sup_predictions `
  --metrics-dir LAVE/output/static_metrics `
  --llm-dir LAVE/output/llm_10 `
  --output-dir LAVE/output/matrices
```

Tạo ma trận thô 47 cột và ma trận 149 cột cho validation và test của cả hai dataset. File `*_validation_lave_raw47.npz` dùng để dựng lại scaler/tương tác bên trong từng fold CV; sau khi fit trên toàn validation, dùng `*_validation_lave_149.npz`, scaler validation và `*_test_lave_149.npz` cho lần dự đoán test cuối. Ma trận không chứa nhãn.

| Vai trò | Devign | ReVeal |
|---|---|---|
| Huấn luyện/phát triển (split validation) | `devign_validation_lave_raw47.npz`, `devign_validation_lave_149.npz` | `reveal_validation_lave_raw47.npz`, `reveal_validation_lave_149.npz` |
| Test | `devign_test_lave_raw47.npz`, `devign_test_lave_149.npz` | `reveal_test_lave_raw47.npz`, `reveal_test_lave_149.npz` |

## Bước 5 — Xác minh đầu vào

```powershell
python LAVE/verify_lave_inputs.py `
  --sup-dir LAVE/output/sup_predictions `
  --metrics-dir LAVE/output/static_metrics `
  --llm-dir LAVE/output/llm_10 `
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json `
  --matrix-dir LAVE/output/matrices `
  --output LAVE/output/verification.json
```

Verifier kiểm tra hash benchmark, đối chiếu 10 điểm LLM, xác minh 8 cột SUP + 26 cột static, ma trận thô 47 cột và thiết kế 149 cột; đồng thời xác nhận nhãn test đã được lược bỏ khỏi benchmark.

## Bước 6 — Huấn luyện LAVE và xuất file trọng số

```powershell
python LAVE/step6_train_lave.py `
  --matrix-dir LAVE/output/matrices `
  --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet `
  --output LAVE/output/model/lave_weights.npz
```

Chỉ dùng cohort `validation`: đọc `*_validation_lave_raw47.npz`, nhãn và nhóm (commit cho Devign, file cho ReVeal) từ `inputs.parquet` đã khóa; không đọc dòng test. Với mỗi dataset, script chọn C trong {0,001; 0,01; 0,05; 0,1; 1,0} bằng AP OOF gộp của CV 3 fold theo nhóm (hòa thì chọn C nhỏ hơn). Trong từng fold, scaler và 102 tích tương tác chỉ fit trên fold train. Sau đó fit lại trên toàn validation bằng majorization–minimization.

`--interaction-penalty` mặc định là 10,0 (phạt 102 tích gấp 10 lần 47 hệ số chính). Giá trị này tái tạo trọng số đã khóa trong `GRACE-summary` tới sai số khoảng 1e-12; 1,0 là ridge đồng nhất như mô tả trong văn bản báo cáo và cho trọng số/C khác.

Đầu ra: `lave_weights.npz` (cho mỗi dataset: `theta` gồm hệ số chặn + 149 hệ số, C đã chọn, scaler từng khối, trung bình/độ lệch của tích tương tác, tên cột) và `lave_weights.json` (AP OOF theo C, chẩn đoán solver, hash đầu vào). Thư mục output không được ghi đè file có sẵn.

## Phạm vi

Các script trong `LAVE/` tạo và xác minh feature input rồi huấn luyện LAVE (bước 6); chưa bao gồm dự đoán test hoặc tính metric. Tạo output trong thư mục mới cho mỗi lượt chạy.
