# Tạo đầu vào và huấn luyện PQVE (P_pre)

PQVE là mô hình nền của báo cáo (Mục 5.5): chỉ nhận **34 đặc trưng SRC-34** (8 cột SUP/gate + 26 đặc trưng mã tĩnh). Không có điểm LLM, logit Qwen, tín hiệu prompt hay tích tương tác. Quy trình đánh số giống [LAVE](../LAVE/README.md); Bước 3 (điểm LLM) không tồn tại ở PQVE. Mọi lệnh chạy trong **WSL (Ubuntu)** từ thư mục gốc `Graduation-Project` (ví dụ `cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project`). Không chạy trên Windows: số học khác nhau giữa Windows và Linux làm các cột SUP fit lại khác bản đã khóa.

## Chuẩn bị

Dùng chung môi trường với LAVE (`LAVE/requirements.txt`, bản sao ở `PQVE/requirements.txt`), tạo trong WSL:

```bash
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r PQVE/requirements.txt
```

## Bước 1–2 — Dùng chung với LAVE

SRC-34 của PQVE chính là 34 cột đầu của LAVE, nên PQVE **không chạy lại** Bước 1 (SUP) và Bước 2 (static). Chạy hai bước đó theo [LAVE/README.md](../LAVE/README.md) để có:

- `LAVE/output/sup_predictions/{devign,reveal}/sup_{validation,test}.npz` (8 cột)
- `LAVE/output/static_metrics/*_static_metrics.csv` (26 cột)

## Bước 4 — Ghép ma trận 34 cột

```bash
python PQVE/step4_build_src34_matrix.py \n  --sup-dir LAVE/output/sup_predictions \n  --metrics-dir LAVE/output/static_metrics \n  --output-dir PQVE/output/matrices
```

Tạo `{devign,reveal}_{validation,test}_pqve_34.npz` (ID, 34 cột chưa chuẩn hóa, tên cột) và `manifest.json`. Không chuẩn hóa ở đây vì StandardScaler nằm trong mô hình và được fit trong từng fold. Ma trận không chứa nhãn.

## Bước 5 — Xác minh đầu vào

```bash
python PQVE/verify_pqve_inputs.py \n  --sup-dir LAVE/output/sup_predictions \n  --metrics-dir LAVE/output/static_metrics \n  --matrix-dir PQVE/output/matrices \n  --lave-matrix-dir LAVE/output/matrices \n  --output PQVE/output/verification.json
```

Dựng lại từng ma trận từ SUP + static và yêu cầu khớp tuyệt đối; kiểm tra schema 34 cột, giá trị hữu hạn, ID không trùng. `--lave-matrix-dir` (tùy chọn) kiểm tra thêm 34 cột bằng đúng 34 cột đầu của `*_lave_raw47.npz`.

## Bước 6 — Huấn luyện PQVE và xuất file trọng số

```bash
python PQVE/step6_train_pqve.py \n  --matrix-dir PQVE/output/matrices \n  --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \n  --output PQVE/output/model/pqve_weights.npz
```

Chỉ dùng split `validation` (không đọc dòng test). Mô hình: StandardScaler + hồi quy logistic L2 (L-BFGS, tối đa 3000 vòng lặp). C chọn trong {0,001; 0,01; 0,05; 0,1; 1,0} theo AP OOF gộp của CV 3 fold theo nhóm (commit cho Devign, file cho ReVeal; seed 20364123; hòa thì chọn C nhỏ hơn). Ngưỡng MCC chung lấy trong 0,01–0,99 (bước 0,01) để MCC OOF cao nhất, hòa thì ưu tiên gần 0,5 rồi nhỏ hơn. Sau đó fit lại trên toàn validation.

Đầu ra là một file `pqve_weights.npz`; mỗi dataset có `mean`, `scale`, `coef` (34), `intercept`, `C`, `threshold`, tên cột; siêu dữ liệu (AP OOF theo C, hash đầu vào) nằm trong khóa `metadata_json`. Script không ghi đè file có sẵn.

## Bước 7 — Chấm test và đối chiếu báo cáo

```bash
python PQVE/step7_evaluate_test.py \n  --weights PQVE/output/model/pqve_weights.npz \n  --matrix-dir PQVE/output/matrices \n  --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \n  --output-dir PQVE/output/test
```

Giai đoạn 1 dự đoán test chưa dùng nhãn và ghi `frozen_test_predictions.csv` kèm SHA-256 trong `score_lock.json`. Giai đoạn 2 kiểm tra lại hash rồi mới đọc nhãn test để tính AP, AUROC, MCC (ngưỡng đã khóa trên validation), và so với hàng P_pre của Mục 6 (5 chữ số thập phân). Mã thoát 0 chỉ khi mọi giá trị khớp.

## Lưu ý về độ khớp

Bước 1 của LAVE mặc định lấy tám cột SUP/gate từ H3-B đã khóa, nên mã này tái tạo đúng 6/6 số trong báo cáo (C = 0,01 cho cả hai dataset, ngưỡng 0,47 và 0,12). Nếu chạy Bước 1 với `--refit`, bảy cột SUP/gate khác bản đã khóa, nên C, ngưỡng và số test sẽ lệch so với báo cáo. P_pre không phụ thuộc hệ số phạt tương tác của LAVE.
