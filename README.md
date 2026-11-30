# I. GRACE gốc (B2): hướng dẫn tái tạo pipeline

README này ghi từng bước để tái tạo các đầu vào GRACE B2 từ dataset gốc. Mọi lệnh chạy trong WSL (Ubuntu 24.04), từ thư mục gốc của repo (`/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project`); phần Joern cũng chạy trong WSL. Đường dẫn output bên dưới đều nằm trong repo tại `GRACE/output/`.

## Môi trường chạy

- Python 3.11, Linux x86_64 cho pipeline đầy đủ; Joern cần Java và không chạy trực tiếp trên Windows.
- Cài các thư viện đã khóa phiên bản: `python -m pip install -r GRACE/shared/environment/requirements.txt`.
- Với Joern, cài Joern tại `.tools/joern` trong repo và để biến `JOERN_HOME` trỏ tới đó khi chạy ở WSL.

## Bước 1 — Tải dataset và chuẩn hóa ID

- **Các file script cần thiết:** [download_contract_data.py](GRACE/shared/download_contract_data.py), [evaluation_contract.yaml](GRACE/shared/evaluation_contract.yaml).

- **Câu lệnh chạy** (từ repo root):

  ```bash
  python GRACE/shared/download_contract_data.py --dataset devign --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/devign/raw
  python GRACE/shared/download_contract_data.py --dataset reveal --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/reveal/raw
  ```

- **Output sinh ra:** `GRACE/output/local_full/{devign,reveal}/raw/`, mỗi dataset có `train.jsonl`, `validation.jsonl`, `test.jsonl` và `data_manifest.json`. ID được chuẩn hóa theo `devign:<split>:<source_id>` hoặc `reveal:<split>:<row_index>`.

- **Output đã chạy sẵn:** dataset sáu split nằm trong bundle Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5). Tải đủ [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) và [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view); bundle chứa thêm donor bank và CodeT5 cache ở Bước 2/4.

## Bước 2 — Làm sạch và chốt donor bank

- **Các file script cần thiết:** [freeze_research_data.py](GRACE/freeze_research_data.py). Script dùng raw dataset ở Bước 1 và CPG train ở Bước 3.

- **Câu lệnh chạy:** sau khi đã có CPG train của cả Devign và ReVeal từ Bước 3, chạy từ repo root:

  ```bash
  python GRACE/freeze_research_data.py
  ```

- **Output sinh ra:** `GRACE/output/research_freeze_20261101/{devign,reveal}/` gồm donor bank, dữ liệu từng split, manifest, thống kê và cờ near-duplicate; `GRACE/output/research_freeze_20261101/freeze_manifest.json` ghi hash script và artifact. Devign giữ **21.691/21.854** donor; ReVeal giữ **17.636/18.187** donor. Near-duplicate token 3-gram Jaccard ≥ 0,9 được đánh dấu để audit, không tự động loại khỏi evaluation.

- **Output đã chạy sẵn:** donor bank đã chốt và freeze evidence nằm trong bundle Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5), tải bằng các [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) và [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view).

> **Thứ tự phụ thuộc:** dù được trình bày là Bước 2 theo vai trò của nó, script freeze cần `cpg/train.jsonl`; thứ tự thực thi thực tế là Bước 1 → tạo CPG train ở Bước 3 → quay lại chạy lệnh Bước 2 → hoàn thành các split CPG còn lại nếu chưa chạy.

## Bước 3 — Trích xuất CPG bằng Joern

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

## Bước 4 — Tạo vector CodeT5

- **Các file script cần thiết:** [prepare_embedding_cache.py](GRACE/shared/prepare_embedding_cache.py), [embedding_engine.py](GRACE/shared/embedding_engine.py). Model `Salesforce/codet5-base` được pin ở revision `02cd2d31bb7c6d0e4d91156167b2de044989c733`; vector float32, 768 chiều, masked-mean pooling, max length 512.

- **Câu lệnh chạy** (từ repo root):

  ```bash
  python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/devign/raw --out GRACE/output/local_full/devign/embedding_cache --batch-size 64
  python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/reveal/raw --out GRACE/output/local_full/reveal/embedding_cache --batch-size 64
  ```

- **Output sinh ra:** `GRACE/output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/`, mỗi split có `vectors.npy` và `manifest.json` ghi thứ tự ID cùng code SHA-256. Cache có sẵn còn kèm `import_provenance.json`.

- **Output đã chạy sẵn:** sáu cache CodeT5 đã đóng gói trong bundle Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5), tải bằng [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) và [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view). Bản helper Kaggle riêng cho Devign validation/test ([script](GRACE/shared/embeddings/prepare_embedding_cache_devign_kaggle.py)) được xác minh với package manifest, cần Linux/GPU.

## Bước 5: Chạy các arm chẩn đoán GRACE
### 5.0 Chuẩn bị và kiểm tra đầu vào dùng chung

Chạy bước này một lần trước khi dựng bundle cho bất kỳ arm nào. Các dữ liệu lớn nằm ngoài Git; chỉ tải chúng vào các thư mục `GRACE/output/` và `GRACE/data/` đã bị loại khỏi commit. Không đưa nhãn validation/test vào Kaggle bundle.

#### A. Khôi phục đầu ra đã đóng gói trên Google Drive (nếu không chạy lại bước 1–4)

- **Dataset, donor bank đã chốt và cache CodeT5:** tải đủ ba part và manifest SHA-256 trong mục Bước 1/2/4 ở trên vào cùng một thư mục local. Đọc trường `archive_name` trong file `*.parts.json`, rồi ghép và kiểm tra từng part cùng SHA-256 archive bằng script trong repo:

  ```bash
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir GRACE/output/downloads/vector_embedding
  ```

- **CPG sáu split:** làm tương tự trong `GRACE/output/downloads/cpg`, tải đủ sáu part và file `*.parts.json` từ các link ở Bước 3, rồi chạy:

  ```bash
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir GRACE/output/downloads/cpg
  ```

- Mỗi lệnh chỉ thành công khi đủ part, size/hash từng part và size/hash archive khớp manifest. Giải nén archive sau khi kiểm tra; xem trước danh sách file trong ZIP để đặt đúng cây thư mục chuẩn ghi ở phần **Output sinh ra** của Bước 1–4, không giải nén mù vào một đường dẫn tùy ý. Sau đó xác nhận các manifest nội bộ và ID/code hash trước khi dùng. Nếu chọn chạy lại từ dữ liệu nguồn, bỏ qua tải bundle Drive và làm đúng thứ tự phụ thuộc đã ghi ở Bước 1–4.

#### B. Chốt cây dữ liệu local

Trước khi dựng arm, cần có đủ các đầu vào sau dưới `GRACE/`:

| Đầu vào | Vị trí chuẩn | Nguồn tạo |
|---|---|---|
| Dataset raw sáu split | `output/local_full/{devign,reveal}/raw/` | Bước 1 |
| Freeze gồm donor bank, manifest và raw split | `output/research_freeze_20261101/{devign,reveal}/` và `freeze_manifest.json` | Bước 2, sau khi có CPG train ở Bước 3 |
| CPG sáu split | `output/local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/` | Bước 3 |
| CodeT5 embeddings | `output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/` | Bước 4 |
| B2 specs/prompt cache của từng split | `output/b2_frozen_donor/{devign,reveal}/{validation,test}/` | Notebook B2 chạy retrieval một lượt từ donor bank trong freeze |

Notebook arm sẽ kiểm tra census, ID, hash prompt và các manifest; thiếu hoặc sai một đầu vào thì phải dừng và khôi phục đúng artefact trước khi chạy tiếp. Đầu vào đặc thù của B3 (specs CPG và pool contrastive đã duyệt) được hướng dẫn riêng trong [README B3](GRACE/B3s/B3/README.md#quy-trinh-tao-pool-cac-contrastive-demo), không thuộc bước chuẩn bị dùng chung.

#### C. Quy trình chuẩn cho B2 và các arm phụ thuộc B2

Notebook B2 chạy retrieval **một lượt duy nhất**, trực tiếp từ `output/research_freeze_20261101/<dataset>/donors.jsonl`, CPG của split và embedding CodeT5 đã cache. Output của lượt chạy đó được đặt tại `output/b2_frozen_donor/<dataset>/<split>/`; manifest phải ghi SHA-256 donor trùng `freeze_manifest.json`. Không inference bằng donor bank chưa chốt, không chạy lại riêng các hàng có demo bị loại, và không dùng `b2_reconciled` làm đầu vào hay bước chuẩn trong quy trình tái tạo.

Các arm cần B2 dùng lại specs/prompt vừa tạo. Trước khi dựng bundle, code kiểm tra hash donor nguồn và bảo đảm mọi demo ID thuộc donor bank đã freeze; cache cũ sai bank sẽ bị từ chối và phải tạo lại **toàn bộ split** bằng cùng một lượt retrieval với donor đã chốt. Bản sửa 66 prompt từng dùng để cứu kết quả chạy thực tế là thao tác khắc phục lịch sử, không phải thuật toán tái tạo.

Lượt kiểm tra trước đó trên Devign validation tạo đủ 2.732 specs nhưng có một lựa chọn khác với reference lịch sử (`devign:validation:20098`: `devign:train:5316` so với `devign:train:23915`). Đây là sai khác cần ghi nhận khi đối chiếu lịch sử; không giải quyết bằng cách trộn prompt đã rerun vào cache. Cần kiểm tra nguồn retrieval/tie-breaking và so hash toàn bộ split trước khi tuyên bố tái tạo prompt lịch sử chính xác. Dù vậy, đầu vào của mọi lượt tái tạo mới phải ngay từ đầu là donor bank đã chốt.

#### D. Kiểm tra trước khi dựng bundle

1. Xác nhận `freeze_manifest.json` khớp các file freeze và donor bank của cả hai dataset.
2. Xác nhận mỗi split có đúng census: Devign validation/test 2.732; ReVeal validation 2.273, test 2.274.
3. Với B2, xác nhận mỗi prompt-set khớp hash tham chiếu sau khi donor bank đã chốt; kỳ vọng tổng 10.011 prompt trên bốn dataset/split.
4. Với arm B3, làm checklist specs/pool riêng trong [README B3](GRACE/B3s/B3/README.md#quy-trinh-tao-pool-cac-contrastive-demo).
5. Mở notebook `01_build_bundles.ipynb` của arm. Nếu các kiểm tra ở trên chưa đạt, dừng ở đây; đừng đẩy bundle thiếu/không khớp lên Kaggle.

### Quy trình chung

Mỗi arm chạy theo cùng thứ tự: dựng bundle riêng của arm → chạy inference trên validation → khóa ngưỡng ở local → dựng bundle test mang ngưỡng đã khóa → chạy inference test. Không dùng bundle của arm khác thay thế. Các hướng dẫn riêng ở những mục arm bên dưới ghi đúng cấu hình, lệnh Kaggle và output của từng arm.

#### 5.1 Chuẩn bị model dùng trong inference

- **File cần dùng:** [notebook tải model](GRACE/shared/kaggle_model_setup/qwen3coder30b-prepare-notebook.ipynb); [bản notebook trên Kaggle](https://www.kaggle.com/code/quangdung1111/qwen3coder30b-prepare-notebook).
- **Cách chạy:** mở notebook Kaggle, bật Internet, chạy các cell rồi lưu version để xuất model thành Notebook Output. Khi chạy kernel của từng arm, thêm output đó làm input.
- **Output sinh ra:** notebook tải file `/kaggle/working/qwen_gguf/Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf`; sau khi lưu version, file được mount trong `/kaggle/input/` của kernel inference.
- **Output đã có:** [Notebook Output trên Kaggle](https://www.kaggle.com/code/quangdung1111/qwen3coder30b-prepare-notebook). Nguồn là `ggml-org/Qwen3-Coder-30B-A3B-Instruct-GGUF`, revision `0ca51122012fe4a20dc82988ee58780b008ce4e3`. SHA-256 kỳ vọng: `f6050b4da22869aa3fb9d94bb3314e9fc5a027d4741c1f97761c387d6b2b2335`.

#### 5.2 Dựng bundle riêng của arm và split

- **File cần dùng:** [notebook dựng bundle B2](GRACE/B2s/B2/notebooks/01_build_bundles.ipynb) làm ví dụ; mỗi arm có notebook cùng tên trong thư mục `notebooks/` của arm đó. Các kiểm tra cấu hình chung nằm trong [arms.yaml](GRACE/shared/diagnostic_kit/configs/arms.yaml) và [protocol.yaml](GRACE/shared/diagnostic_kit/configs/protocol.yaml). Xem README của arm để biết input freeze, donor/spec/prompt cache và giá trị cần điền.
- **Cách chạy:** từ thư mục gốc repo, mở notebook `01_build_bundles.ipynb`, chọn `SPLIT = 'validation'` hoặc `SPLIT = 'test'`, điền các nguồn input theo README của arm rồi chạy hết cell. Với test, chỉ dựng bundle sau khi threshold lock của dataset/arm/seed đã được tạo. B2 minh họa quy trình trong [README B2](GRACE/B2s/B2/README.md).
- **Output sinh ra:** notebook tạo `dataset/` (ZIP bundle và metadata) cùng `kernel/` (notebook Kaggle đã được stage) trong `GRACE/output/kaggle/<arm>/<split>/`. Bundle gồm raw prompt, manifest, runtime lock và script inference. Specs và nhãn đích được giữ local.
- **Output đã có:** link dataset có sẵn, nếu có, được ghi trong README riêng của arm. Ví dụ input B2: [grace-b2-four-split-inputs-zip trên Kaggle](https://www.kaggle.com/datasets/quangdung1111/grace-b2-four-split-inputs-zip). Không có một bundle dùng chung cho mọi arm.

#### 5.3 Chạy validation và khóa ngưỡng

- **File cần dùng:** notebook [02_validation.ipynb của B2](GRACE/B2s/B2/notebooks/02_validation.ipynb) làm ví dụ; dùng notebook `02_validation.ipynb` trong thư mục arm tương ứng. Dùng script [03_lock_thresholds.py của B2](GRACE/B2s/B2/notebooks/03_lock_thresholds.py) để xem mẫu thao tác; mỗi arm có script khóa ngưỡng riêng. Quy tắc được mô tả trong [protocol.yaml](GRACE/shared/diagnostic_kit/configs/protocol.yaml), ngưỡng kế thừa của các arm được khai báo trong [arms.yaml](GRACE/shared/diagnostic_kit/configs/arms.yaml).
- **Cách chạy:** push kernel validation và input bundle theo đúng lệnh trong README arm; chạy đủ toàn bộ official validation. Tải Kaggle output về `GRACE/output/kaggle/<arm>/validation/`, sau đó chạy script khóa ngưỡng của arm từ root repo. Chọn `tau` theo MCC trên lưới 0,01–0,99, hòa thì ưu tiên ngưỡng gần 0,50; arm khai báo kế thừa phải dùng threshold của arm gốc. Không dựng/chạy test trước khi khóa thành công.
- **Output sinh ra:** Kaggle ghi `output/seed_<seed>/<dataset>/validation/records.jsonl`, `run_manifest.json` và `status.json`; script local cập nhật [thresholds.json](GRACE/thresholds.json) và tạo receipt/metadata phục vụ dựng test. Thư mục tải output và lệnh Kaggle cụ thể được ghi trong README mỗi arm.
- **Output đã có:** validation records và threshold phụ thuộc arm, dataset, seed và run; link output đã chạy sẵn đặt trong README của arm tương ứng. Chỉ nhận records đầy đủ census và manifest khớp identity của run.

#### 5.4 Dựng bundle và chạy test bằng threshold đã khóa

- **File cần dùng:** cùng notebook `01_build_bundles.ipynb` để dựng test bundle và `04_test.ipynb` để chạy test. Ví dụ B2: [notebook test](GRACE/B2s/B2/notebooks/04_test.ipynb); xem [README B2](GRACE/B2s/B2/README.md) và README của arm cần chạy.
- **Cách chạy:** sau khi validation được khóa, đổi `SPLIT = 'test'` trong notebook dựng bundle, chạy lại, push kernel test và input bundle theo lệnh trong README arm. Dự đoán khóa là `pred_locked = 1` khi `s >= tau`; không chọn hoặc điều chỉnh ngưỡng theo nhãn hay metric test.
- **Output sinh ra:** tải output Kaggle về `GRACE/output/kaggle/<arm>/test/`; cần `status.json` báo `complete`, records đầy đủ dưới `output/seed_<seed>/<dataset>/test/records.jsonl` và `run_manifest.json`. Tính metric local bằng cách ghép records theo ID với nhãn test đã freeze.
- **Output đã có:** output test có sẵn, nếu có, và thông tin exposure lịch sử nằm trong README/protocol của arm. Protocol cảnh báo một số test đã được chạy hoặc xem metric trong giai đoạn thăm dò; cần giữ rõ run identity khi báo cáo.

#### 5.5 Tính điểm benchmark của các arm đã chạy

- **File cần dùng:** [notebook benchmark 14 arm](GRACE/benchmarking/benchmark_grace_arms.ipynb); [threshold registry](GRACE/benchmarking/thresholds.json); [khóa dependencies](ext20-reproduction/requirements-lock.txt); bảng nhãn frozen [`inputs.parquet`](ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet). `inputs.parquet` có nhãn test nên được giữ local, không publish. Raw records mặc định đọc từ [GRACE/history](GRACE/history/). Notebook benchmark 14 arm; B1-H2 không nằm trong vector LAVE.
- **Cách chạy:** chạy từ thư mục gốc repo. Cài dependencies nếu môi trường chưa có, mở notebook, rồi chọn **Run All** để chạy cell thiết lập, 14 cell arm và cell cuối theo đúng thứ tự:

  ```bash
  python -m pip install -r ext20-reproduction/requirements-lock.txt
  python -m pip install jupyterlab
  jupyter lab GRACE/benchmarking/benchmark_grace_arms.ipynb
  ```

  Mặc định `DATA_SOURCE = "history"`. Nếu dùng inference mới, đặt records theo `GRACE/benchmarking/output/{dataset}/{split}/{arm}/{seed}/records.jsonl` rồi đổi thành `DATA_SOURCE = "output"`. Notebook kiểm tra ID/nhãn và hash threshold registry; dùng đúng ngưỡng đã khóa khi có entry, bao gồm B2-flip/B2-rep kế thừa B2. B3-family không có lock trong registry thì ghi rõ ngưỡng suy ra từ validation. Không chọn ngưỡng từ test.
- **Output sinh ra:** `GRACE/benchmarking/output/benchmark_results.json`, một JSON gồm metric theo arm/dataset/split/seed và điểm theo ID cho Ext20. Metric gồm AP, AUROC, MCC, balanced accuracy, precision, recall, F1, Brier, NLL và confusion counts. Notebook không tính CI bootstrap, McNemar hoặc Holm.
- **Output đã có:** [benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json) có 14 arm/68 nhóm. Các dòng prediction test trong JSON đã bỏ nhãn theo ID; metric tổng hợp được tính bằng nhãn frozen giữ local. Nếu artifact không có trong checkout, chạy lại notebook sau khi đặt `inputs.parquet` ở đường dẫn trên. [Threshold registry](GRACE/benchmarking/thresholds.json) được đóng gói cùng notebook.

### Thứ tự chạy của các arm

Chạy theo thứ tự dưới đây. Mỗi arm vẫn có đủ bốn bước riêng: dựng bundle → validation → khóa ngưỡng → test.

1. **B2 trước, rồi các arm biến thể của B2.** Tạo prompt cache bằng retrieval trực tiếp từ donor bank đã freeze, rồi chạy validation, khóa ngưỡng B2 và test. B2 không phụ thuộc prediction hay output inference của arm khác. B2-nolabel, B2-labelonly, B2-rand, B2-flip và B2-rep dùng prompt/spec B2 làm đầu vào; B2-rand còn lấy donor ngẫu nhiên từ cùng donor bank freeze. B2-flip và B2-rep kế thừa ngưỡng B2 nên chỉ dựng bundle test sau khi ngưỡng B2 đã khóa.
2. **B0.** Độc lập với prediction/cache inference của các arm khác; chỉ cần dataset đã freeze. Có thể chạy sau B2 như thứ tự đề xuất.
3. **B1, rồi B1-full và B1-shuf.** Các arm B1 lấy query spec/CPG từ cache B2 nhưng không dùng prediction B2. B1-shuf còn cần prompt B1 và donor bank freeze để lấy graph thay thế; chạy B1 trước B1-shuf.
4. **B3, rồi B3-nodiff, B3-swap và B3-flip.** Nhóm này không phụ thuộc output inference B0/B1/B2; cần query specs CPG và pool contrastive đã duyệt theo README B3. B3-swap và B3-flip dùng cùng pool/prompt B3 và kế thừa ngưỡng B3; khóa B3 validation trước khi dựng test của hai arm này. B3-nodiff dùng pool một cặp đã khóa riêng theo quy trình B3.

Trong từng nhóm, chỉ những phụ thuộc nêu trên mới buộc phải chờ output/threshold của arm gốc; không dùng metric test để dựng hay chọn prompt.

### README từng arm

| Nhóm | Hướng dẫn |
|---|---|
| B0 | [B0](GRACE/B0/README.md) |
| B1 | [B1](GRACE/B1s/B1/README.md), [B1-full](GRACE/B1s/B1-full/README.md), [B1-shuf](GRACE/B1s/B1-shuf/README.md) |
| B2 | [B2](GRACE/B2s/B2/README.md), [B2-flip](GRACE/B2s/B2-flip/README.md), [B2-rep](GRACE/B2s/B2-rep/README.md), [B2-rand](GRACE/B2s/B2-rand/README.md), [B2-nolabel](GRACE/B2s/B2-nolabel/README.md), [B2-labelonly](GRACE/B2s/B2-labelonly/README.md) |
| B3 | [B3](GRACE/B3s/B3/README.md), [B3-nodiff](GRACE/B3s/B3-nodiff/README.md), [B3-swap](GRACE/B3s/B3-swap/README.md), [B3-flip](GRACE/B3s/B3-flip/README.md) |

### Raw response từ các lần chạy arm thực tế

Raw records được giữ trong [`GRACE/history/`](GRACE/history/) theo mẫu:

```text
GRACE/history/{dataset}/{split}/{arm}/{seed}/records.jsonl
```

Thư mục hiện có 72 file `records.jsonl` từ các lần chạy được chọn: 11 arm chính và 4 arm B3; gồm Devign/ReVeal, validation/test, seed 42 và các seed 42/43/44 của B1-shuf, B2-rand. B3-swap và B3-flip chỉ có test. Benchmark dùng 14 arm; B1-H2 không thuộc 10 điểm LLM của LAVE. Các vector B1-shuf và B2-rand gồm ba seed 42/43/44. Ví dụ: [B2 Devign validation seed 42](GRACE/history/devign/validation/B2/42/records.jsonl).

Bảng đối chiếu đủ từng file với arm/dataset/split/seed và nguồn run nằm trong [GRACE README — Raw inference records cho Ext20](GRACE/README.md#raw-inference-records-cho-ext20). Các records history giữ nguyên nội dung raw; không dùng bảng metric thay cho raw response.

**Lưu ý nhãn test:** các file test trong `GRACE/history/` đã bỏ trường top-level `label` để publish; bản đầy đủ và bảng nhãn `inputs.parquet` vẫn được giữ local. Link nguồn test trong bảng provenance cũng trỏ tới bản đã bỏ nhãn.

## Đối chiếu run B2 lịch sử (không phải quy trình tái tạo)

`downloaded_output_20261101_run3` dùng donor bank cũ và lệch 66 prompt Devign (28 validation, 38 test). Khi chạy thực tế, 66 prompt này được inference lại bằng donor bank đã chốt rồi ghép vào các output cũ; tập ghép đạt hash **10.011/10.011** so với reference lịch sử. Đây là cách vá một run đã bắt đầu sai donor, không phải cách tái tạo chuẩn và không được dùng lại trong notebook. Quy trình tái tạo hiện tại tạo cả split từ đầu bằng donor bank đã freeze. Code SHA trong cache lịch sử khớp raw code query và donor IDs của prompt; CPG IDs không bị đánh dấu thiếu đều có trong CPG export.

## Kiểm tra nguồn code

- [freeze_research_data.py](GRACE/freeze_research_data.py) khớp SHA-256 trong `freeze_manifest.json`.
- [prepare_joern_cpg.py](GRACE/shared/prepare_joern_cpg.py) khớp source hash ghi trong B2 bundle manifest.
- B2 bundle manifest lịch sử ghi SHA `a6336b338f3e2e46e31f20c6addfc96b8993261a7773aa2c7f451cd9f9270698` cho helper CodeT5 tổng quát; file lịch sử có đúng hash đó không còn trong source hiện tìm thấy. Vì vậy cache hiện có được xác minh theo ID/code SHA và vector SHA, nhưng không khẳng định helper tổng quát hiện tại byte-identical với source lịch sử đã mất.


# II. Mô hình logistic LAVE

- **Tên tiếng Việt:** Mô hình Kết hợp theo Ngữ cảnh Mã (tên Mục 5 của báo cáo Ext20). Mô hình trong báo cáo còn được gọi là P_post.
- **Tên tiếng Anh:** Code-Context Combination Model, dịch sát tên tiếng Việt. Báo cáo và repo chỉ dùng chữ viết tắt **LAVE** mà không ghi cụm đầy đủ; nếu có cụm tiếng Anh chính thức thì thay vào đây.
- **Mô hình nền đối chiếu:** **PQVE** (P_pre), hồi quy logistic chỉ dùng 34 đặc trưng SRC-34. Thư mục `LAVE/` hiện chưa có code huấn luyện PQVE.

LAVE là hồi quy logistic trên **149 đầu vào**: 34 đặc trưng SRC-34 (8 điểm SUP/gate + 26 đặc trưng mã tĩnh) + 10 điểm LLM + 3 tín hiệu prompt + 102 tích tương tác (34 × 3). Mười điểm LLM gồm tám arm đơn B0, B1, B1-full, B2, B2-flip, B2-labelonly, B2-nolabel, B3, cộng trung bình ba seed của B1-shuf và của B2-rand. **B1-H2 không thuộc vector đầu vào LAVE.** Chi tiết từng bước và tham số nằm trong [LAVE/README.md](LAVE/README.md). Mọi lệnh chạy từ thư mục gốc repo, Python 3.11 (`python -m pip install -r LAVE/requirements.txt`).

**Môi trường chạy: WSL (Ubuntu 24.04).** Bản đã khóa (`h3b_export_manifest.json`, `h3b_source_root: /mnt/d/...`) được tạo trong WSL, nên mọi lệnh ở Phần II chạy trong WSL từ thư mục gốc repo, với Python 3.11 và venv đặt trong ổ ext4 của WSL (nhanh hơn trong `/mnt/c`). Ổ Windows nằm ở `/mnt/c`, `/mnt/d`.

```bash
cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r LAVE/requirements.txt
```

## 0. Chuẩn bị dữ liệu Phần I (bỏ qua nếu đã chạy xong Phần I, Bước 1–4)

LAVE đọc các dữ liệu của Phần I ở vị trí chuẩn bên dưới. Các thư mục này **không có trong Git** (đã nằm trong `.gitignore`); nếu chưa chạy Phần I, tải sẵn từ Drive thay vì dựng lại:

| Bundle | Link Drive | Gồm | Tải về / sau giải nén |
|---|---|---|---|
| `vector_embedding` | [thư mục](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5): [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view), [manifest](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view) | 6 split raw, 6 cache CodeT5, donor bank và freeze evidence | 203 MB / 0,4 GB |
| `cpg` | [thư mục](https://drive.google.com/drive/folders/1TDHuPeGgRmYgMB9kTifNjCrrtYjBgBJx): [part001](https://drive.google.com/file/d/1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T/view), [part002](https://drive.google.com/file/d/1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw/view), [part003](https://drive.google.com/file/d/1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31/view), [part004](https://drive.google.com/file/d/1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm/view), [part005](https://drive.google.com/file/d/1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f/view), [manifest](https://drive.google.com/file/d/1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM/view) | 6 CPG JSONL (cần cho bước freeze) và provenance | 470 MB / 6,7 GB |

Cần khoảng 8 GB trống. Chạy trong WSL từ thư mục gốc repo (cần `curl`; nếu Drive đòi xác nhận thì tải bằng trình duyệt vào đúng thư mục):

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

Ghép các part (script kiểm tra kích thước và SHA-256 từng part và cả archive), giải nén vào đúng cây thư mục (script kiểm tra SHA-256 từng file theo `BUNDLE_MANIFEST.json`, không ghi đè), rồi dựng thư mục freeze:

```bash
for name in vector_embedding cpg; do
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir "GRACE/output/downloads/$name"
done
python3 GRACE/shared/bundle_tools/place_bundles.py   --vector-zip GRACE/output/downloads/vector_embedding/GRACE_B2_vector_embedding_bundle.zip   --cpg-zip GRACE/output/downloads/cpg/GRACE_B2_cpg_bundle.zip
python3 GRACE/freeze_research_data.py
```

Kết quả nằm dưới `GRACE/output/`:

| Thư mục | Nội dung | Từ |
|---|---|---|
| `local_full/{devign,reveal}/raw/` | `train/validation/test.jsonl`, `data_manifest.json` | Phần I, Bước 1 (bundle `vector_embedding`) |
| `local_full/{devign,reveal}/embedding_cache/{split}/` | `vectors.npy`, `manifest.json`, `import_provenance.json` | Phần I, Bước 4 (bundle `vector_embedding`) |
| `local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/` | `{split}.jsonl` | Phần I, Bước 3 (bundle `cpg`) |
| `local_full/donor_bank/` | `*_new_bank.jsonl`, `freeze_evidence/` (kể cả `freeze_manifest.json` tham chiếu) | bundle `vector_embedding` |
| `research_freeze_20261101/` | `{devign,reveal}/{split}_raw.jsonl`, `{split}_manifest.jsonl`, `donors.jsonl`, `near_pairs.jsonl`, `stats.json` và `freeze_manifest.json` | Phần I, Bước 2 (`freeze_research_data.py`) |

Bước freeze phải cho `files_sha256` trong `research_freeze_20261101/freeze_manifest.json` trùng với `local_full/donor_bank/freeze_evidence/freeze_manifest.json`. Có thể kiểm tra nhanh toàn bộ phần này mà chưa huấn luyện gì bằng `python LAVE/step1_train_sup.py --prepare-only` (xem Mục 1).

## 1. Sinh file tổng hợp đầu vào

- **Input:**
  - Freeze `GRACE/output/research_freeze_20261101` (Phần I, Bước 2) và cache CodeT5 `GRACE/output/local_full/{devign,reveal}/embedding_cache/` (Phần I, Bước 4). Hai thư mục này không có sẵn trong repo; tải từ bundle Drive hoặc chạy lại như Phần I.
  - [GRACE/benchmarking/output/benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json) do [notebook benchmark](GRACE/benchmarking/benchmark_grace_arms.ipynb) tạo (Bước 5.5 ở Phần I). Điểm LLM chỉ lấy từ `predictions[].score`; nhãn test đã được lược bỏ.
- **Bước 1 gồm hai việc.** (A) Chuẩn bị đầu vào, không huấn luyện: kiểm tra từng split đóng băng có cache CodeT5 cùng ID và SHA-256 mã nguồn theo đúng thứ tự, đổi vector sang NPZ khớp ID và ghi file lock chứa đường dẫn tương đối (so với thư mục gốc repo) và SHA-256 của các file freeze trong `GRACE/output/`. (B) Tự huấn luyện các view SUP trên tập train và giữ 8 cột SUP/gate; trong WSL tám cột này giống hệt từng bit đầu ra H3-B đã khóa dùng trong báo cáo ([h3b_locked](ext20-reproduction/GRACE-summary/STEP6_supervised_anchors/runs/h3b_locked/step6_lock_64fb2c99d904)). Thư mục `LAVE/input/sup_inputs/` chỉ là đầu vào (NPZ + lock), không chứa điểm SUP.
- **Câu lệnh:**

  ```bash
  python LAVE/step1_train_sup.py --output-root LAVE/output/sup_predictions
  python LAVE/step2_compute_source_metrics.py --output-dir LAVE/output/static_metrics
  python LAVE/step3_aggregate_llm_scores.py --benchmark-results GRACE/benchmarking/output/benchmark_results.json --output-dir LAVE/output/llm_10
  python LAVE/step4_build_interaction_matrix.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --llm-dir LAVE/output/llm_10 --output-dir LAVE/output/matrices
  python LAVE/verify_lave_inputs.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --llm-dir LAVE/output/llm_10 --benchmark-results GRACE/benchmarking/output/benchmark_results.json --matrix-dir LAVE/output/matrices --output LAVE/output/verification.json
  ```

  Mỗi thư mục output phải mới hoặc rỗng; `LAVE/input/sup_inputs/` không được tồn tại trước khi chạy Bước 1.
- **Output** (trong `LAVE/input/` và `LAVE/output/`):
  - `LAVE/input/sup_inputs/`: lock và NPZ CodeT5 do Bước 1 (phần A) tạo.
  - `sup_predictions/{devign,reveal}/sup_{validation,test}.npz`: 8 cột SUP/gate.
  - `static_metrics/*_static_metrics.csv`: 26 đặc trưng mã tĩnh cho 4 cặp dataset/split.
  - `llm_10/*_llm_10.csv`: 10 điểm LLM cho 4 cặp dataset/split.
  - `matrices/{devign,reveal}_{validation,test}_lave_raw47.npz` và `_lave_149.npz`, `*_validation_scalers.json`, `manifest.json`. Số hàng: Devign 2.732/2.732, ReVeal 2.273/2.274 (validation/test).
  - `verification.json`: xác nhận 149 cột, điểm LLM khớp benchmark, nhãn test đã bị lược bỏ.
- **Lưu ý:** Bước 1 phải chạy trong WSL. Trên Windows, cùng mã và cùng phiên bản thư viện (scipy 1.17.1, scikit-learn 1.5.2, numpy 1.26.4, joblib 1.6.0) cho bảy cột SUP/gate khác bản đã khóa (MLP lệch tới khoảng 4 logit); trong WSL tám cột giống hệt từng bit. `--locked-xpre [thư mục]` sao chép cột từ bản đã khóa nếu không muốn fit lại.

## 2. Huấn luyện mô hình LAVE trên tập train và validation

Theo báo cáo, tập validation là tập huấn luyện của LAVE (tập train chỉ dùng để dựng các mô hình nền SRC-34 ở Bước 1).

- **Input:**
  - `LAVE/output/matrices/*_validation_lave_raw47.npz` từ Mục 1.
  - Bảng nhãn và nhóm đã khóa `inputs.parquet` ([đường dẫn](ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet)). Chỉ đọc các dòng validation. Nhóm là commit (Devign) hoặc file (ReVeal).
- **Câu lệnh:**

  ```bash
  python LAVE/step6_train_lave.py --matrix-dir LAVE/output/matrices --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet --output LAVE/output/model/lave_weights.npz
  ```

  Script chọn C trong {0,001; 0,01; 0,05; 0,1; 1,0} bằng AP OOF gộp của CV 3 fold theo nhóm (hòa thì chọn C nhỏ hơn), scaler và 102 tích chỉ fit trong fold train. Sau đó fit lại trên toàn validation bằng majorization–minimization. Chạy khoảng 30 giây; script không ghi đè file có sẵn.
- **Output:** `LAVE/output/model/lave_weights.npz` (θ gồm hệ số chặn và 149 hệ số, C đã chọn, scaler từng khối, trung bình/độ lệch của tích tương tác, tên cột) và `lave_weights.json` (AP OOF theo từng C, chẩn đoán solver, hash đầu vào). Mỗi dataset có bộ trọng số riêng.
- **Hệ số phạt cho 102 tích tương tác (`--interaction-penalty`).** Mặc định **1,0**: cùng một hệ số phạt cho cả 149 hệ số dốc, đúng như Mục 5.4 của báo cáo. Bản báo cáo 28/11 đã dùng 10,0 cho 102 tích (chạy bằng runner `ext20_no_b1h2_*` có `INTERACTION_PENALTY=10.0`), mâu thuẫn với văn bản; từ 30/11/2026 cấu hình chính thức là 1,0 và số liệu báo cáo được cập nhật theo đó. `--interaction-penalty 10` chỉ còn dùng để đối chiếu bản cũ.

## 3. Sinh kết quả trên tập test

- **Input:**
  - `LAVE/output/model/lave_weights.npz` từ Mục 2.
  - `LAVE/output/matrices/*_{validation,test}_lave_raw47.npz` từ Mục 1. Dự đoán test dùng scaler và thống kê tích tương tác **đã lưu trong file trọng số** (fit trên validation), không fit lại trên test.
  - [benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json) (điểm B2, B0 trên test) và `inputs.parquet` (nhãn/nhóm).
- **Câu lệnh:**

  ```bash
  python LAVE/step7_evaluate_test.py --weights LAVE/output/model/lave_weights.npz --matrix-dir LAVE/output/matrices --benchmark-results GRACE/benchmarking/output/benchmark_results.json --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet --output-dir LAVE/output/test
  ```

  Chạy khoảng 4 phút. Pha 1 không đọc nhãn test: fit PQVE (chuẩn hóa + hồi quy logistic L2 trên 34 đặc trưng SRC-34, chọn C bằng AP OOF gộp của CV 3 fold theo nhóm, ngưỡng MCC từ dự đoán OOF), tính điểm LAVE, lấy điểm B2/B0 từ benchmark, ghi `frozen_test_predictions.csv` và hash của nó. Pha 2 kiểm tra lại hash rồi mới đọc nhãn test, tính AP, AUROC, MCC (cùng ngưỡng của PQVE cho mọi mô hình) và hiệu có CI 95% (bootstrap ghép cặp theo nhóm, 5.000 lượt, seed 20261117). Tùy chọn `--report-docx <file>` so thêm 138 giá trị với bảng Mục 5–6 của một bản báo cáo.
- **Output** (`LAVE/output/test/`): `frozen_test_predictions.csv`, `score_lock.json`, `test_metrics.json` (mọi chỉ số, hiệu và CI).
- **Kết quả chính (penalty 1,0):** AP test P_post 0,70070 (Devign) / 0,46017 (ReVeal). Δ(P_post, P_pre): AP +0,0162 [−0,0016; +0,0341] / +0,1215 [+0,0687; +0,1716]; MCC +0,0728 [+0,0408; +0,1044] / +0,0672 [+0,0140; +0,1180].
- **Đối chiếu với bản báo cáo 28/11** (138 giá trị ở Mục 5 và 6):

| Cấu hình | SRC-34 | Phạt 102 tích | Khớp bản 28/11 | AP test P_post (Devign / ReVeal) |
|---|---|---|---|---|
| Chính thức (Mục 1–3 ở trên, chạy trong WSL) | fit lại = H3-B đã khóa | **1,0** | 77/138 (P_pre, B0, B2, ngưỡng, C_pre khớp; chỉ P_post và C_post ReVeal đổi) | 0,70070 / 0,46017 |
| Bản 28/11 (`--interaction-penalty 10`) | fit lại = H3-B đã khóa | 10,0 | **138/138** | 0,71390 / 0,48433 |
| Chạy trên Windows (không dùng được) | fit lại, lệch bản khóa | 1,0 | 22/138 | 0,70221 / 0,46356 |

## 4. Phân tích bỏ tín hiệu RQ2/RQ3

  ```bash
  python LAVE/step8_rq23_ablations.py --matrix-dir LAVE/output/matrices --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet --step7-dir LAVE/output/test --output-dir LAVE/output/rq23
  ```

  Bốn biến thể (bỏ cue B2-flip, bỏ cue B2-nolabel, bỏ trung bình B2-rand, thay B2 bằng B2_nocpg), mỗi biến thể chọn C và fit lại trên validation như Mục 2, chấm test hai pha như Mục 3. Script fit lại cả mô hình đầy đủ và dừng nếu không ra đúng P_post của Mục 3. Output `LAVE/output/rq23/ablation_metrics.json`: Δ = M(P_post) − M(biến thể) kèm CI 95%. Với `--interaction-penalty 10` script tái tạo chính xác Mục 7 của bản 28/11. Chi tiết trong [LAVE/README.md](LAVE/README.md#bước-8--phân-tích-bỏ-tín-hiệu-rq2rq3).

- Test đã xuất hiện trong các phân tích thăm dò trước nên kết quả vẫn là đánh giá thăm dò.
