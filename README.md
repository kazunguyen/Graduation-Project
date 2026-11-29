# GRACE gốc (B2): hướng dẫn tái tạo pipeline

README này ghi từng bước để tái tạo các đầu vào GRACE B2 từ dataset gốc. Các lệnh được chạy từ thư mục gốc của repo, trừ phần Joern chạy trong Linux/WSL. Đường dẫn output bên dưới đều nằm trong repo tại `GRACE/output/`.

## Môi trường chạy

- Python 3.11, Linux x86_64 cho pipeline đầy đủ; Joern cần Java và không chạy trực tiếp trên Windows.
- Cài các thư viện đã khóa phiên bản: `python -m pip install -r GRACE/shared/environment/requirements.txt`.
- Với Joern, cài Joern tại `.tools/joern` trong repo và để biến `JOERN_HOME` trỏ tới đó khi chạy ở WSL.

## Bước 1 — Tải dataset và chuẩn hóa ID

- **Các file script cần thiết:** [download_contract_data.py](GRACE/shared/download_contract_data.py), [evaluation_contract.yaml](GRACE/shared/evaluation_contract.yaml).

- **Câu lệnh chạy** (từ repo root):

  ```powershell
  python GRACE/shared/download_contract_data.py --dataset devign --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/devign/raw
  python GRACE/shared/download_contract_data.py --dataset reveal --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/reveal/raw
  ```

- **Output sinh ra:** `GRACE/output/local_full/{devign,reveal}/raw/`, mỗi dataset có `train.jsonl`, `validation.jsonl`, `test.jsonl` và `data_manifest.json`. ID được chuẩn hóa theo `devign:<split>:<source_id>` hoặc `reveal:<split>:<row_index>`.

- **Output đã chạy sẵn:** dataset sáu split nằm trong bundle Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5). Tải đủ [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) và [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view); bundle chứa thêm donor bank và CodeT5 cache ở Bước 2/4.

## Bước 2 — Làm sạch và chốt donor bank

- **Các file script cần thiết:** [freeze_research_data.py](GRACE/freeze_research_data.py). Script dùng raw dataset ở Bước 1 và CPG train ở Bước 3.

- **Câu lệnh chạy:** sau khi đã có CPG train của cả Devign và ReVeal từ Bước 3, chạy từ repo root:

  ```powershell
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

  ```powershell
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

  ```powershell
  $partsDir = 'GRACE/output/downloads/vector_embedding'
  $partsManifest = Get-ChildItem $partsDir -Filter '*.parts.json' | Select-Object -First 1
  $archiveName = (Get-Content $partsManifest.FullName -Raw | ConvertFrom-Json).archive_name
  & 'GRACE/shared/bundle_tools/join_bundle_parts.ps1' -PartsDirectory $partsDir -ArchiveName $archiveName
  ```

- **CPG sáu split:** làm tương tự trong `GRACE/output/downloads/cpg`, tải đủ sáu part và file `*.parts.json` từ các link ở Bước 3, rồi chạy:

  ```powershell
  $partsDir = 'GRACE/output/downloads/cpg'
  $partsManifest = Get-ChildItem $partsDir -Filter '*.parts.json' | Select-Object -First 1
  $archiveName = (Get-Content $partsManifest.FullName -Raw | ConvertFrom-Json).archive_name
  & 'GRACE/shared/bundle_tools/join_bundle_parts.ps1' -PartsDirectory $partsDir -ArchiveName $archiveName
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

- **File cần dùng:** [notebook benchmark 14 arm](GRACE/benchmarking/benchmark_grace_arms.ipynb); [threshold registry](GRACE/benchmarking/thresholds.json); [khóa dependencies](ext20-reproduction/requirements-lock.txt); bảng nhãn frozen [`inputs.parquet`](ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet). `inputs.parquet` có nhãn test nên được giữ local, không publish. Raw records mặc định đọc từ [GRACE/history](GRACE/history/). Notebook chỉ benchmark 14 arm, không gồm B1-H2.
- **Cách chạy:** chạy từ thư mục gốc repo. Cài dependencies nếu môi trường chưa có, mở notebook, rồi chọn **Run All** để chạy cell thiết lập, 14 cell arm và cell cuối theo đúng thứ tự:

  ```bash
  python -m pip install -r ext20-reproduction/requirements-lock.txt
  python -m pip install jupyterlab
  jupyter lab GRACE/benchmarking/benchmark_grace_arms.ipynb
  ```

  Mặc định `DATA_SOURCE = "history"`. Nếu dùng inference mới, đặt records theo `GRACE/output/ext20_benchmark/{dataset}/{split}/{arm}/{seed}/records.jsonl` rồi đổi thành `DATA_SOURCE = "output"`. Notebook kiểm tra ID/nhãn và hash threshold registry; dùng đúng ngưỡng đã khóa khi có entry, bao gồm B2-flip/B2-rep kế thừa B2. B3-family không có lock trong registry thì ghi rõ ngưỡng suy ra từ validation. Không chọn ngưỡng từ test.
- **Output sinh ra:** `GRACE/output/ext20_benchmark/benchmark_results.json`, một JSON gồm metric theo arm/dataset/split/seed và điểm theo ID cho Ext20. Metric gồm AP, AUROC, MCC, balanced accuracy, precision, recall, F1, Brier, NLL và confusion counts. Notebook không tính CI bootstrap, McNemar hoặc Holm.
- **Output đã có:** [benchmark_results.json](GRACE/output/ext20_benchmark/benchmark_results.json) đã được chạy với 14 arm/68 nhóm. Các dòng prediction test trong JSON đã bỏ nhãn theo ID; metric tổng hợp được tính bằng nhãn frozen giữ local. Nếu artifact không có trong checkout, chạy lại notebook sau khi đặt `inputs.parquet` ở đường dẫn trên. [Threshold registry](GRACE/benchmarking/thresholds.json) được đóng gói cùng notebook.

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

### Raw respond từ các lần chạy arm thực tế được lưu ở thư mục

Raw records được giữ trong [`GRACE/history/`](GRACE/history/) theo mẫu:

```text
GRACE/history/{dataset}/{split}/{arm}/{seed}/records.jsonl
```

Thư mục hiện có 72 file `records.jsonl` từ các lần chạy được chọn: 11 arm chính và 4 arm B3; gồm Devign/ReVeal, validation/test, seed 42 và các seed 42/43/44 của B1-shuf, B2-rand. B3-swap và B3-flip chỉ có test. Benchmark 14 arm bỏ B1-H2, nhưng raw records B1-H2 vẫn được lưu trong history. Ví dụ: [B2 Devign validation seed 42](GRACE/history/devign/validation/B2/42/records.jsonl).

Bảng đối chiếu đủ từng file với arm/dataset/split/seed và nguồn run nằm trong [GRACE README — Raw inference records cho Ext20](GRACE/README.md#raw-inference-records-cho-ext20). Các records history giữ nguyên nội dung raw; không dùng bảng metric thay cho raw response.

**Lưu ý nhãn test:** các file test trong `GRACE/history/` đã bỏ trường top-level `label` để publish; bản đầy đủ và bảng nhãn `inputs.parquet` vẫn được giữ local. Link nguồn test trong bảng provenance cũng trỏ tới bản đã bỏ nhãn.

## Đối chiếu run B2 lịch sử (không phải quy trình tái tạo)

`downloaded_output_20261101_run3` dùng donor bank cũ và lệch 66 prompt Devign (28 validation, 38 test). Khi chạy thực tế, 66 prompt này được inference lại bằng donor bank đã chốt rồi ghép vào các output cũ; tập ghép đạt hash **10.011/10.011** so với reference lịch sử. Đây là cách vá một run đã bắt đầu sai donor, không phải cách tái tạo chuẩn và không được dùng lại trong notebook. Quy trình tái tạo hiện tại tạo cả split từ đầu bằng donor bank đã freeze. Code SHA trong cache lịch sử khớp raw code query và donor IDs của prompt; CPG IDs không bị đánh dấu thiếu đều có trong CPG export.


## Kiểm tra nguồn code

- [freeze_research_data.py](GRACE/freeze_research_data.py) khớp SHA-256 trong `freeze_manifest.json`.
- [prepare_joern_cpg.py](GRACE/shared/prepare_joern_cpg.py) khớp source hash ghi trong B2 bundle manifest.
- B2 bundle manifest lịch sử ghi SHA `a6336b338f3e2e46e31f20c6addfc96b8993261a7773aa2c7f451cd9f9270698` cho helper CodeT5 tổng quát; file lịch sử có đúng hash đó không còn trong source hiện tìm thấy. Vì vậy cache hiện có được xác minh theo ID/code SHA và vector SHA, nhưng không khẳng định helper tổng quát hiện tại byte-identical với source lịch sử đã mất.

# Mô hình logistic Ppost
