<p align="center">
  <img src="REPORT-LATEX/UET_VNU_logo_highres.png" alt="Logo Trường Đại học Công nghệ, ĐHQGHN" width="140">
</p>

<h1 align="center">Nghiên cứu tái lập và đánh giá về phát hiện lỗ hổng mã nguồn bằng mô hình ngôn ngữ lớn</h1>

<p align="center">
  Kho mã nguồn Khóa luận tốt nghiệp đại học hệ chính quy, ngành Khoa học máy tính<br>
  Trường Đại học Công nghệ, Đại học Quốc gia Hà Nội, 2026
</p>

<p align="center"><b>Tiếng Việt</b> | <a href="README.en.md">English</a></p>

## Tổng quan

Khóa luận nghiên cứu bài toán phát hiện lỗ hổng bảo mật ở cấp hàm cho mã nguồn C/C++ trên hai bộ dữ liệu Devign và ReVeal. Phần thứ nhất tái lập phương pháp GRACE (Lu và cộng sự, 2024), vốn kết hợp ví dụ minh họa truy xuất được, đồ thị thuộc tính mã (CPG) và in-context learning, trên mô hình mã nguồn mở Qwen3-Coder-30B-A3B-Instruct (lượng tử hóa Q4_K_M), rồi chẩn đoán vai trò của từng thành phần qua các arm B0–B3 và các biến thể của chúng. Phần thứ hai đề xuất LAVE, một mô hình hồi quy logistic kết hợp 34 đặc trưng mã nguồn SRC-34, điểm dự đoán của LLM, độ nhạy của điểm với nhãn ví dụ và các tích tương tác. LAVE được so sánh với mô hình đối chứng PQVE chỉ dùng SRC-34, với các arm GRACE và với bộ phân loại có giám sát SUP-LR, bằng bootstrap ghép cặp theo nhóm.

## Thông tin khóa luận

| Mục | Nội dung |
|---|---|
| Tên đề tài | Nghiên cứu tái lập và đánh giá về phát hiện lỗ hổng mã nguồn bằng mô hình ngôn ngữ lớn |
| Sinh viên thực hiện | Nguyễn Quang Dũng |
| Mã sinh viên | 23021497 |
| Lớp | QH-2023-I/CQ-I-CS3 |
| Ngành | Khoa học máy tính |
| Giảng viên hướng dẫn | TS. Nguyễn Đại Thọ |
| Đơn vị | Trường Đại học Công nghệ, Đại học Quốc gia Hà Nội |
| Năm | 2026 |
| Mã nguồn LaTeX của báo cáo | [REPORT-LATEX/](REPORT-LATEX/) (tệp chính [main.tex](REPORT-LATEX/main.tex)) |

## Mục lục

[Bản đồ thư mục](#bản-đồ-thư-mục) · [Yêu cầu môi trường](#yêu-cầu-môi-trường-tổng-quát) · [Lộ trình chạy](#hai-lộ-trình-chạy) · [I. GRACE](#i-grace-gốc-b2-hướng-dẫn-tái-tạo-pipeline) · [II. LAVE](#ii-mô-hình-logistic-lave-p_post) · [III. PQVE](#iii-mô-hình-logistic-pqve-p_pre) · [IV. Đánh giá](#iv-đánh-giá-và-xuất-benchmark) · [V. Kết quả](#v-kết-quả) · [VI. LAVE bỏ tích tương tác](#vi-đối-chứng-lave-bỏ-ma-trận-tích-tương-tác) · [VII. Manifest](#vii-manifest-của-lượt-chạy) · [VIII. Complementarity](#viii-mốc-có-giám-sát-pqve-b2-và-routing) · [IX. SUP-LR](#ix-phân-tích-phụ-về-sup-lr) · [Tham chiếu và giấy phép](#tham-chiếu-và-giấy-phép)

- [I. GRACE gốc (B2): hướng dẫn tái tạo pipeline](#i-grace-gốc-b2-hướng-dẫn-tái-tạo-pipeline)
  - [Bước 1: Tải dataset và chuẩn hóa ID](#bước-1--tải-dataset-và-chuẩn-hóa-id) · [Bước 2: Làm sạch và chốt donor bank](#bước-2--làm-sạch-và-chốt-donor-bank) · [Bước 3: Trích xuất CPG](#bước-3--trích-xuất-cpg-bằng-joern) · [Bước 4: Vector CodeT5](#bước-4--tạo-vector-codet5)
  - [Bước 5: Chạy các arm chẩn đoán GRACE](#bước-5-chạy-các-arm-chẩn-đoán-grace) · [5.5 Benchmark và bootstrap giữa các arm](#55-tính-điểm-benchmark-của-các-arm-đã-chạy) · [Thứ tự chạy các arm](#thứ-tự-chạy-của-các-arm) · [README từng arm](#readme-từng-arm) · [Raw response](#raw-response-từ-các-lần-chạy-arm-thực-tế)
- [II. Mô hình logistic LAVE (P_post)](#ii-mô-hình-logistic-lave-p_post)
- [III. Mô hình logistic PQVE (P_pre)](#iii-mô-hình-logistic-pqve-p_pre)
- [IV. Đánh giá và xuất benchmark](#iv-đánh-giá-và-xuất-benchmark) · [Số liệu mô tả trong khóa luận](#số-liệu-mô-tả-trong-khóa-luận)
- [V. Kết quả](#v-kết-quả)
- [VI. Đối chứng LAVE bỏ ma trận tích tương tác](#vi-đối-chứng-lave-bỏ-ma-trận-tích-tương-tác)
- [VII. Manifest của lượt chạy](#vii-manifest-của-lượt-chạy)
- [VIII. Mốc có giám sát, PQVE-B2 và routing](#viii-mốc-có-giám-sát-pqve-b2-và-routing)
- [IX. Phân tích phụ về SUP-LR](#ix-phân-tích-phụ-về-sup-lr)

## Bản đồ thư mục

| Thư mục | Vai trò |
|---|---|
| [GRACE/](GRACE/README.md) | Tái lập GRACE: mã dùng chung (`shared/`), notebook và README của từng arm (`B0/`, `B1s/`, `B2s/`, `B3s/`), lần dựng lại nhóm B3 (`B3v2/`), benchmark và bootstrap giữa các arm (`benchmarking/`), raw records đã chạy (`history/`) và registry ngưỡng (`thresholds.json`). |
| [LAVE/](LAVE/README.md) | Mô hình đề xuất LAVE (P_post): huấn luyện các view SUP, tính đặc trưng mã tĩnh, gộp điểm LLM, dựng ma trận 149 cột, huấn luyện, chấm điểm test và các biến thể RQ2/RQ3. |
| [PQVE/](PQVE/README.md) | Mô hình đối chứng PQVE (P_pre) chỉ dùng 34 đặc trưng SRC-34. |
| [evaluating/](evaluating/README.md) | So sánh theo cặp trên split test (ΔAP, ΔAUROC, ΔMCC kèm CI 95% bootstrap), xuất `benchmark.json` và số liệu mô tả của khóa luận (`report_facts.py`). |
| [Complementarity/](Complementarity/README.md) | Mốc có giám sát (SUP-LR, SUP-MLP, SUP-METRIC), PQVE-B2, bảng sửa–hỏng, routing theo ngân sách gọi LLM và chi phí. |
| [LAVE_Ablations/](LAVE_Ablations/README.md) | Đối chứng LAVE bỏ 102 tích tương tác (mô hình 47 cột). |
| [LAVE_vs_SUP/](LAVE_vs_SUP/README.md) | Phân tích phụ: LAVE so với SUP-LR, SUP-MLP và các chẩn đoán vì sao SUP-LR vượt B2. |
| [manifest/](manifest/README.md) | Manifest của lượt chạy: SHA-256 và kích thước các tệp mà bảng kết quả dựa vào, kèm commit và môi trường. |
| [REPORT-LATEX/](REPORT-LATEX/) | Mã nguồn LaTeX của báo cáo khóa luận, sơ đồ HTML ([diagrams/](REPORT-LATEX/diagrams/README.md)) và bản PDF dùng trong báo cáo ([images/](REPORT-LATEX/images/README.md)). |

## Yêu cầu môi trường tổng quát

| Thành phần | Yêu cầu |
|---|---|
| Hệ điều hành | Linux x86_64. Trên Windows, chạy trong WSL (Ubuntu 24.04). |
| Python | 3.11. Thư viện của pipeline GRACE khóa trong [GRACE/shared/environment/requirements.txt](GRACE/shared/environment/requirements.txt), của LAVE, PQVE và phần đánh giá trong [LAVE/requirements.txt](LAVE/requirements.txt) và [PQVE/requirements.txt](PQVE/requirements.txt). |
| Java và Joern | Cần cho Bước 3 (trích xuất CPG). Joern đặt tại `.tools/joern` trong repo, biến `JOERN_HOME` trỏ tới đó. Joern không chạy trực tiếp trên Windows. |
| GPU cho suy luận LLM | Kaggle Notebook với 2 x NVIDIA Tesla T4 (cấu hình ghi trong [inference_runtime_lock.json](GRACE/shared/kaggle_workflow/inference_runtime_lock.json)), cùng Kaggle CLI đã đăng nhập. |
| Dung lượng đĩa | Khoảng 8 GB trống nếu tải các bundle đã đóng gói từ Google Drive (Phần II, Mục 0). |

Mọi lệnh trong README chạy từ thư mục gốc của repository, ký hiệu là `<repo-root>` (thư mục chứa tệp README này sau khi clone).

## Hai lộ trình chạy

1. **Chạy lại từ đầu.** Đi lần lượt Phần I, Bước 1–4 (tải dataset, làm sạch, trích xuất CPG, tạo vector CodeT5), Bước 5 (dựng bundle, chạy inference Qwen trên Kaggle, khóa ngưỡng, chạy test cho từng arm), rồi Phần II–IV và các phần phân tích. Lộ trình này cần Joern, GPU Kaggle và nhiều giờ GPU cho mỗi arm.
2. **Dùng artifact và records đã đóng gói.** Tải các bundle Drive (Phần I, mục 5.0 A hoặc Phần II, Mục 0) để có dataset, donor bank, cache CodeT5 và CPG, dựng `inputs.parquet` bằng `GRACE/build_frozen_inputs.py`, rồi dùng raw records trong `GRACE/history/`, `GRACE/B2s/B2-nocpg/` và `GRACE/B3v2/evidence/` cùng các tệp benchmark đã có trong repo để chạy từ mục 5.5 và Phần II–IV mà không cần gọi lại LLM.

## I. GRACE gốc (B2): hướng dẫn tái tạo pipeline

README này ghi từng bước để tái tạo các đầu vào GRACE B2 từ dataset gốc. Mọi lệnh chạy trong WSL (Ubuntu 24.04), từ thư mục gốc của repo (`<repo-root>`); phần Joern cũng chạy trong WSL. Đường dẫn output bên dưới đều nằm trong repo tại `GRACE/output/`.

### Môi trường chạy

- Python 3.11, Linux x86_64 cho pipeline đầy đủ; Joern cần Java và không chạy trực tiếp trên Windows.
- Cài các thư viện đã khóa phiên bản: `python -m pip install -r GRACE/shared/environment/requirements.txt`.
- Với Joern, cài Joern tại `.tools/joern` trong repo và để biến `JOERN_HOME` trỏ tới đó khi chạy ở WSL.

### Bước 1 — Tải dataset và chuẩn hóa ID

- **Các file script cần thiết:** [download_contract_data.py](GRACE/shared/download_contract_data.py), [evaluation_contract.yaml](GRACE/shared/evaluation_contract.yaml).

- **Câu lệnh chạy** (từ repo root):

  ```bash
  python GRACE/shared/download_contract_data.py --dataset devign --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/devign/raw
  python GRACE/shared/download_contract_data.py --dataset reveal --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/reveal/raw
  ```

- **Output sinh ra:** `GRACE/output/local_full/{devign,reveal}/raw/`, mỗi dataset có `train.jsonl`, `validation.jsonl`, `test.jsonl` và `data_manifest.json`. ID được chuẩn hóa theo `devign:<split>:<source_id>` hoặc `reveal:<split>:<row_index>`.

- **Output đã chạy sẵn:** dataset sáu split nằm trong bundle Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5). Tải đủ [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) và [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view); bundle chứa thêm donor bank và CodeT5 cache ở Bước 2/4.

### Bước 2 — Làm sạch và chốt donor bank

- **Các file script cần thiết:** [freeze_research_data.py](GRACE/freeze_research_data.py). Script dùng raw dataset ở Bước 1 và CPG train ở Bước 3.

- **Câu lệnh chạy:** sau khi đã có CPG train của cả Devign và ReVeal từ Bước 3, chạy từ repo root:

  ```bash
  python GRACE/freeze_research_data.py
  ```

- **Output sinh ra:** `GRACE/output/research_freeze_20261101/{devign,reveal}/` gồm donor bank, dữ liệu từng split, manifest, thống kê và cờ near-duplicate; `GRACE/output/research_freeze_20261101/freeze_manifest.json` ghi hash script và artifact. Devign giữ **21.691/21.854** donor; ReVeal giữ **17.636/18.187** donor. Near-duplicate token 3-gram Jaccard ≥ 0,9 được đánh dấu để audit, không tự động loại khỏi evaluation.

- **Output đã chạy sẵn:** donor bank đã chốt và freeze evidence nằm trong bundle Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5), tải bằng các [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) và [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view).

> **Thứ tự phụ thuộc:** dù được trình bày là Bước 2 theo vai trò của nó, script freeze cần `cpg/train.jsonl`; thứ tự thực thi thực tế là Bước 1 → tạo CPG train ở Bước 3 → quay lại chạy lệnh Bước 2 → hoàn thành các split CPG còn lại nếu chưa chạy.

### Bước 3 — Trích xuất CPG bằng Joern

- **Các file script cần thiết:** [prepare_joern_cpg.py](GRACE/shared/prepare_joern_cpg.py), [graph_extractor.py](GRACE/shared/graph_extractor.py). Cần cài Joern và Java riêng.

- **Câu lệnh chạy** (Linux/WSL, từ repo root):

  ```bash
  export JOERN_HOME="$PWD/.tools/joern"
  for dataset in devign reveal; do
    for split in train validation test; do
      python GRACE/shared/prepare_joern_cpg.py \
        --dataset "$dataset" \
        --input "GRACE/output/local_full/$dataset/raw/$split.jsonl" \
        --output "GRACE/output/local_full/cpg_recovered_joern_final_20261031/$dataset/cpg/$split.jsonl" \
        --joern-home "$JOERN_HOME"
    done
  done
  ```

- **Output sinh ra:** `GRACE/output/local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/{train,validation,test}.jsonl`, kèm checkpoint và thông tin audit. Mẫu Joern không tạo được graph vẫn có record lỗi để kiểm tra. Script giới hạn tối đa 10 workers.

- **Output đã chạy sẵn:** sáu CPG JSONL và provenance nằm trong bundle Drive [cpg](https://drive.google.com/drive/folders/1TDHuPeGgRmYgMB9kTifNjCrrtYjBgBJx). Tải đủ [part001](https://drive.google.com/file/d/1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T/view), [part002](https://drive.google.com/file/d/1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw/view), [part003](https://drive.google.com/file/d/1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31/view), [part004](https://drive.google.com/file/d/1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm/view), [part005](https://drive.google.com/file/d/1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f/view) và [manifest SHA-256](https://drive.google.com/file/d/1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM/view).

### Bước 4 — Tạo vector CodeT5

- **Các file script cần thiết:** [prepare_embedding_cache.py](GRACE/shared/prepare_embedding_cache.py), [embedding_engine.py](GRACE/shared/embedding_engine.py). Model `Salesforce/codet5-base` được pin ở revision `02cd2d31bb7c6d0e4d91156167b2de044989c733`; vector float32, 768 chiều, masked-mean pooling, max length 512.

- **Câu lệnh chạy** (từ repo root):

  ```bash
  python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/devign/raw --out GRACE/output/local_full/devign/embedding_cache --batch-size 64
  python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/reveal/raw --out GRACE/output/local_full/reveal/embedding_cache --batch-size 64
  ```

- **Output sinh ra:** `GRACE/output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/`, mỗi split có `vectors.npy` và `manifest.json` ghi thứ tự ID cùng code SHA-256. Cache có sẵn còn kèm `import_provenance.json`.

- **Output đã chạy sẵn:** sáu cache CodeT5 đã đóng gói trong bundle Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5), tải bằng [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) và [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view). Bản helper Kaggle riêng cho Devign validation/test ([script](GRACE/shared/embeddings/prepare_embedding_cache_devign_kaggle.py)) được xác minh với package manifest, cần Linux/GPU.

### Bước 5: Chạy các arm chẩn đoán GRACE
#### 5.0 Chuẩn bị và kiểm tra đầu vào dùng chung

Chạy một lần trước khi dựng bundle cho bất kỳ arm nào. Dữ liệu nằm ngoài Git, đặt trong `GRACE/output/` và `GRACE/data/`. Không đưa nhãn validation/test vào Kaggle bundle.

##### A. Khôi phục đầu ra đã đóng gói trên Google Drive (nếu không chạy lại bước 1–4)

- **Dataset, donor bank đã chốt và cache CodeT5:** tải ba part và manifest SHA-256 (link ở Bước 1/2/4) vào `GRACE/output/downloads/vector_embedding`, rồi ghép và kiểm tra:

  ```bash
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir GRACE/output/downloads/vector_embedding
  ```

- **CPG sáu split:** tải sáu part và file `*.parts.json` (link ở Bước 3) vào `GRACE/output/downloads/cpg`, rồi chạy:

  ```bash
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir GRACE/output/downloads/cpg
  ```

- Giải nén archive vào đúng cây thư mục ở **Output sinh ra** của Bước 1–4 (xem danh sách file trong ZIP trước), rồi xác nhận manifest nội bộ và ID/code hash.

##### B. Chốt cây dữ liệu local

Cần đủ các đầu vào sau dưới `GRACE/`; thiếu hoặc sai một đầu vào thì dừng và khôi phục đúng artefact.

| Đầu vào | Vị trí chuẩn | Nguồn tạo |
|---|---|---|
| Dataset raw sáu split | `output/local_full/{devign,reveal}/raw/` | Bước 1 |
| Freeze gồm donor bank, manifest và raw split | `output/research_freeze_20261101/{devign,reveal}/` và `freeze_manifest.json` | Bước 2, sau khi có CPG train ở Bước 3 |
| CPG sáu split | `output/local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/` | Bước 3 |
| CodeT5 embeddings | `output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/` | Bước 4 |
| Bảng nhãn frozen validation/test | `output/frozen_inputs/inputs.parquet` | Lệnh dưới đây, sau Bước 2 |
| B2 specs/prompt cache của từng split | `output/b2_frozen_donor/{devign,reveal}/{validation,test}/` | Notebook B2 (mục C) |

Dựng bảng nhãn frozen từ freeze, chạy từ repo root:

```bash
python GRACE/build_frozen_inputs.py
```

- **Input:** `{split}_raw.jsonl` và `{split}_manifest.jsonl` trong `GRACE/output/research_freeze_20261101/{devign,reveal}/`.
- **Output:** `GRACE/output/frozen_inputs/inputs.parquet` (10.011 dòng; cột `id`, `dataset`, `split`, `target_label`, `group_id`). File có nhãn test nên giữ local; nếu đã có thì script chỉ kiểm tra khớp, không ghi đè.
- **Dùng ở:** import output validation của từng arm, mục 5.5, Phần II–IV.

Đầu vào riêng của B3 (specs CPG, pool contrastive đã duyệt): [README B3](GRACE/B3s/B3/README.md#quy-trình-tạo-pool-các-contrastive-demo).

##### C. Quy trình chuẩn cho B2 và các arm phụ thuộc B2

Chạy notebook B2 một lượt cho mỗi split, retrieval trực tiếp từ `output/research_freeze_20261101/<dataset>/donors.jsonl`. Output: `output/b2_frozen_donor/<dataset>/<split>/`, manifest phải ghi SHA-256 donor trùng `freeze_manifest.json`. Không chạy lại riêng các hàng có demo bị loại; không dùng `b2_reconciled`. Các arm phụ thuộc B2 dùng lại specs/prompt này; cache sai donor bank bị từ chối, khi đó tạo lại toàn bộ split.

##### D. Kiểm tra trước khi dựng bundle

1. `freeze_manifest.json` khớp các file freeze và donor bank của cả hai dataset.
2. Census mỗi split: Devign validation/test 2.732; ReVeal validation 2.273, test 2.274.
3. B2: mỗi prompt-set khớp hash tham chiếu; tổng 10.011 prompt trên bốn dataset/split.
4. B3: làm checklist specs/pool trong [README B3](GRACE/B3s/B3/README.md#quy-trình-tạo-pool-các-contrastive-demo).
5. Mở `01_build_bundles.ipynb` của arm. Nếu kiểm tra nào chưa đạt thì dừng, không đẩy bundle lên Kaggle.

#### Quy trình chung

Mỗi arm chạy theo cùng thứ tự: dựng bundle riêng của arm → chạy inference trên validation → khóa ngưỡng ở local → dựng bundle test mang ngưỡng đã khóa → chạy inference test. Không dùng bundle của arm khác thay thế. Các hướng dẫn riêng ở những mục arm bên dưới ghi đúng cấu hình, lệnh Kaggle và output của từng arm.

##### 5.1 Chuẩn bị model dùng trong inference

- **File cần dùng:** [notebook tải model](GRACE/shared/kaggle_model_setup/qwen3coder30b-prepare-notebook.ipynb); [bản notebook trên Kaggle](https://www.kaggle.com/code/quangdung1111/qwen3coder30b-prepare-notebook).
- **Cách chạy:** mở notebook Kaggle, bật Internet, chạy các cell rồi lưu version để xuất model thành Notebook Output. Khi chạy kernel của từng arm, thêm output đó làm input.
- **Output sinh ra:** notebook tải file `/kaggle/working/qwen_gguf/Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf`; sau khi lưu version, file được mount trong `/kaggle/input/` của kernel inference.
- **Output đã có:** [Notebook Output trên Kaggle](https://www.kaggle.com/code/quangdung1111/qwen3coder30b-prepare-notebook). Nguồn là `ggml-org/Qwen3-Coder-30B-A3B-Instruct-GGUF`, revision `0ca51122012fe4a20dc82988ee58780b008ce4e3`. SHA-256 kỳ vọng: `f6050b4da22869aa3fb9d94bb3314e9fc5a027d4741c1f97761c387d6b2b2335`.

##### 5.2 Dựng bundle riêng của arm và split

- **File cần dùng:** [notebook dựng bundle B2](GRACE/B2s/B2/notebooks/01_build_bundles.ipynb) làm ví dụ; mỗi arm có notebook cùng tên trong thư mục `notebooks/` của arm đó. Các kiểm tra cấu hình chung nằm trong [arms.yaml](GRACE/shared/diagnostic_kit/configs/arms.yaml) và [protocol.yaml](GRACE/shared/diagnostic_kit/configs/protocol.yaml). Xem README của arm để biết input freeze, donor/spec/prompt cache và giá trị cần điền.
- **Cách chạy:** từ thư mục gốc repo, mở notebook `01_build_bundles.ipynb`, chọn `SPLIT = 'validation'` hoặc `SPLIT = 'test'`, điền các nguồn input theo README của arm rồi chạy hết cell. Với test, chỉ dựng bundle sau khi threshold lock của dataset/arm/seed đã được tạo. B2 minh họa quy trình trong [README B2](GRACE/B2s/B2/README.md).
- **Output sinh ra:** notebook tạo `dataset/` (ZIP bundle và metadata) cùng `kernel/` (notebook Kaggle đã được stage) trong `GRACE/output/kaggle/<arm>/<split>/`. Bundle gồm raw prompt, manifest, runtime lock và script inference. Specs và nhãn đích được giữ local.
- **Output đã có:** link dataset có sẵn, nếu có, được ghi trong README riêng của arm. Ví dụ input B2: [grace-b2-four-split-inputs-zip trên Kaggle](https://www.kaggle.com/datasets/quangdung1111/grace-b2-four-split-inputs-zip). Không có một bundle dùng chung cho mọi arm.

##### 5.3 Chạy validation và khóa ngưỡng

- **File cần dùng:** notebook [02_validation.ipynb của B2](GRACE/B2s/B2/notebooks/02_validation.ipynb) làm ví dụ; dùng notebook `02_validation.ipynb` trong thư mục arm tương ứng. Dùng script [03_lock_thresholds.py của B2](GRACE/B2s/B2/notebooks/03_lock_thresholds.py) để xem mẫu thao tác; mỗi arm có script khóa ngưỡng riêng. Quy tắc được mô tả trong [protocol.yaml](GRACE/shared/diagnostic_kit/configs/protocol.yaml), ngưỡng kế thừa của các arm được khai báo trong [arms.yaml](GRACE/shared/diagnostic_kit/configs/arms.yaml).
- **Cách chạy:** push kernel validation và input bundle theo đúng lệnh trong README arm; chạy đủ toàn bộ official validation. Tải Kaggle output về `GRACE/output/kaggle/<arm>/validation/`, sau đó chạy script khóa ngưỡng của arm từ root repo. Chọn `tau` theo MCC trên lưới 0,01–0,99, hòa thì ưu tiên ngưỡng gần 0,50; arm khai báo kế thừa phải dùng threshold của arm gốc. Không dựng/chạy test trước khi khóa thành công.
- **Output sinh ra:** Kaggle ghi `output/seed_<seed>/<dataset>/validation/records.jsonl`, `run_manifest.json` và `status.json`; script local cập nhật [thresholds.json](GRACE/thresholds.json) và tạo receipt/metadata phục vụ dựng test. Thư mục tải output và lệnh Kaggle cụ thể được ghi trong README mỗi arm.
- **Output đã có:** records đã chạy nằm trong `GRACE/history/` (xem mục Raw response bên dưới); ngưỡng đã khóa nằm trong [thresholds.json](GRACE/thresholds.json).

##### 5.4 Dựng bundle và chạy test bằng threshold đã khóa

- **File cần dùng:** cùng notebook `01_build_bundles.ipynb` để dựng test bundle và `04_test.ipynb` để chạy test. Ví dụ B2: [notebook test](GRACE/B2s/B2/notebooks/04_test.ipynb); xem [README B2](GRACE/B2s/B2/README.md) và README của arm cần chạy.
- **Cách chạy:** sau khi validation được khóa, đổi `SPLIT = 'test'` trong notebook dựng bundle, chạy lại, push kernel test và input bundle theo lệnh trong README arm. Dự đoán khóa là `pred_locked = 1` khi `s >= tau`; không chọn hoặc điều chỉnh ngưỡng theo nhãn hay metric test.
- **Output sinh ra:** tải output Kaggle về `GRACE/output/kaggle/<arm>/test/`; cần `status.json` báo `complete`, records đầy đủ dưới `output/seed_<seed>/<dataset>/test/records.jsonl` và `run_manifest.json`. Tính metric local bằng cách ghép records theo ID với nhãn test đã freeze.
- **Output đã có:** records test đã chạy (đã bỏ nhãn) nằm trong `GRACE/history/`.

##### 5.5 Tính điểm benchmark của các arm đã chạy

- **File cần dùng:** [notebook benchmark 14 arm](GRACE/benchmarking/benchmark_grace_arms.ipynb); [threshold registry](GRACE/benchmarking/thresholds.json); [khóa dependencies](GRACE/benchmarking/requirements-lock.txt); bảng nhãn frozen `GRACE/output/frozen_inputs/inputs.parquet`, dựng ở mục 5.0. `inputs.parquet` có nhãn test nên được giữ local, không publish. Raw records mặc định đọc từ [GRACE/history](GRACE/history/).
- **Cách chạy:** chạy từ thư mục gốc repo. Cài dependencies nếu môi trường chưa có, mở notebook, rồi chọn **Run All** để chạy cell thiết lập, 14 cell arm và cell cuối theo đúng thứ tự:

  ```bash
  python -m pip install -r GRACE/benchmarking/requirements-lock.txt
  python -m pip install jupyterlab
  jupyter lab GRACE/benchmarking/benchmark_grace_arms.ipynb
  ```

  Mặc định `DATA_SOURCE = "history"`. Nếu dùng inference mới, đặt records theo `GRACE/benchmarking/output/{dataset}/{split}/{arm}/{seed}/records.jsonl` rồi đổi thành `DATA_SOURCE = "output"`. Notebook kiểm tra ID/nhãn và hash threshold registry; dùng đúng ngưỡng đã khóa khi có entry, bao gồm B2-flip/B2-rep kế thừa B2. B3-family không có lock trong registry thì ghi rõ ngưỡng suy ra từ validation. Không chọn ngưỡng từ test.
- **Output sinh ra:** `GRACE/benchmarking/output/benchmark_results.json`, một JSON gồm metric theo arm/dataset/split/seed và điểm theo ID cho Ext20. Metric gồm AP, AUROC, MCC, balanced accuracy, precision, recall, F1, Brier, NLL và confusion counts. Notebook không tính CI bootstrap, McNemar hoặc Holm.
- **Output đã có:** [benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json) có 14 arm/68 nhóm. Các dòng prediction test trong JSON đã bỏ nhãn theo ID; metric tổng hợp được tính bằng nhãn frozen giữ local. Nếu artifact không có trong checkout, chạy lại notebook sau khi có `inputs.parquet` (mục 5.0). [Threshold registry](GRACE/benchmarking/thresholds.json) được đóng gói cùng notebook.
- **Tính delta giữa các arm:** chạy từ thư mục gốc repo, sau khi có `benchmark_results.json`:

  ```bash
  python GRACE/benchmarking/compute_arm_deltas.py
  ```

  Input: `benchmark_results.json` và `inputs.parquet`. Output: `GRACE/benchmarking/output/arm_deltas.json` (ΔAP/ΔAUROC/ΔMCC kèm CI 95% cho 9 cặp arm và tỷ lệ đổi dự đoán của B2-flip, B2-rep so với B2). Đã có sẵn trong repo.

- **Tính delta B2 − B2-nocpg và so với bộ phân loại hằng (RQ1):** chạy sau lệnh trên, cần thêm records và ngưỡng của B2-nocpg trong [GRACE/B2s/B2-nocpg](GRACE/B2s/B2-nocpg/README.md) (đã có sẵn trong repo):

  ```bash
  python GRACE/benchmarking/compute_constant_nocpg.py
  ```

  Output: `GRACE/benchmarking/output/constant_nocpg_deltas.json` (B2 − B2-nocpg, B2 và B0 so với bộ luôn đoán có lỗ hổng và bộ luôn đoán không có lỗ hổng, cùng bootstrap như trên). Đã có sẵn trong repo.

- **Tính delta nhóm B3 (RQ5):** các số liệu B3 trong khóa luận đến từ lần dựng lại pool cặp đối lập ở [GRACE/B3v2](GRACE/B3v2/README.md), không phải từ các dòng B3 trong `benchmark_results.json` (đó là lần chạy B3 cũ với một cặp cố định). Chạy:

  ```bash
  python GRACE/B3v2/compute_b3_deltas.py
  ```

  Output: [GRACE/B3v2/evidence/b3_deltas.json](GRACE/B3v2/evidence/b3_deltas.json), gồm metric test của bốn arm B3 và hiệu số với B0, B1, B2 và giữa các biến thể B3. Đã có sẵn trong repo.

#### Thứ tự chạy của các arm

Chạy theo thứ tự dưới đây. Mỗi arm vẫn có đủ bốn bước riêng: dựng bundle → validation → khóa ngưỡng → test.

1. **B2 trước, rồi các arm biến thể của B2.** Tạo prompt cache bằng retrieval trực tiếp từ donor bank đã freeze, rồi chạy validation, khóa ngưỡng B2 và test. B2 không phụ thuộc prediction hay output inference của arm khác. B2-nolabel, B2-labelonly, B2-rand, B2-flip và B2-rep dùng prompt/spec B2 làm đầu vào; B2-rand còn lấy donor ngẫu nhiên từ cùng donor bank freeze. B2-flip và B2-rep kế thừa ngưỡng B2 nên chỉ dựng bundle test sau khi ngưỡng B2 đã khóa.
2. **B0.** Độc lập với prediction/cache inference của các arm khác; chỉ cần dataset đã freeze. Có thể chạy sau B2 như thứ tự đề xuất.
3. **B1, rồi B1-full và B1-shuf.** Các arm B1 lấy query spec/CPG từ cache B2 nhưng không dùng prediction B2. B1-shuf còn cần prompt B1 và donor bank freeze để lấy graph thay thế; chạy B1 trước B1-shuf.
4. **B3, rồi B3-nodiff, B3-swap và B3-flip.** Nhóm này không phụ thuộc output inference B0/B1/B2; cần query specs CPG và pool contrastive đã duyệt theo README B3. B3-swap và B3-flip dùng cùng pool/prompt B3 và kế thừa ngưỡng B3; khóa B3 validation trước khi dựng test của hai arm này. B3-nodiff dùng pool một cặp đã khóa riêng theo quy trình B3. Kết quả B3 dùng trong khóa luận đến từ lần dựng lại pool và chạy lại cả bốn arm theo [GRACE/B3v2/README.md](GRACE/B3v2/README.md). Để tái lập số liệu của khóa luận, chạy nhóm B3 theo README đó thay cho quy trình B3 cũ.
5. **B2-nocpg (chạy sau, cho RQ1).** Dùng prompt B2 của từng ID, chỉ bỏ khối nút và cạnh CPG của hàm đích, khóa ngưỡng riêng. Hướng dẫn trong [GRACE/B2s/B2-nocpg/README.md](GRACE/B2s/B2-nocpg/README.md).

Trong từng nhóm, chỉ những phụ thuộc nêu trên mới buộc phải chờ output/threshold của arm gốc; không dùng metric test để dựng hay chọn prompt.

#### README từng arm

| Nhóm | Hướng dẫn |
|---|---|
| B0 | [B0](GRACE/B0/README.md) |
| B1 | [B1](GRACE/B1s/B1/README.md), [B1-full](GRACE/B1s/B1-full/README.md), [B1-shuf](GRACE/B1s/B1-shuf/README.md) |
| B2 | [B2](GRACE/B2s/B2/README.md), [B2-flip](GRACE/B2s/B2-flip/README.md), [B2-rep](GRACE/B2s/B2-rep/README.md), [B2-rand](GRACE/B2s/B2-rand/README.md), [B2-nolabel](GRACE/B2s/B2-nolabel/README.md), [B2-labelonly](GRACE/B2s/B2-labelonly/README.md), [B2-nocpg](GRACE/B2s/B2-nocpg/README.md) |
| B3 (lần chạy dùng trong khóa luận) | [B3 v2: pool, prompt, Kaggle và bootstrap cho cả bốn arm](GRACE/B3v2/README.md) |
| B3 (lần chạy cũ, một cặp cố định) | [B3](GRACE/B3s/B3/README.md), [B3-nodiff](GRACE/B3s/B3-nodiff/README.md), [B3-swap](GRACE/B3s/B3-swap/README.md), [B3-flip](GRACE/B3s/B3-flip/README.md) |

#### Raw response từ các lần chạy arm thực tế

Raw records được giữ trong [`GRACE/history/`](GRACE/history/) theo mẫu:

```text
GRACE/history/{dataset}/{split}/{arm}/{seed}/records.jsonl
```

Thư mục hiện có 72 file `records.jsonl` từ các lần chạy được chọn: 11 arm chính và 4 arm B3; gồm Devign/ReVeal, validation/test, seed 42 và các seed 42/43/44 của B1-shuf, B2-rand. B3-swap và B3-flip chỉ có test. Ví dụ: [B2 Devign validation seed 42](GRACE/history/devign/validation/B2/42/records.jsonl).

Bảng đối chiếu đủ từng file với arm/dataset/split/seed và nguồn run nằm trong [GRACE README — Raw inference records cho Ext20](GRACE/README.md#raw-inference-records-cho-ext20). Các records history giữ nguyên nội dung raw; không dùng bảng metric thay cho raw response.

**Lưu ý nhãn test:** các file test trong `GRACE/history/` đã bỏ trường top-level `label` để publish; bản đầy đủ và bảng nhãn `inputs.parquet` vẫn được giữ local. Link nguồn test trong bảng provenance cũng trỏ tới bản đã bỏ nhãn.

## II. Mô hình logistic LAVE (P_post)

Hồi quy logistic trên 149 đầu vào: 34 SRC-34 + 10 điểm LLM + 3 tín hiệu prompt + 102 tích tương tác. Chi tiết từng bước trong [LAVE/README.md](LAVE/README.md). Chạy trong WSL (Ubuntu 24.04), từ thư mục gốc repo, Python 3.11:

```bash
cd <repo-root>
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r LAVE/requirements.txt
```

### 0. Chuẩn bị dữ liệu Phần I (bỏ qua nếu đã chạy xong Phần I, Bước 1–4)

Dữ liệu Phần I cần có ở các vị trí bên dưới (không nằm trong Git). Nếu chưa chạy Phần I, tải từ Drive:

| Bundle | Link Drive | Gồm | Tải về / sau giải nén |
|---|---|---|---|
| `vector_embedding` | [thư mục](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5): [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view), [manifest](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view) | 6 split raw, 6 cache CodeT5, donor bank và freeze evidence | 203 MB / 0,4 GB |
| `cpg` | [thư mục](https://drive.google.com/drive/folders/1TDHuPeGgRmYgMB9kTifNjCrrtYjBgBJx): [part001](https://drive.google.com/file/d/1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T/view), [part002](https://drive.google.com/file/d/1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw/view), [part003](https://drive.google.com/file/d/1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31/view), [part004](https://drive.google.com/file/d/1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm/view), [part005](https://drive.google.com/file/d/1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f/view), [manifest](https://drive.google.com/file/d/1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM/view) | 6 CPG JSONL (cần cho bước freeze) và provenance | 470 MB / 6,7 GB |

Cần khoảng 8 GB trống và `curl`:

```bash
dl=GRACE/output/downloads
mkdir -p "$dl/vector_embedding" "$dl/cpg"
while read -r dir name id; do
  curl -L -o "$dl/$dir/$name" "https://drive.usercontent.google.com/download?id=$id&export=download&confirm=t"
done <<'EOF'
vector_embedding GRACE_B2_vector_embedding_bundle.zip.parts.json 1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO
vector_embedding GRACE_B2_vector_embedding_bundle.zip.part001 1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH
vector_embedding GRACE_B2_vector_embedding_bundle.zip.part002 1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq
vector_embedding GRACE_B2_vector_embedding_bundle.zip.part003 1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-
cpg GRACE_B2_cpg_bundle.zip.parts.json 1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM
cpg GRACE_B2_cpg_bundle.zip.part001 1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T
cpg GRACE_B2_cpg_bundle.zip.part002 1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw
cpg GRACE_B2_cpg_bundle.zip.part003 1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31
cpg GRACE_B2_cpg_bundle.zip.part004 1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm
cpg GRACE_B2_cpg_bundle.zip.part005 1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f
EOF
```

Ghép part, giải nén vào đúng cây thư mục và dựng freeze:

```bash
for name in vector_embedding cpg; do
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir "GRACE/output/downloads/$name"
done
python3 GRACE/shared/bundle_tools/place_bundles.py   --vector-zip GRACE/output/downloads/vector_embedding/GRACE_B2_vector_embedding_bundle.zip   --cpg-zip GRACE/output/downloads/cpg/GRACE_B2_cpg_bundle.zip
python3 GRACE/freeze_research_data.py
python3 GRACE/build_frozen_inputs.py
```

Kết quả nằm dưới `GRACE/output/`:

| Thư mục | Nội dung | Từ |
|---|---|---|
| `local_full/{devign,reveal}/raw/` | `train/validation/test.jsonl`, `data_manifest.json` | Phần I, Bước 1 (bundle `vector_embedding`) |
| `local_full/{devign,reveal}/embedding_cache/{split}/` | `vectors.npy`, `manifest.json`, `import_provenance.json` | Phần I, Bước 4 (bundle `vector_embedding`) |
| `local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/` | `{split}.jsonl` | Phần I, Bước 3 (bundle `cpg`) |
| `local_full/donor_bank/` | `*_new_bank.jsonl`, `freeze_evidence/` (kể cả `freeze_manifest.json` tham chiếu) | bundle `vector_embedding` |
| `research_freeze_20261101/` | `{devign,reveal}/{split}_raw.jsonl`, `{split}_manifest.jsonl`, `donors.jsonl`, `near_pairs.jsonl`, `stats.json` và `freeze_manifest.json` | Phần I, Bước 2 (`freeze_research_data.py`) |
| `frozen_inputs/inputs.parquet` | `id`, `dataset`, `split`, `target_label`, `group_id` của validation/test | Phần I, mục 5.0 B (`build_frozen_inputs.py`) |

Kiểm tra nhanh dữ liệu: `python LAVE/step1_train_sup.py --prepare-only`.

### 1. Sinh file tổng hợp đầu vào

- **Input:**
  - Freeze `GRACE/output/research_freeze_20261101` (Phần I, Bước 2) và cache CodeT5 `GRACE/output/local_full/{devign,reveal}/embedding_cache/` (Phần I, Bước 4).
  - [GRACE/benchmarking/output/benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json) (Phần I, Bước 5.5).
- **Câu lệnh:**

  ```bash
  python LAVE/step1_train_sup.py --output-root LAVE/output/sup_predictions
  python LAVE/step2_compute_source_metrics.py --output-dir LAVE/output/static_metrics
  python LAVE/step3_aggregate_llm_scores.py --benchmark-results GRACE/benchmarking/output/benchmark_results.json --output-dir LAVE/output/llm_10
  python LAVE/step4_build_interaction_matrix.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --llm-dir LAVE/output/llm_10 --output-dir LAVE/output/matrices
  python LAVE/verify_lave_inputs.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --llm-dir LAVE/output/llm_10 --benchmark-results GRACE/benchmarking/output/benchmark_results.json --matrix-dir LAVE/output/matrices --output LAVE/output/verification.json
  ```

- **Output:**
  - `LAVE/input/sup_inputs/`: lock và NPZ CodeT5.
  - `LAVE/output/sup_predictions/{devign,reveal}/sup_{validation,test}.npz`: 8 cột SUP/gate.
  - `LAVE/output/static_metrics/*_static_metrics.csv`: 26 đặc trưng mã tĩnh.
  - `LAVE/output/llm_10/*_llm_10.csv`: 10 điểm LLM.
  - `LAVE/output/matrices/{devign,reveal}_{validation,test}_lave_raw47.npz`, `_lave_149.npz`, `*_validation_scalers.json`, `manifest.json`.
  - `LAVE/output/verification.json`.

### 2. Huấn luyện LAVE

- **Input:** `LAVE/output/matrices/*_validation_lave_raw47.npz` và bảng nhãn `inputs.parquet` (đường dẫn `GRACE/output/frozen_inputs/inputs.parquet`).
- **Câu lệnh:**

  ```bash
  python LAVE/step6_train_lave.py --matrix-dir LAVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --output LAVE/output/model/lave_weights.npz
  ```

- **Output:** `LAVE/output/model/lave_weights.npz` (kèm ngưỡng MCC theo OOF của mô hình), `lave_weights.json`.
- **Tùy chọn:** `--interaction-penalty` (mặc định 1,0).

### 3. Sinh kết quả trên tập test

- **Input:** `LAVE/output/model/lave_weights.npz`, `LAVE/output/matrices/*_test_lave_raw47.npz`, [GRACE/benchmarking/output/benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json).
- **Câu lệnh:**

  ```bash
  python LAVE/step7_score_test.py --weights LAVE/output/model/lave_weights.npz --matrix-dir LAVE/output/matrices --benchmark-results GRACE/benchmarking/output/benchmark_results.json --output-dir LAVE/output/test
  ```

- **Output:** `LAVE/output/test/frozen_test_predictions.csv` (P_post, B2, B0), `score_lock.json`.

### 4. Chấm điểm các biến thể RQ2/RQ3

- **Input:** `LAVE/output/matrices`, `inputs.parquet`, `LAVE/output/test` (Mục 3); riêng RQ3 cần thêm `GRACE/B2s/B2-nocpg/` (output Qwen validation/test của B2 không CPG, có sẵn trong repo).
- **Câu lệnh:**

  ```bash
  for v in rq2_no_b2_flip_cue:RQ2_no_B2_flip_cue rq2_no_b2_nolabel_cue:RQ2_no_B2_nolabel_cue rq2_no_b2_rand_mean:RQ2_no_B2_rand_mean rq3_b2_replaced_by_nocpg:RQ3_B2_replaced_by_B2_nocpg; do
    python LAVE/step8_${v%%:*}.py --matrix-dir LAVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --step7-dir LAVE/output/test --output-dir LAVE/output/rq23/${v##*:}
  done
  ```

- **Output:** `LAVE/output/rq23/<biến thể>/frozen_predictions.csv`, `score_lock.json`.

## III. Mô hình logistic PQVE (P_pre)

Hồi quy logistic trên 34 đặc trưng SRC-34, dùng lại đầu ra Bước 1 và 2 của Phần II, Mục 1. Chi tiết trong [PQVE/README.md](PQVE/README.md). Môi trường như Phần II.

### 1. Ghép ma trận 34 cột

- **Input:** `LAVE/output/sup_predictions/` và `LAVE/output/static_metrics/` (Phần II, Mục 1).
- **Câu lệnh:**

  ```bash
  python PQVE/step4_build_src34_matrix.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --output-dir PQVE/output/matrices
  python PQVE/verify_pqve_inputs.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --matrix-dir PQVE/output/matrices --lave-matrix-dir LAVE/output/matrices --output PQVE/output/verification.json
  ```

- **Output:** `PQVE/output/matrices/{devign,reveal}_{validation,test}_pqve_34.npz`, `manifest.json`, `PQVE/output/verification.json`.

### 2. Huấn luyện PQVE

- **Input:** `PQVE/output/matrices/*_validation_pqve_34.npz` và `inputs.parquet`.
- **Câu lệnh:**

  ```bash
  python PQVE/step6_train_pqve.py --matrix-dir PQVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --output PQVE/output/model/pqve_weights.npz
  ```

- **Output:** `PQVE/output/model/pqve_weights.npz`.

### 3. Sinh kết quả trên tập test

- **Input:** `PQVE/output/model/pqve_weights.npz`, `PQVE/output/matrices/*_test_pqve_34.npz`, `inputs.parquet`.
- **Câu lệnh:**

  ```bash
  python PQVE/step7_evaluate_test.py --weights PQVE/output/model/pqve_weights.npz --matrix-dir PQVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --output-dir PQVE/output/test
  ```

- **Output:** `PQVE/output/test/frozen_test_predictions.csv`, `score_lock.json`, `test_metrics.json`.

## IV. Đánh giá và xuất benchmark

Tính AP/AUROC/MCC và Δ kèm CI 95% cho từng cặp mô hình. Chạy sau khi hoàn thành Phần II và Phần III. Chi tiết trong [evaluating/README.md](evaluating/README.md).

- **Input:**
  - `LAVE/output/test` (Phần II, Mục 3) và `LAVE/output/rq23` (Phần II, Mục 4).
  - `LAVE/output/model/lave_weights.npz` (Phần II, Mục 2), `PQVE/output/test` và `PQVE/output/model/pqve_weights.npz` (Phần III), [thresholds.json](GRACE/benchmarking/thresholds.json).
  - `inputs.parquet`.
- **Câu lệnh:**

  ```bash
  bash evaluating/run_all.sh pen1
  ```

- **Output:** `evaluating/results/pen1/` (JSON từng phép so sánh, `summary.md`) và `evaluating/results/pen1/benchmark.json`.

### Số liệu mô tả trong khóa luận

Các con số mô tả không do script đánh giá nào khác sinh ra (kích thước và tỷ lệ dương của từng split trước và sau làm sạch, số cặp của pool B3, tỷ lệ dự đoán dương ở ngưỡng 0,5 của B1, B2, B3, AUROC của các mô hình SUP trên validation, ví dụ `devign:test:21385` ở Hình 4.1, hệ số $C$ và ngưỡng đã khóa của LAVE, PQVE) được tính lại từ file trong repo bằng [evaluating/report_facts.py](evaluating/report_facts.py). Chạy sau Phần II, III và sau khi có [GRACE/B3v2/evidence](GRACE/B3v2/evidence):

```bash
python evaluating/report_facts.py
```

- **Input:** `inputs.parquet`, freeze trong `GRACE/output/research_freeze_20261101/`, `GRACE/B3v2/evidence/`, output của LAVE và PQVE.
- **Output:** [evaluating/results/pen1/report_facts.json](evaluating/results/pen1/report_facts.json). Đã có sẵn trong repo.

## V. Kết quả

Số liệu dưới đây lấy từ các file benchmark do code của từng bước tạo ra, nằm trong thư mục dự án.

### 1. Benchmark của các arm

- **File:** [GRACE/benchmarking/output/benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json), do [notebook benchmark](GRACE/benchmarking/benchmark_grace_arms.ipynb) tạo (Phần I, Bước 5.5).
- **Test split;** MCC ở ngưỡng của từng arm trong [thresholds.json](GRACE/benchmarking/thresholds.json): B2 theo ngưỡng đăng ký, B0 và B1 theo ngưỡng hiệu chỉnh hồi cứu trên validation đầy đủ.

| Arm | Devign AP | Devign AUROC | Devign MCC | ReVeal AP | ReVeal AUROC | ReVeal MCC |
|---|---|---|---|---|---|---|
| B0 | 0,5153 | 0,5405 | 0,0922 | 0,1260 | 0,5740 | 0,0874 |
| B1 | 0,5023 | 0,5335 | 0,0788 | 0,1238 | 0,5841 | 0,0523 |
| B1-full | 0,4979 | 0,5311 | 0,0696 | 0,1227 | 0,5782 | 0,0849 |
| B1-shuf (seed 42) | 0,5079 | 0,5431 | 0,0847 | 0,1238 | 0,5777 | 0,0378 |
| B1-shuf (seed 43) | 0,4988 | 0,5343 | 0,0497 | 0,1228 | 0,5798 | 0,0945 |
| B1-shuf (seed 44) | 0,5002 | 0,5351 | 0,0661 | 0,1185 | 0,5683 | 0,0604 |
| B2 | 0,4856 | 0,5305 | 0,0597 | 0,1221 | 0,5662 | 0,0645 |
| B2-flip | 0,4857 | 0,5240 | 0,0337 | 0,1051 | 0,5261 | 0,0372 |
| B2-labelonly | 0,5132 | 0,5462 | 0,0849 | 0,1308 | 0,6005 | 0,1199 |
| B2-nolabel | 0,4856 | 0,5269 | 0,0518 | 0,1219 | 0,5721 | 0,0835 |
| B2-rand (seed 42) | 0,4961 | 0,5318 | 0,0343 | 0,1227 | 0,5805 | 0,0453 |
| B2-rand (seed 43) | 0,4980 | 0,5336 | 0,0664 | 0,1235 | 0,5747 | 0,0596 |
| B2-rand (seed 44) | 0,5006 | 0,5327 | 0,0589 | 0,1235 | 0,5748 | 0,0665 |
| B2-rep | 0,4856 | 0,5305 | 0,0597 | 0,1221 | 0,5662 | 0,0645 |
| B3 | 0,5024 | 0,5351 | 0,0735 | 0,1130 | 0,5292 | 0,0400 |
| B3-nodiff | 0,5007 | 0,5359 | 0,0530 | 0,1189 | 0,5572 | 0,0603 |
| B3-swap | 0,5048 | 0,5328 | 0,0728 | 0,1208 | 0,5613 | 0,0752 |
| B3-flip | 0,5095 | 0,5389 | 0,0880 | 0,1224 | 0,5644 | 0,0767 |

Bốn dòng B3, B3-nodiff, B3-swap và B3-flip ở bảng trên thuộc lần chạy B3 cũ có trong `benchmark_results.json`. Số liệu nhóm B3 dùng trong khóa luận lấy từ [GRACE/B3v2/evidence/b3_deltas.json](GRACE/B3v2/evidence/b3_deltas.json) (xem [GRACE/B3v2/README.md](GRACE/B3v2/README.md)).

### 2. Kết quả delta giữa các arm

- **File:** [GRACE/benchmarking/output/arm_deltas.json](GRACE/benchmarking/output/arm_deltas.json), do [compute_arm_deltas.py](GRACE/benchmarking/compute_arm_deltas.py) tạo (Phần I, Bước 5.5).
- **Δ = M(A) − M(B)** trên test split, CI 95% bootstrap ghép cặp theo nhóm (5.000 lượt, seed 20261117).

| So sánh (A − B) | Dataset | ΔAP [CI 95%] | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|
| B2 − B0 | devign | −0,0297 [−0,0489; −0,0101] | −0,0100 [−0,0280; +0,0078] | −0,0325 [−0,0750; +0,0106] |
| B2 − B0 | reveal | −0,0039 [−0,0188; +0,0089] | −0,0079 [−0,0357; +0,0183] | −0,0229 [−0,0630; +0,0153] |
| B2 − B2-rand (seed 42) | devign | −0,0105 [−0,0256; +0,0054] | −0,0013 [−0,0158; +0,0140] | +0,0254 [−0,0152; +0,0673] |
| B2 − B2-rand (seed 42) | reveal | −0,0006 [−0,0126; +0,0106] | −0,0143 [−0,0352; +0,0064] | +0,0192 [−0,0299; +0,0675] |
| B2-nolabel − B1 | devign | −0,0167 [−0,0298; −0,0033] | −0,0066 [−0,0183; +0,0052] | −0,0270 [−0,0587; +0,0058] |
| B2-nolabel − B1 | reveal | −0,0020 [−0,0111; +0,0077] | −0,0120 [−0,0288; +0,0049] | +0,0312 [−0,0130; +0,0755] |
| B2-labelonly − B1 | devign | +0,0109 [+0,0028; +0,0185] | +0,0128 [+0,0050; +0,0204] | +0,0061 [−0,0235; +0,0366] |
| B2-labelonly − B1 | reveal | +0,0070 [+0,0008; +0,0138] | +0,0165 [+0,0041; +0,0294] | +0,0676 [+0,0251; +0,1085] |
| B2-labelonly − B2 | devign | +0,0276 [+0,0078; +0,0466] | +0,0158 [−0,0024; +0,0345] | +0,0251 [−0,0229; +0,0738] |
| B2-labelonly − B2 | reveal | +0,0087 [−0,0051; +0,0231] | +0,0344 [+0,0103; +0,0588] | +0,0554 [+0,0209; +0,0911] |
| B1 − B0 | devign | −0,0130 [−0,0277; +0,0023] | −0,0070 [−0,0197; +0,0057] | −0,0134 [−0,0459; +0,0183] |
| B1 − B0 | reveal | −0,0021 [−0,0121; +0,0059] | +0,0101 [−0,0092; +0,0287] | −0,0351 [−0,0743; +0,0014] |
| B1 − B1-shuf (seed 42) | devign | −0,0056 [−0,0223; +0,0114] | −0,0096 [−0,0233; +0,0041] | −0,0060 [−0,0426; +0,0322] |
| B1 − B1-shuf (seed 42) | reveal | +0,0000 [−0,0122; +0,0141] | +0,0064 [−0,0161; +0,0296] | +0,0145 [−0,0250; +0,0559] |
| B1-full − B1 | devign | −0,0044 [−0,0115; +0,0028] | −0,0024 [−0,0087; +0,0039] | −0,0092 [−0,0329; +0,0146] |
| B1-full − B1 | reveal | −0,0011 [−0,0065; +0,0041] | −0,0059 [−0,0146; +0,0033] | +0,0326 [−0,0109; +0,0772] |
| B2 − B1 | devign | −0,0167 [−0,0328; −0,0006] | −0,0030 [−0,0186; +0,0122] | −0,0191 [−0,0605; +0,0227] |
| B2 − B1 | reveal | −0,0018 [−0,0139; +0,0103] | −0,0179 [−0,0400; +0,0041] | +0,0121 [−0,0339; +0,0568] |

Tỷ lệ dự đoán đổi so với B2 tại ngưỡng B2 đã khóa:

| Dataset | Ngưỡng B2 | B2-flip đổi dự đoán | B2-rep đổi dự đoán | Δ tỷ lệ đổi (điểm phần trăm) [CI 95%] |
|---|---|---|---|---|
| devign | 0,70 | 554 (20,28%) | 0 (0,00%) | +20,28 [+18,75; +21,76] |
| reveal | 0,12 | 243 (10,69%) | 0 (0,00%) | +10,69 [+9,15; +12,25] |

### 3. Benchmark của LAVE và PQVE

- **File:** [evaluating/results/pen1/benchmark.json](evaluating/results/pen1/benchmark.json) (LAVE, PQVE, B2, B0, SUP-LR; Phần IV) và [PQVE/output/test/test_metrics.json](PQVE/output/test/test_metrics.json) (PQVE; Phần III, Mục 3).
- **Test split;** MCC của mỗi mô hình ở ngưỡng riêng của nó: LAVE và PQVE theo ngưỡng cực đại MCC trên OOF validation của chính mô hình; B2 và B0 theo [thresholds.json](GRACE/benchmarking/thresholds.json).

| Mô hình | Devign AP | Devign AUROC | Devign MCC | ReVeal AP | ReVeal AUROC | ReVeal MCC |
|---|---|---|---|---|---|---|
| LAVE (P_post) | 0,6998 | 0,7353 | 0,3425 | 0,4664 | 0,8107 | 0,4068 |
| PQVE (P_pre) | 0,6849 | 0,7123 | 0,2813 | 0,3369 | 0,7839 | 0,3368 |
| B2 | 0,4856 | 0,5305 | 0,0597 | 0,1221 | 0,5662 | 0,0645 |
| B0 | 0,5153 | 0,5405 | 0,0922 | 0,1260 | 0,5740 | 0,0874 |
| SUP-LR | 0,6332 | 0,6563 | 0,2022 | 0,2679 | 0,7433 | 0,2396 |

### 4. So sánh theo cặp và đóng góp của từng thành phần LAVE

- **File:** [evaluating/results/pen1/benchmark.json](evaluating/results/pen1/benchmark.json) (tất cả phép so sánh), kết quả từng phép so sánh trong [model_comparison/](evaluating/results/pen1/model_comparison) và [ablation_rq2_rq4/](evaluating/results/pen1/ablation_rq2_rq4), bảng tổng hợp ở `summary.md` cùng thư mục.
- **Δ = M(A) − M(B)** trên test split, CI 95% bootstrap ghép cặp theo nhóm (5.000 lượt, seed 20261117), MCC của mỗi mô hình ở ngưỡng riêng của nó.

#### 4.1. So sánh theo cặp giữa LAVE, PQVE, B2, B0 và SUP-LR

SUP-LR: hồi quy logistic trên embedding CodeT5 đóng băng (cột đầu trong 8 cột SUP của LAVE, fit trên donor bank), ngưỡng chọn trên validation.

| So sánh (A − B) | Dataset | ΔAP [CI 95%] | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|
| LAVE − PQVE | devign | +0,0149 [−0,0027; +0,0327] | +0,0230 [+0,0099; +0,0367] | +0,0613 [+0,0275; +0,0941] |
| LAVE − PQVE | reveal | +0,1295 [+0,0833; +0,1713] | +0,0267 [+0,0066; +0,0467] | +0,0701 [+0,0227; +0,1174] |
| LAVE − B2 | devign | +0,2142 [+0,1747; +0,2530] | +0,2048 [+0,1678; +0,2437] | +0,2828 [+0,2190; +0,3484] |
| LAVE − B2 | reveal | +0,3443 [+0,2726; +0,4119] | +0,2445 [+0,1903; +0,2989] | +0,3423 [+0,2640; +0,4214] |
| LAVE − B0 | devign | +0,1845 [+0,1446; +0,2237] | +0,1948 [+0,1585; +0,2317] | +0,2504 [+0,1889; +0,3114] |
| LAVE − B0 | reveal | +0,3405 [+0,2672; +0,4089] | +0,2366 [+0,1798; +0,2914] | +0,3194 [+0,2339; +0,4024] |
| PQVE − B2 | devign | +0,1994 [+0,1588; +0,2391] | +0,1818 [+0,1423; +0,2232] | +0,2215 [+0,1580; +0,2878] |
| PQVE − B2 | reveal | +0,2148 [+0,1580; +0,2764] | +0,2178 [+0,1645; +0,2700] | +0,2723 [+0,2034; +0,3433] |
| PQVE − B0 | devign | +0,1696 [+0,1313; +0,2076] | +0,1718 [+0,1347; +0,2096] | +0,1891 [+0,1305; +0,2493] |
| PQVE − B0 | reveal | +0,2110 [+0,1535; +0,2707] | +0,2099 [+0,1551; +0,2636] | +0,2493 [+0,1760; +0,3228] |
| B2 − B0 | devign | −0,0297 [−0,0489; −0,0101] | −0,0100 [−0,0280; +0,0078] | −0,0325 [−0,0750; +0,0106] |
| B2 − B0 | reveal | −0,0039 [−0,0188; +0,0089] | −0,0079 [−0,0357; +0,0183] | −0,0229 [−0,0630; +0,0153] |
| SUP-LR − B2 | devign | +0,1476 [+0,1088; +0,1857] | +0,1258 [+0,0867; +0,1672] | +0,1425 [+0,0787; +0,2102] |
| SUP-LR − B2 | reveal | +0,1458 [+0,0925; +0,2080] | +0,1771 [+0,1220; +0,2317] | +0,1752 [+0,1077; +0,2414] |
| LAVE − SUP-LR | devign | +0,0666 [+0,0429; +0,0905] | +0,0790 [+0,0594; +0,0990] | +0,1403 [+0,0983; +0,1811] |
| LAVE − SUP-LR | reveal | +0,1986 [+0,1361; +0,2560] | +0,0674 [+0,0411; +0,0938] | +0,1672 [+0,1064; +0,2259] |

SUP-LR − B2 trên Devign, tách theo commit ([evaluating/model_comparison/sup_lr_vs_b2_by_commit.py](evaluating/model_comparison/sup_lr_vs_b2_by_commit.py), kết quả ở [evaluating/results/pen1/model_comparison/sup_lr_vs_b2_by_commit.json](evaluating/results/pen1/model_comparison/sup_lr_vs_b2_by_commit.json)). Split chính thức của Devign chia ngẫu nhiên theo hàm, nên 1.777/2.732 hàm test (65,0%) có commit cũng nằm trong train. ReVeal không có `commit_id` trong manifest freeze nên không kiểm tra được.

| Nhóm hàm test | n (commit) | AUROC SUP-LR / B2 | ΔAP [CI 95%] | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|---|
| Commit đã có trong train | 1.777 (1.135) | 0,6841 / 0,5128 | +0,1810 [+0,1282; +0,2297] | +0,1713 [+0,1185; +0,2255] | +0,2019 [+0,1193; +0,2881] |
| Commit chưa có trong train | 955 (933) | 0,5880 / 0,5453 | +0,0862 [+0,0408; +0,1287] | +0,0427 [−0,0037; +0,0899] | +0,0080 [−0,0748; +0,0899] |

#### 4.2. Đóng góp của từng thành phần LAVE (bỏ từng thành phần, và so với PQVE)

| So sánh (A − B) | Dataset | ΔAP [CI 95%] | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|
| LAVE − LAVE bỏ B2-flip và tín hiệu B2 − B2-flip | devign | +0,0001 [−0,0090; +0,0092] | +0,0039 [−0,0030; +0,0107] | +0,0308 [−0,0056; +0,0652] |
| LAVE − LAVE bỏ B2-flip và tín hiệu B2 − B2-flip | reveal | +0,0680 [+0,0390; +0,0959] | +0,0156 [+0,0040; +0,0271] | +0,0434 [+0,0032; +0,0829] |
| LAVE − LAVE bỏ B2-nolabel và tín hiệu B2 − B2-nolabel | devign | −0,0037 [−0,0093; +0,0010] | −0,0022 [−0,0051; +0,0008] | +0,0040 [−0,0110; +0,0187] |
| LAVE − LAVE bỏ B2-nolabel và tín hiệu B2 − B2-nolabel | reveal | +0,0078 [−0,0106; +0,0226] | −0,0008 [−0,0094; +0,0071] | +0,0035 [−0,0291; +0,0333] |
| LAVE − LAVE bỏ trung bình B2-rand | devign | −0,0001 [−0,0006; +0,0004] | +0,0000 [−0,0004; +0,0004] | −0,0060 [−0,0165; +0,0043] |
| LAVE − LAVE bỏ trung bình B2-rand | reveal | +0,0000 [−0,0007; +0,0007] | +0,0000 [−0,0006; +0,0006] | +0,0123 [+0,0003; +0,0234] |
| LAVE − LAVE thay B2 bằng B2_nocpg | devign | +0,0028 [−0,0083; +0,0139] | +0,0059 [−0,0014; +0,0131] | +0,0071 [−0,0185; +0,0321] |
| LAVE − LAVE thay B2 bằng B2_nocpg | reveal | +0,0445 [+0,0049; +0,0801] | +0,0142 [+0,0013; +0,0276] | +0,0366 [+0,0040; +0,0710] |
| LAVE − PQVE | devign | +0,0149 [−0,0027; +0,0327] | +0,0230 [+0,0099; +0,0367] | +0,0613 [+0,0275; +0,0941] |
| LAVE − PQVE | reveal | +0,1295 [+0,0833; +0,1713] | +0,0267 [+0,0066; +0,0467] | +0,0701 [+0,0227; +0,1174] |

## VI. Đối chứng LAVE bỏ ma trận tích tương tác

LAVE 47 cột (34 SRC-34 + 10 điểm LLM + 3 tín hiệu prompt, không có 102 tích tương tác), giữ nguyên ID, fold CV, lưới C, quy tắc chọn C và ngưỡng đánh giá. Mã trong [LAVE_Ablations/](LAVE_Ablations/README.md), tách khỏi `LAVE/`. Môi trường như Phần II.

- **Input:**
  - `LAVE/output/matrices` (Phần II, Mục 1) và `LAVE/output/test` (Phần II, Mục 3).
  - `PQVE/output/test` và `PQVE/output/model/pqve_weights.npz` (Phần III).
  - `inputs.parquet`.
- **Câu lệnh:**

  ```bash
  bash LAVE_Ablations/run_all.sh pen1
  ```

- **Output:**
  - `LAVE_Ablations/output/pen1/ABL_no_interaction_products/`: `frozen_predictions.csv`, `score_lock.json`.
  - `LAVE_Ablations/results/pen1/`: `lave_vs_no_interactions.json`, `no_interactions_vs_pqve.json` và `benchmark.json`.

### Kết quả

- **File:** [LAVE_Ablations/results/pen1/benchmark.json](LAVE_Ablations/results/pen1/benchmark.json).
- **Test split;** MCC của mỗi mô hình ở ngưỡng riêng của nó (cực đại MCC trên OOF validation). Δ = M(A) − M(B), CI 95% bootstrap ghép cặp theo nhóm (5.000 lượt, seed 20261117).

| Mô hình | Devign AP | Devign AUROC | Devign MCC | ReVeal AP | ReVeal AUROC | ReVeal MCC |
|---|---|---|---|---|---|---|
| LAVE (149 cột) | 0,6998 | 0,7353 | 0,3425 | 0,4664 | 0,8107 | 0,4068 |
| LAVE bỏ 102 tích (47 cột) | 0,7036 | 0,7270 | 0,3289 | 0,3870 | 0,7936 | 0,3642 |
| PQVE (34 cột) | 0,6849 | 0,7123 | 0,2813 | 0,3369 | 0,7839 | 0,3368 |

| So sánh (A − B) | Dataset | ΔAP [CI 95%] | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|
| LAVE (149 cột) − LAVE bỏ 102 tích (47 cột) | devign | −0,0038 [−0,0192; +0,0117] | +0,0083 [−0,0022; +0,0186] | +0,0136 [−0,0163; +0,0428] |
| LAVE (149 cột) − LAVE bỏ 102 tích (47 cột) | reveal | +0,0794 [+0,0390; +0,1142] | +0,0171 [−0,0034; +0,0375] | +0,0426 [−0,0008; +0,0867] |
| LAVE bỏ 102 tích (47 cột) − PQVE | devign | +0,0187 [+0,0086; +0,0287] | +0,0147 [+0,0062; +0,0230] | +0,0477 [+0,0203; +0,0741] |
| LAVE bỏ 102 tích (47 cột) − PQVE | reveal | +0,0501 [+0,0324; +0,0692] | +0,0097 [−0,0018; +0,0214] | +0,0274 [−0,0061; +0,0603] |

## VII. Manifest của lượt chạy

Danh sách tệp (SHA-256, kích thước) mà các bảng ở Phần V, VI, VIII dựa vào, kèm commit git, phiên bản Python và thư viện.

- **Câu lệnh:**

  ```bash
  python manifest/build_manifest.py            # ghi manifest/manifest.json
  python manifest/build_manifest.py --verify   # băm lại và báo tệp thiếu hoặc đổi
  ```

- **Output:** [manifest/manifest.json](manifest/manifest.json): `git`, `environment`, `tracked_files` (mọi tệp git theo dõi), `inputs`, `benchmark`, `lave`, `pqve`, `evaluation`.

## VIII. Mốc có giám sát, PQVE-B2 và routing

Hướng dẫn chạy và kết quả: [Complementarity/README.md](Complementarity/README.md).

## IX. Phân tích phụ về SUP-LR

Các script trong [LAVE_vs_SUP/](LAVE_vs_SUP/) chỉ đọc điểm đã khóa, không huấn luyện lại mô hình. Chạy trong WSL từ thư mục gốc repo, sau Phần II–IV và Phần VIII (cần các mốc SUP của `Complementarity/`):

```bash
source ~/venv-lave/bin/activate
python LAVE_vs_SUP/lave_vs_sup.py            # LAVE − SUP-LR và LAVE − SUP-MLP, bootstrap như Phần IV
python LAVE_vs_SUP/why_sup_beats_b2.py       # chẩn đoán vì sao SUP-LR hơn B2 trên test
python LAVE_vs_SUP/embedding_geometry.py     # vector CodeT5 có gom các hàm cùng commit của Devign hay không
python LAVE_vs_SUP/reveal_source_check.py    # phân tích tương ứng trên ReVeal theo source_id
```

- **Output:** [LAVE_vs_SUP/results/lave_vs_sup.json](LAVE_vs_SUP/results/lave_vs_sup.json), [summary.md](LAVE_vs_SUP/results/summary.md) và [why_sup_beats_b2.json](LAVE_vs_SUP/results/why_sup_beats_b2.json). Hai script cuối chỉ in kết quả ra màn hình.
- Số liệu SUP-LR − B2 và phần tách theo commit ở Mục "Các kết quả chẩn đoán khác" của Chương 3 lấy từ `evaluating/model_comparison/sup_lr_vs_b2.py` và `sup_lr_vs_b2_by_commit.py` (Phần V, mục 4.1), không từ thư mục này.

## Tham chiếu và giấy phép

- **Phương pháp đối chứng GRACE:** G. Lu, X. Ju, X. Chen, W. Pei và Z. Cai, "GRACE: Empowering LLM-based software vulnerability detection with graph structure and in-context learning", *Journal of Systems and Software*, tập 212, 112031, 2024. Mã nguồn và dữ liệu công bố của tác giả: [github.com/P-E-Vul/GRACE](https://github.com/P-E-Vul/GRACE). Phần tái lập trong `GRACE/` dựa trên mô tả của bài báo và mã nguồn này, chạy lại trên Qwen3-Coder thay cho mô hình gốc.
- **Mô hình và dữ liệu:** [Qwen/Qwen3-Coder-30B-A3B-Instruct](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct) (bản GGUF [ggml-org/Qwen3-Coder-30B-A3B-Instruct-GGUF](https://huggingface.co/ggml-org/Qwen3-Coder-30B-A3B-Instruct-GGUF)), bộ dữ liệu [Devign](https://huggingface.co/datasets/DetectVul/devign) và [ReVeal](https://huggingface.co/datasets/claudios/ReVeal). Mỗi thành phần tuân theo giấy phép của nhà phát hành.
- **Danh mục tài liệu tham khảo đầy đủ:** [REPORT-LATEX/references.bib](REPORT-LATEX/references.bib).
- **Giấy phép mã nguồn của khóa luận:** repository hiện chưa có tệp `LICENSE`. Cần bổ sung tệp này để xác định điều kiện sử dụng lại mã nguồn. Cho tới khi có tệp `LICENSE`, mọi quyền đối với mã nguồn thuộc về tác giả.
