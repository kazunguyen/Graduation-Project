# GRACE gốc (B2): hướng dẫn tái tạo pipeline

Hướng dẫn này đi từ dataset gốc đến donor bank, CPG và vector CodeT5. Chạy lệnh từ thư mục gốc của repo này, trừ các lệnh Joern được ghi rõ là chạy trong Linux/WSL.

Các module Python dùng chung nằm tại `GRACE/shared/`; các thư mục con gom helper Kaggle, công cụ bundle, dependencies, bằng chứng và manifest. Các module lõi vẫn nằm ở `shared/` root vì chúng dùng flat imports và một số source hash lịch sử đã được xác minh. Cài môi trường Linux x86_64/Python 3.11 bằng `python -m pip install -r GRACE/shared/environment/requirements.txt`.

## Bộ dữ liệu và cache đã đóng gói trên Google Drive

Các bundle dưới đây là output đã lưu của những bước pipeline tương ứng. Tệp được tải/giải nén vào `GRACE/data/drive_bundles/` trong repo; kết quả tái tạo các bước đặt trong `GRACE/output/`.

- **Output Bước 1, Bước 2 và Bước 4 — dataset, donor bank đã chốt và CodeT5:** thư mục Drive [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5). Bundle gồm sáu split dataset, donor bank Devign/ReVeal cùng freeze evidence, và sáu cache embedding CodeT5.
  - ZIP: [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view).
  - Kiểm tra và ghép: [manifest SHA-256](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view), [script ghép](https://drive.google.com/file/d/13C3RWTk39NWnLOWVdHroUmoE0YvPw9sL/view).
- **Output Bước 3 — CPG Joern:** thư mục Drive [cpg](https://drive.google.com/drive/folders/1TDHuPeGgRmYgMB9kTifNjCrrtYjBgBJx). Bundle gồm sáu split CPG JSONL và provenance.
  - ZIP: [part001](https://drive.google.com/file/d/1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T/view), [part002](https://drive.google.com/file/d/1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw/view), [part003](https://drive.google.com/file/d/1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31/view), [part004](https://drive.google.com/file/d/1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm/view), [part005](https://drive.google.com/file/d/1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f/view).
  - Kiểm tra và ghép: [manifest SHA-256](https://drive.google.com/file/d/1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM/view), [script ghép](https://drive.google.com/file/d/1bCqSrVBwP40V70y8q8vwqh8Pjt9id73Y/view).

Drive giới hạn 100 MiB mỗi tệp tải lên nên mỗi ZIP được chia thành các phần. Tải các phần và manifest vào đúng thư mục dưới đây trong repo, sau đó ghép và giải nén:

```powershell
New-Item -ItemType Directory -Force 'GRACE/data/drive_bundles/vector_embedding','GRACE/data/drive_bundles/cpg'
./GRACE/shared/bundle_tools/join_bundle_parts.ps1 -PartsDirectory 'GRACE/data/drive_bundles/vector_embedding' -ArchiveName 'GRACE_B2_vector_embedding_bundle.zip'
./GRACE/shared/bundle_tools/join_bundle_parts.ps1 -PartsDirectory 'GRACE/data/drive_bundles/cpg' -ArchiveName 'GRACE_B2_cpg_bundle.zip'
Expand-Archive -LiteralPath 'GRACE/data/drive_bundles/vector_embedding/GRACE_B2_vector_embedding_bundle.zip' -DestinationPath 'GRACE/data/drive_bundles/vector_embedding/extracted'
Expand-Archive -LiteralPath 'GRACE/data/drive_bundles/cpg/GRACE_B2_cpg_bundle.zip' -DestinationPath 'GRACE/data/drive_bundles/cpg/extracted'
```

Script ghép kiểm tra SHA-256 của từng phần và của ZIP hoàn chỉnh, đồng thời từ chối ghi đè file ZIP đã tồn tại. Mỗi ZIP chứa `BUNDLE_MANIFEST.json` ghi đường dẫn nguồn, kích thước và SHA-256 của từng file.

## Bước 1 — Tải dataset và chuẩn hóa ID

Code: [download_contract_data.py](GRACE/shared/download_contract_data.py). Revision nguồn Devign và ReVeal được pin trong [evaluation_contract.yaml](GRACE/shared/evaluation_contract.yaml); script ghi `data_manifest.json` cùng hash mỗi split.

```powershell
python GRACE/shared/download_contract_data.py --dataset devign --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/devign/raw
python GRACE/shared/download_contract_data.py --dataset reveal --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/reveal/raw
```

Mỗi thư mục `raw/` có `train.jsonl`, `validation.jsonl`, `test.jsonl` và manifest. Các ID được chuẩn hóa theo dạng `devign:<split>:<source_id>` và `reveal:<split>:<row_index>` để có thể đối chiếu duy nhất.

## Bước 2 — Làm sạch và chốt donor bank

Code đã dùng để tạo snapshot: [freeze_research_data.py](GRACE/freeze_research_data.py). Script gắn ID train, nhãn, hash code, loại trùng chính xác, phát hiện xung đột nhãn và đánh dấu near-duplicate bằng Jaccard token 3-gram ≥ 0,9. Near-duplicate chỉ được ghi cờ, không tự động loại khỏi evaluation. Script từ chối ghi đè snapshot đã tồn tại.

Kết quả đã chốt: Devign giữ **21.691/21.854** donor; ReVeal giữ **17.636/18.187** donor. Donor IDs của hai bank retrieval được đưa lên Drive khớp 100% với tập `keep_in_bank` trong freeze evidence.

**Phụ thuộc thứ tự:** script freeze hiện ghi cả `donors.jsonl` có graph, nên nó cần CPG train từ Bước 3. Hãy tải và chuẩn hóa dữ liệu ở Bước 1, trích xuất CPG ở Bước 3, rồi chạy lệnh freeze dưới đây để materialize snapshot donor hoàn chỉnh:

```powershell
python GRACE/freeze_research_data.py
```

Output: `GRACE/output/research_freeze_20261101/{devign,reveal}/` gồm donor bank, manifest từng split, cờ near-duplicate và `stats.json`; `freeze_manifest.json` ghi hash của script và artifact.

## Bước 3 — Trích xuất CPG bằng Joern

Code: [prepare_joern_cpg.py](GRACE/shared/prepare_joern_cpg.py), kèm [graph_extractor.py](GRACE/shared/graph_extractor.py). Script cần Joern và Java; nó từ chối chạy trực tiếp trên Windows nên hãy dùng Linux/WSL. Đặt `JOERN_HOME` trỏ đến thư mục cài Joern, rồi chạy từ repo root:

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

Mỗi file đầu ra giữ ID mẫu và có `nodes`/`edges`; các mẫu Joern không tạo được graph vẫn có record lỗi để audit. Kết quả được đối chiếu với prompt B2: số query thiếu graph là Devign validation/test **3/2**, ReVeal validation/test **27/23**. Mọi query và demo ID cần graph trong prompt đều tồn tại trong export.

## Bước 4 — Tạo vector CodeT5

Code tổng quát cho ba split: [prepare_embedding_cache.py](GRACE/shared/prepare_embedding_cache.py), dùng encoder [embedding_engine.py](GRACE/shared/embedding_engine.py). Model được pin ở revision `02cd2d31bb7c6d0e4d91156167b2de044989c733`; vector là float32, 768 chiều, masked-mean pooling, max length 512.

```powershell
python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/devign/raw --out GRACE/output/local_full/devign/embedding_cache --batch-size 64
python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/reveal/raw --out GRACE/output/local_full/reveal/embedding_cache --batch-size 64
```

Mỗi dataset/split tạo `vectors.npy` và `manifest.json`; cache hiện có thêm `import_provenance.json`. Manifest giữ thứ tự ID và SHA code để ngăn dùng nhầm vector hoặc cache cũ. Bản helper Kaggle Devign validation/test đã xác minh theo package manifest được giữ riêng tại [prepare_embedding_cache_devign_kaggle.py](GRACE/shared/embeddings/prepare_embedding_cache_devign_kaggle.py); nó cần Linux/GPU và chỉ chạy validation/test.

### Đối chiếu với prompt B2 đã chạy

Không dùng riêng output `downloaded_output_20261101_run3` làm chuẩn: đó là run dùng donor bank cũ và lệch 66 prompt Devign (28 validation, 38 test). Khi ghép các output B2 cũ còn hợp lệ với 66 mẫu chạy lại theo donor bank đã chốt, prompt hash khớp **10.011/10.011** prompt của B2 reference. Prompt mới cũng khớp nguyên văn với reference trên cả bốn dataset/split. Code SHA trong cache khớp raw code cho toàn bộ query và donor ID có trong prompt; các CPG ID không bị đánh dấu thiếu đều có trong CPG export.

## Kiểm tra nguồn code

- `freeze_research_data.py` trong repo khớp SHA-256 được ghi trong `freeze_manifest.json`.
- Bản `prepare_joern_cpg.py` lưu tại `GRACE/shared/prepare_joern_cpg.py` khớp source hash ghi trong B2 bundle manifest.
- B2 bundle manifest lịch sử ghi SHA `a6336b338f3e2e46e31f20c6addfc96b8993261a7773aa2c7f451cd9f9270698` cho helper CodeT5 tổng quát; file lịch sử có đúng hash đó không còn trong các source hiện tìm thấy. Repo giữ helper ba split hiện tại và bản Kaggle riêng đã được package manifest xác minh. Vì vậy cache hiện có được xác minh theo ID/code SHA và vector SHA, nhưng không khẳng định file helper tổng quát hiện tại là byte-identical với source lịch sử đã mất.
