# Tạo đầu vào cho LAVE (P_post)

Báo cáo dùng 149 feature: 34 SRC-34 + 10 điểm LLM + 3 tín hiệu prompt + 102 tương tác. Chạy các lệnh từ thư mục gốc `Graduation-Project`.

## Chuẩn bị

Chạy trong WSL (Ubuntu 24.04): bản đã khóa của H3-B được tạo trong WSL (`h3b_source_root: /mnt/d/...`). Các lệnh chạy từ thư mục gốc repo `/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project`; venv Python 3.11 đặt trong ổ ext4 của WSL:

```bash
cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r LAVE/requirements.txt
```

Điểm LLM được đọc từ [`GRACE/benchmarking/output/benchmark_results.json`](../GRACE/benchmarking/output/benchmark_results.json), do [`GRACE/benchmarking/benchmark_grace_arms.ipynb`](../GRACE/benchmarking/benchmark_grace_arms.ipynb) tạo.

Dữ liệu cho Bước 1–2 lấy từ thư mục `GRACE/output/` của repo, theo README gốc Phần I:

| Đầu vào | Vị trí | Nguồn tạo |
|---|---|---|
| Freeze: raw, manifest từng split, donor bank, `freeze_manifest.json` | `GRACE/output/research_freeze_20261101/` | Phần I, Bước 2 |
| Cache CodeT5 (`vectors.npy`, `manifest.json`) | `GRACE/output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/` | Phần I, Bước 4 |

Hai thư mục này không có trong Git. Nếu chưa chạy Phần I, tải sẵn từ Drive và dựng theo [README gốc, Phần II, Mục 0](../README.md) (link Drive, lệnh tải/ghép/giải nén và dựng freeze nằm ở đó). Script dừng ngay với thông báo rõ nếu thiếu file.

Trong đầu vào Ppost, file split `validation` là cohort huấn luyện/phát triển; file split `test` là test giữ riêng. Official train chỉ được dùng ở Bước 1 để fit các view SUP.

## Bước 1 — Chuẩn bị đầu vào và huấn luyện các view SUP

```bash
python LAVE/step1_train_sup.py \
  --output-root LAVE/output/sup_predictions
```

Bước này làm hai việc liên tiếp.

**A. Chuẩn bị đầu vào (không huấn luyện).** Script kiểm tra từng split đóng băng có cache CodeT5 cùng ID và cùng SHA-256 mã nguồn theo đúng thứ tự, đổi vector sang NPZ khớp ID và ghi một file lock. Lock ghi đường dẫn **tương đối so với thư mục gốc repo** và SHA-256 của raw, manifest, donor bank và `freeze_manifest.json`; exporter tính lại hash này trước khi chạy, và dừng nếu file nào đã đổi. Kết quả nằm ở `LAVE/input/sup_inputs/` (`step6_lock.json`, `cache/anchor_npz/{devign,reveal}/{train,validation,test}.npz`, `cache/anchor_npz/adapter_manifest.json`). Thư mục này chỉ là đầu vào, không chứa điểm SUP, và không được tồn tại trước khi chạy. CodeT5 không được chạy lại.

**B. Huấn luyện tám cột SUP/gate.** Mặc định script fit các view SUP (semantic LR, balanced LR, MLP, lexical, numeric), fusion và gate trên official train (gate dùng OOF theo nhóm), rồi chỉ giữ tám cột SUP/gate cho validation và test: `LAVE/output/sup_predictions/{devign,reveal}/sup_validation.npz` và `sup_test.npz`. **Phải chạy trong WSL**, không chạy trên Windows. Output directory phải mới hoặc rỗng.

`--locked-xpre [thư mục]` sao chép tám cột từ đầu ra H3-B đã khóa (`{devign,reveal}/xpre_{validation,test}.npz`, mặc định `ext20-reproduction/GRACE-summary/STEP6_supervised_anchors/runs/h3b_locked/step6_lock_64fb2c99d904/`) thay vì fit, sau khi kiểm tra ID và thứ tự khớp split đóng băng; dùng khi không chạy được WSL.

Tùy chọn: `--prepare-only` chỉ chạy phần A (kiểm tra dữ liệu và ghi lock/NPZ, vài chục giây) để biết dữ liệu có đủ trước khi huấn luyện; `--freeze-root`, `--embedding-root`, `--prepared-root` đổi đường dẫn mặc định.

## Bước 2 — Tính 26 đặc trưng mã tĩnh

```bash
python LAVE/step2_compute_source_metrics.py \
  --output-dir LAVE/output/static_metrics
```

Đọc lock từ `LAVE/input/sup_inputs/` do Bước 1 tạo và tính lại hash raw đóng băng theo đường dẫn trong lock. Tạo bốn CSV trong `LAVE/output/static_metrics/`, ứng với Devign/ReVeal × validation/test. Mỗi file có ID, SHA-256 code và 26 cột: hai đặc trưng kích thước và 24 đặc trưng từ token.

## Bước 3 — Tạo 10 điểm LLM từ benchmark

```bash
python LAVE/step3_aggregate_llm_scores.py \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --output-dir LAVE/output/llm_10
```

Tạo bốn CSV `*_llm_10.csv` và manifest. Script dùng xác suất liên tục trong `predictions[].score`; không dùng nhãn test hoặc metric/threshold benchmark để tạo feature.

## Bước 4 — Tạo ma trận 149 chiều

```bash
python LAVE/step4_build_interaction_matrix.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --llm-dir LAVE/output/llm_10 \
  --output-dir LAVE/output/matrices
```

Tạo ma trận thô 47 cột và ma trận 149 cột cho validation và test của cả hai dataset. File `*_validation_lave_raw47.npz` dùng để dựng lại scaler/tương tác bên trong từng fold CV; sau khi fit trên toàn validation, dùng `*_validation_lave_149.npz`, scaler validation và `*_test_lave_149.npz` cho lần dự đoán test cuối. Ma trận không chứa nhãn.

| Vai trò | Devign | ReVeal |
|---|---|---|
| Huấn luyện/phát triển (split validation) | `devign_validation_lave_raw47.npz`, `devign_validation_lave_149.npz` | `reveal_validation_lave_raw47.npz`, `reveal_validation_lave_149.npz` |
| Test | `devign_test_lave_raw47.npz`, `devign_test_lave_149.npz` | `reveal_test_lave_raw47.npz`, `reveal_test_lave_149.npz` |

## Bước 5 — Xác minh đầu vào

```bash
python LAVE/verify_lave_inputs.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --llm-dir LAVE/output/llm_10 \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --matrix-dir LAVE/output/matrices \
  --output LAVE/output/verification.json
```

Verifier kiểm tra hash benchmark, đối chiếu 10 điểm LLM, xác minh 8 cột SUP + 26 cột static, ma trận thô 47 cột và thiết kế 149 cột; đồng thời xác nhận nhãn test đã được lược bỏ khỏi benchmark.

## Bước 6 — Huấn luyện LAVE và xuất file trọng số

```bash
python LAVE/step6_train_lave.py \
  --matrix-dir LAVE/output/matrices \
  --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \
  --output LAVE/output/model/lave_weights.npz
```

Chỉ dùng cohort `validation`: đọc `*_validation_lave_raw47.npz`, nhãn và nhóm (commit cho Devign, file cho ReVeal) từ `inputs.parquet` đã khóa; không đọc dòng test. Với mỗi dataset, script chọn C trong {0,001; 0,01; 0,05; 0,1; 1,0} bằng AP OOF gộp của CV 3 fold theo nhóm (hòa thì chọn C nhỏ hơn). Trong từng fold, scaler và 102 tích tương tác chỉ fit trên fold train. Sau đó fit lại trên toàn validation bằng majorization–minimization.

`--interaction-penalty` mặc định là 1,0: cùng một hệ số phạt 1/(2C) cho cả 149 hệ số dốc (ridge đồng nhất, Mục 5.4 của báo cáo).
Đầu ra: `lave_weights.npz` (cho mỗi dataset: `theta` gồm hệ số chặn + 149 hệ số, C đã chọn, scaler từng khối, trung bình/độ lệch của tích tương tác, tên cột) và `lave_weights.json` (AP OOF theo C, chẩn đoán solver, hash đầu vào). Thư mục output không được ghi đè file có sẵn.

## Bước 7 — Chấm điểm test (không đọc nhãn test)

```bash
python LAVE/step7_score_test.py \
  --weights LAVE/output/model/lave_weights.npz \
  --matrix-dir LAVE/output/matrices \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \
  --output-dir LAVE/output/test
```

Fit PQVE trên validation (C theo AP OOF, ngưỡng MCC từ dự đoán OOF), tính điểm LAVE từ file trọng số và lấy điểm B2/B0 từ benchmark; ghi `frozen_test_predictions.csv` (P_pre, P_post, B2, B0 cho từng hàm test) và `score_lock.json` (hash của file dự đoán, C và ngưỡng MCC của PQVE). Script không đọc nhãn hay nhóm của tập test. AP/AUROC/MCC, hiệu Δ và CI 95% được tính từ các dự đoán đã khóa này bằng các script trong [`evaluating/`](../evaluating/README.md).

## Bước 8 — Chấm điểm các biến thể RQ2/RQ3 (mỗi biến thể một script)

Mỗi script fit lại LAVE trên validation đúng như Bước 6 (chọn C bằng AP OOF cùng lưới, cùng `--interaction-penalty`, mặc định 1,0) sau khi thay đổi đúng một thứ trong ma trận đặc trưng:

| Script | Biến thể | Thay đổi so với LAVE đầy đủ |
|---|---|---|
| `step8_rq2_no_b2_flip_cue.py` | `RQ2_no_B2_flip_cue` | điểm B2-flip và tín hiệu B2 − B2-flip thay bằng trung bình validation |
| `step8_rq2_no_b2_nolabel_cue.py` | `RQ2_no_B2_nolabel_cue` | điểm B2-nolabel và tín hiệu B2 − B2-nolabel thay bằng trung bình validation |
| `step8_rq2_no_b2_rand_mean.py` | `RQ2_no_B2_rand_mean` | điểm trung bình B2-rand thay bằng trung bình validation |
| `step8_rq3_b2_replaced_by_nocpg.py` | `RQ3_B2_replaced_by_B2_nocpg` | điểm B2 thay bằng B2_nocpg (`ext20-reproduction/GRACE-summary/B2_nocpg/`), ba tín hiệu logit tính lại |

```bash
for v in rq2_no_b2_flip_cue:RQ2_no_B2_flip_cue rq2_no_b2_nolabel_cue:RQ2_no_B2_nolabel_cue \
         rq2_no_b2_rand_mean:RQ2_no_B2_rand_mean rq3_b2_replaced_by_nocpg:RQ3_B2_replaced_by_B2_nocpg; do
  python LAVE/step8_${v%%:*}.py \
    --matrix-dir LAVE/output/matrices \
    --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \
    --step7-dir LAVE/output/test \
    --output-dir LAVE/output/rq23/${v##*:}
done
```

Cột bị thay bằng hằng số sẽ bằng 0 sau chuẩn hóa, kéo theo 34 tích tương tác của nó. Mỗi script fit lại cả mô hình đầy đủ và dừng nếu không ra đúng điểm P_post của Bước 7. Đầu ra mỗi biến thể (`LAVE/output/rq23/<biến thể>/`): `frozen_predictions.csv` và `score_lock.json` (hash, liên kết với hash dự đoán của Bước 7); không đọc nhãn test. Các Δ = M(P_post) − M(biến thể) và CI 95% do [`evaluating/ablation_rq2_rq4/`](../evaluating/README.md) tính.

## Phạm vi

Các script trong `LAVE/` tạo và xác minh feature input, huấn luyện LAVE (bước 6), chấm điểm test (bước 7) và chấm điểm các biến thể RQ2/RQ3 (bước 8). Việc tính chỉ số và so sánh nằm ở `evaluating/`. Tạo output trong thư mục mới cho mỗi lượt chạy. Các file JSON đầu ra ghi đường dẫn tương đối so với thư mục gốc repo.
