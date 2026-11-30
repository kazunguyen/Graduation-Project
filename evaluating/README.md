# Đánh giá Mục 6 và Mục 7 của báo cáo: mỗi file một phép so sánh

Thư mục này chứa các script đánh giá tách riêng theo mục của báo cáo; **mỗi file so sánh đúng một cặp mô hình** trên tập test của Devign và ReVeal,
và báo cáo Δ_M(A, B) = M(A) − M(B) cho AP, AUROC và MCC kèm CI 95%. Quy ước giống báo cáo: bootstrap ghép cặp theo nhóm (commit với Devign, file với ReVeal),
5.000 lượt, seed 20261117; MCC dùng ngưỡng của PQVE đã khóa trên validation cho mọi mô hình.

```
evaluating/
├── common.py            # phần dùng chung: đọc dự đoán đã khóa, bootstrap, đọc bảng trong file Word
├── summarize.py         # gộp kết quả thành summary.md cho từng mục
├── run_all.sh           # chạy tất cả (hoặc chọn mục / cấu hình)
├── section6/            # Mục 6: so sánh theo cặp P_post, P_pre, B2, B0 (6 script)
├── section7/            # Mục 7: RQ2, RQ3, RQ4 (5 script)
└── results/{pen1,pen10}/{section6,section7}/   # JSON từng phép so sánh, logs/, summary.md
```

## Các file

### Mục 6 (`section6/`): so sánh theo cặp

| Script | Phép so sánh (A − B) | Dòng trong bảng Mục 6 |
|---|---|---|
| `lave_vs_pqve.py` | LAVE (P_post) − PQVE (P_pre) | `P_post − P_pre` |
| `lave_vs_b2.py` | LAVE − B2 | `P_post − B2` |
| `lave_vs_b0.py` | LAVE − B0 | `P_post − B0` |
| `pqve_vs_b2.py` | PQVE − B2 | `P_pre − B2` |
| `pqve_vs_b0.py` | PQVE − B0 | `P_pre − B0` |
| `b2_vs_b0.py` | B2 − B0 | `B2 − B0` |

### Mục 7 (`section7/`): các câu hỏi nghiên cứu

| Script | Phép so sánh (A − B) | Câu hỏi |
|---|---|---|
| `rq2_lave_vs_no_b2_flip.py` | LAVE − LAVE bỏ điểm B2-flip và tín hiệu B2 − B2-flip | RQ2 |
| `rq2_lave_vs_no_b2_nolabel.py` | LAVE − LAVE bỏ điểm B2-nolabel và tín hiệu B2 − B2-nolabel | RQ2 |
| `rq2_lave_vs_no_b2_rand.py` | LAVE − LAVE bỏ điểm trung bình B2-rand | RQ2 |
| `rq3_lave_vs_b2_nocpg.py` | LAVE − LAVE thay B2 bằng B2_nocpg | RQ3 |
| `rq4_lave_vs_pqve.py` | LAVE − PQVE (dòng `P_pre` của bảng Mục 7) | RQ4 |

`lave_vs_pqve.py` (Mục 6) và `rq4_lave_vs_pqve.py` (Mục 7) tính cùng một phép so sánh P_post − P_pre; chúng được tách ra để mỗi mục có đủ script và mỗi script chỉ đối chiếu với bảng của mục mình.

## Đầu vào

Các script không huấn luyện gì; chúng đọc dự đoán test **không nhãn** do LAVE bước 7 (`P_pre`, `P_post`, `B2`, `B0`) và bước 8 (bốn biến thể RQ2/RQ3) đã khóa. SHA-256 của các file dự đoán được kiểm tra với file khóa (`score_lock.json`) trước khi đọc nhãn test từ `inputs.parquet`.
Cần chạy xong LAVE bước 1–8 ([LAVE/README.md](../LAVE/README.md)) cho cấu hình tương ứng.

| Cấu hình | `--step7-dir` | `--step8-dir` | Kết quả |
|---|---|---|---|
| `pen1` (chính thức, phạt 1,0) | `LAVE/output/test` | `LAVE/output/rq23` | `results/pen1/` |
| `pen10` (đối chiếu bản báo cáo 28/11, phạt 10) | `LAVE/output/test_pen10` | `LAVE/output/rq23_pen10` | `results/pen10/` |

## Cách chạy (WSL, từ thư mục gốc repo)

```bash
source ~/venv-lave/bin/activate
python evaluating/section6/lave_vs_pqve.py             # một phép so sánh, cấu hình pen1 -> results/pen1/section6/
python evaluating/section7/rq2_lave_vs_no_b2_flip.py --report-docx /mnt/c/MY-FILES/LAB-THAY-THO/Bao_cao_GRACE_Ext20_Tuong_tac_ngu_canh_ma.docx
bash evaluating/run_all.sh                             # cả hai mục, cả pen1 và pen10, kèm đối chiếu file Word
bash evaluating/run_all.sh section6                    # chỉ Mục 6
bash evaluating/run_all.sh section7 pen10              # chỉ Mục 7, cấu hình pen10
```

Mỗi script ghi `<output-dir>/<tên>.json` (mặc định `evaluating/results/pen1/<mục>/`) gồm AP/AUROC/MCC của A và B, Δ, CI 95% và (khi có `--report-docx`) từng giá trị đã so với bảng của báo cáo ở đúng độ chính xác của báo cáo (5 chữ số ở Mục 6, 4 chữ số ở Mục 7). Mã thoát 0 chỉ khi mọi giá trị đã so đều khớp. `results/<cấu hình>/<mục>/logs/` giữ log từng script; `summary.md` trong cùng thư mục là bảng tổng hợp của mục đó (cột "Report match" là số giá trị khớp trên số giá trị đã so của cả file, tính chung cho hai dataset).

## Kết quả

### Cấu hình chính thức (phạt 1,0): `results/pen1/`

Δ = M(A) − M(B), CI 95%. Bảng đầy đủ kèm AP/AUROC/MCC của từng mô hình: [`section6/summary.md`](results/pen1/section6/summary.md), [`section7/summary.md`](results/pen1/section7/summary.md).

#### Mục 6

| So sánh (A − B) | Dataset | ΔAP [CI 95%] | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|
| LAVE (P_post) - PQVE (P_pre) | devign | +0.0162 [-0.0016; +0.0341] | +0.0230 [+0.0101; +0.0366] | +0.0728 [+0.0408; +0.1044] |
| LAVE (P_post) - PQVE (P_pre) | reveal | +0.1215 [+0.0687; +0.1716] | +0.0244 [+0.0020; +0.0475] | +0.0672 [+0.0140; +0.1180] |
| LAVE (P_post) - B2 | devign | +0.2151 [+0.1755; +0.2531] | +0.2080 [+0.1707; +0.2464] | +0.3172 [+0.2558; +0.3797] |
| LAVE (P_post) - B2 | reveal | +0.3381 [+0.2729; +0.4094] | +0.2707 [+0.2145; +0.3256] | +0.3561 [+0.2855; +0.4275] |
| LAVE (P_post) - B0 | devign | +0.1854 [+0.1458; +0.2235] | +0.1980 [+0.1620; +0.2342] | +0.3210 [+0.2571; +0.3829] |
| LAVE (P_post) - B0 | reveal | +0.3342 [+0.2646; +0.4057] | +0.2629 [+0.2025; +0.3213] | +0.3414 [+0.2616; +0.4194] |
| PQVE (P_pre) - B2 | devign | +0.1989 [+0.1585; +0.2387] | +0.1850 [+0.1456; +0.2263] | +0.2444 [+0.1834; +0.3079] |
| PQVE (P_pre) - B2 | reveal | +0.2166 [+0.1596; +0.2790] | +0.2464 [+0.1897; +0.2986] | +0.2889 [+0.2162; +0.3602] |
| PQVE (P_pre) - B0 | devign | +0.1692 [+0.1310; +0.2068] | +0.1749 [+0.1387; +0.2124] | +0.2482 [+0.1866; +0.3071] |
| PQVE (P_pre) - B0 | reveal | +0.2127 [+0.1551; +0.2733] | +0.2385 [+0.1812; +0.2933] | +0.2742 [+0.2032; +0.3457] |
| B2 - B0 | devign | -0.0297 [-0.0489; -0.0101] | -0.0100 [-0.0280; +0.0078] | +0.0038 [-0.0329; +0.0402] |
| B2 - B0 | reveal | -0.0039 [-0.0188; +0.0089] | -0.0079 [-0.0357; +0.0183] | -0.0147 [-0.0530; +0.0233] |

#### Mục 7

| So sánh (A − B) | Dataset | ΔAP [CI 95%] | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | devign | +0.0001 [-0.0094; +0.0096] | +0.0033 [-0.0035; +0.0103] | +0.0219 [+0.0000; +0.0433] |
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | reveal | +0.0544 [+0.0157; +0.0906] | +0.0117 [-0.0054; +0.0283] | +0.0584 [+0.0181; +0.1004] |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | devign | -0.0030 [-0.0083; +0.0017] | -0.0019 [-0.0050; +0.0010] | +0.0023 [-0.0103; +0.0150] |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | reveal | -0.0178 [-0.0530; +0.0200] | -0.0016 [-0.0164; +0.0119] | +0.0198 [-0.0104; +0.0500] |
| LAVE - LAVE without the mean B2-rand score | devign | -0.0000 [-0.0005; +0.0004] | +0.0001 [-0.0002; +0.0005] | +0.0052 [+0.0014; +0.0098] |
| LAVE - LAVE without the mean B2-rand score | reveal | +0.0014 [-0.0025; +0.0071] | +0.0001 [-0.0014; +0.0018] | -0.0041 [-0.0126; +0.0020] |
| LAVE - LAVE with B2 replaced by B2_nocpg | devign | +0.0052 [-0.0058; +0.0160] | +0.0072 [+0.0000; +0.0143] | +0.0210 [-0.0008; +0.0421] |
| LAVE - LAVE with B2 replaced by B2_nocpg | reveal | +0.0455 [+0.0117; +0.0809] | +0.0159 [-0.0004; +0.0323] | +0.0468 [+0.0100; +0.0846] |
| LAVE − PQVE (RQ4) | devign | +0.0162 [-0.0016; +0.0341] | +0.0230 [+0.0101; +0.0366] | +0.0728 [+0.0408; +0.1044] |
| LAVE − PQVE (RQ4) | reveal | +0.1215 [+0.0687; +0.1716] | +0.0244 [+0.0020; +0.0475] | +0.0672 [+0.0140; +0.1180] |

### Đối chiếu với file Word báo cáo (bản 28/11)

Số giá trị khớp (bằng nhau ở đúng độ chính xác của báo cáo) trên số giá trị đã so, theo từng script.

#### Mục 6

| Script | pen10 (so với báo cáo 28/11) | pen1 (chính thức, so với báo cáo 28/11) |
|---|---|---|
| `section6/lave_vs_pqve.py` | 30/30 | 6/30 |
| `section6/lave_vs_b2.py` | 30/30 | 6/30 |
| `section6/lave_vs_b0.py` | 30/30 | 6/30 |
| `section6/pqve_vs_b2.py` | 30/30 | 30/30 |
| `section6/pqve_vs_b0.py` | 30/30 | 30/30 |
| `section6/b2_vs_b0.py` | 30/30 | 30/30 |

#### Mục 7

| Script | pen10 (so với báo cáo 28/11) | pen1 (chính thức, so với báo cáo 28/11) |
|---|---|---|
| `section7/rq2_lave_vs_no_b2_flip.py` | 24/24 | 1/24 |
| `section7/rq2_lave_vs_no_b2_nolabel.py` | 24/24 | 0/24 |
| `section7/rq2_lave_vs_no_b2_rand.py` | 24/24 | 3/24 |
| `section7/rq3_lave_vs_b2_nocpg.py` | 24/24 | 1/24 |
| `section7/rq4_lave_vs_pqve.py` | 30/30 | 6/30 |

- Cấu hình `pen10` khớp **306/306** giá trị, nên các script này tái tạo đúng Mục 6 và Mục 7 của báo cáo 28/11 (bản báo cáo dùng phạt 10 cho 102 tích tương tác).
- Cấu hình chính thức `pen1` (phạt 1,0, như văn bản Mục 5.4) giữ nguyên các phép so sánh không có LAVE (`pqve_vs_b2`, `pqve_vs_b0`, `b2_vs_b0`: khớp hoàn toàn), còn mọi phép so sánh có LAVE đổi theo hệ số phạt; chỉ các số của P_pre, B2, B0 trong các file đó còn khớp.
- Trên Devign, với phạt 1, ΔAP(LAVE − PQVE) = +0,0162 có CI 95% [−0,0016; +0,0341] chứa 0; ΔAUROC và ΔMCC vẫn có CI nằm trên 0.
