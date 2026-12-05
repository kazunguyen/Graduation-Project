# B3

**Tiếng Việt** | [English](README.en.md)

[README gốc](../../../README.md) · [Danh sách arm GRACE](../../README.md) · [B3 v2](../../B3v2/README.md)

> Đây là lần chạy B3 cũ. Số liệu B3, B3-nodiff, B3-swap và B3-flip trong khóa luận đến từ lần dựng lại pool và chạy lại ở [GRACE/B3v2](../../B3v2/README.md).

Dùng specs theo split và pool cặp TRAIN được hai reviewer xác nhận. Chọn pool đúng release Devign và ReVeal.

Chạy các lệnh từ thư mục gốc của repo. Cài Kaggle CLI bằng `python -m pip install kaggle` và đăng nhập. Dùng Notebook Output hoặc Kaggle Dataset có file model `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf`. Notebook kiểm SHA-256 của model trước khi nạp.

## Quy trình tạo pool các contrastive demo

Phần này mô tả quy trình cuối được dùng cho B3 theo báo cáo Ext20. Pool được tạo riêng theo dataset và chỉ từ donor TRAIN đã chốt. Mẫu validation/test chỉ là query để tạo specs/prompt; chúng không được dùng làm demo hoặc để chọn cặp. Không chạy lại mọi script thử nghiệm cũ để tạo pool cuối.

### 1. Chốt donor TRAIN

Chạy bước freeze chung trước. Chỉ những ID có `keep_in_bank=true` trong `GRACE/output/research_freeze_20261101/<dataset>/train_manifest.jsonl` mới được dùng làm donor. Việc freeze đã loại code trùng với evaluation, nhóm mã train trùng nhau và nhóm nhãn mâu thuẫn theo quy tắc đã ghi ở Bước 2 của README gốc. Giữ nguyên liên kết ID/code/nhãn/CPG trong `donors.jsonl`; không tự dựng lại donor bank bằng một phép dedup khác.

### 2. Lập ứng viên bản vá từ donor vulnerable

Trong donor TRAIN, lấy các hàm vulnerable (`target=1`) rồi lần theo provenance mã nguồn để tìm bản vá:

- **Devign:** dùng `project` và `commit_id` để lấy patch của FFmpeg/QEMU; đối chiếu hunk với hàm vulnerable trong donor bank. Dựng lại phiên bản sau vá của đúng hàm bằng các thay đổi liên quan trong hunk. [`recover_train_patch_pairs.py`](recover_train_patch_pairs.py) thực hiện bước khôi phục ứng viên Devign. Đầu ra của nó vẫn mang trạng thái chờ duyệt.
- **ReVeal:** metadata đóng băng không đủ để truy ngược commit một cách máy móc. Hồ sơ nguồn curl được lập riêng để xác nhận hàm, revision và patch. Không suy đoán commit hoặc đưa hồ sơ chưa xác minh vào pool.

Một hàm vulnerable không mặc nhiên có cặp hợp lệ. Không tìm thấy patch hoặc không xác minh được nguồn thì loại ứng viên đó.

Có thể dựng hàng đợi **ứng viên** Devign từ repo root. Lệnh cần Internet để lấy patch nguồn; giữ cache và output trong `GRACE/output/`:

```powershell
python "GRACE/B3s/B3/recover_train_patch_pairs.py" `
  --freeze-root "GRACE/output/research_freeze_20261101" `
  --out "GRACE/output/b3_train_patch_recovery" `
  --patch-cache "GRACE/output/b3_patch_cache/patches" `
  --workers 8
```

Các file `devign_patched_review_pairs.jsonl`, `devign_unresolved_review_queue.jsonl` và `review_decision_template.csv` là đầu vào cho bước xác minh/review. **Không** chuyển thẳng `devign_patched_review_pairs.jsonl` thành pool cuối: script chỉ tạo ứng viên, không chứng nhận donor non-vulnerable là cùng hàm sau vá và không ghi quyết định reviewer.

### 3. Ghép hàm trước/sau patch với donor non-vulnerable

So sánh phiên bản sau vá với các donor non-vulnerable (`target=0`) trong cùng dataset và cùng donor bank đã chốt. Chỉ tạo một cặp khi mã sau vá khớp chính xác cùng hàm non-vulnerable sau chuẩn hóa token và provenance xác nhận hai bản là hai phía của cùng thay đổi bảo mật. Thiếu khớp hoặc thiếu bằng chứng thì không tạo cặp. Kết quả bước này là **pool ứng viên**, chưa phải pool được chấp nhận.

### 4. Duyệt độc lập và đóng băng pool

Hai reviewer xem độc lập cùng một hồ sơ đã định danh bằng hash. Hồ sơ phải có mã hai phía, patch/commit nguồn, nhãn và giải thích vì sao patch sửa vấn đề bảo mật. Chỉ giữ cặp khi cả hai reviewer cùng xác nhận:

- hai đoạn mã là cùng một hàm trước và sau patch;
- patch thực sự sửa vấn đề bảo mật được nêu;
- revision và nguồn patch đã được xác minh;
- giải thích khớp với thay đổi trong patch.

Các quyết định phải gắn với đúng hash hồ sơ. Cặp không được cả hai chấp thuận, hồ sơ stale, hoặc nội dung thay đổi sau review thì bị loại/chờ review lại. Chỉ pool sau bước này mới được lưu làm `eligible_pairs.<dataset>.jsonl`.

### 5. Tạo specs query và chọn cặp cho prompt

Mỗi query spec của split chứa đúng `id`, `query_code`, `nodes` và `edges` từ CPG đã freeze; không ghi nhãn target, demo B2, demo cặp, hay `Key difference` vào B3 spec. Selector không nhận nhãn target. Tạo một file cho mỗi dataset/split bằng script [`prepare_b3_specs.py`](prepare_b3_specs.py):

```powershell
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset devign --split validation
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset devign --split test
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset reveal --split validation
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset reveal --split test
```

Script ghép CPG từng split với raw split đã freeze theo ID, kiểm tra mã nguồn trùng từng dòng và census, rồi ghi specs vào `GRACE/data/specs/<dataset>_<split>_15arms.jsonl` cùng manifest hash. Script từ chối ghi đè; nếu file đã tồn tại, so manifest/hash rồi dùng lại hoặc chuyển bản cũ ra ngoài trước khi tạo lại. Đây là bước tạo **query specs**, không chọn demo.

Với query (x), donor vulnerable (v) và donor non-vulnerable (n), tính:

\[
S((v,n),x)=\frac{J(T_x,T_v)+J(T_x,T_n)}{2},\qquad
J(A,B)=\frac{|A\cap B|}{|A\cup B|},
\]

trong đó (T) là tập token mã. Duyệt toàn bộ pool đã duyệt; lấy cặp có (S) cao nhất, hòa thì chọn `pair_id` theo thứ tự từ điển. Không chọn bằng nhãn target hay bằng kết quả inference.

`Key difference` được dựng từ các dòng thay đổi của patch (Before patch/After patch) cùng security rationale trong hồ sơ đã duyệt. Nó mô tả thay đổi nguồn đã xác minh, không được viết riêng dựa trên query. Code chọn cặp và dựng phần này là [`amended_b3.py`](../../shared/diagnostic_kit/src/grace_diag/amended_b3.py); renderer các biến thể nằm trong `grace_diag/probes.py`.

### 6. Dựng bốn arm từ cùng quy trình

Mỗi arm dùng đúng specs và pool đã duyệt của dataset/split:

| Arm | Khác biệt trong contrastive demo |
|---|---|
| B3 | Demo vulnerable rồi demo non-vulnerable; giữ nhãn thật và `Key difference`. |
| B3-nodiff | Cùng một cặp và thứ tự như B3; bỏ `Key difference`. Biến thể này phải dùng đúng cặp đơn đã khóa cho mỗi dataset. |
| B3-swap | Cùng cặp, nhãn và `Key difference`; đảo thứ tự hai demo. |
| B3-flip | Giữ code và thứ tự; đảo nhãn hiển thị của hai demo và các từ chỉ nhãn trong `Key difference`. |

### Artefact cần có trước khi dựng bundle

```text
GRACE/output/research_freeze_20261101/<dataset>/
GRACE/data/specs/<dataset>_<split>_15arms.jsonl
GRACE/data/b3_pairs/<arm>/<split>/eligible_pairs.<dataset>.jsonl
```

Pool B3-swap/B3-flip phải cùng nguồn cặp đã duyệt như B3; không tạo review pool mới cho mỗi biến thể. B3-nodiff dùng pool một cặp đã khóa. Bundle builder kiểm các bằng chứng review trong pool, hash code donor, census specs và giới hạn token; nếu thiếu hoặc sai thì dừng.

Mỗi dòng pool cuối phải theo contract mà [`amended_b3.py`](../../shared/diagnostic_kit/src/grace_diag/amended_b3.py) kiểm tra: `dataset`, `pair_id`, `vulnerable_id`, `patched_id`, hash `before_sha256`/`after_sha256`, `source` có repository/path/function, full `fix_commit`/`parent_commit`, source URL, rationale, mã `before`/`after`, diff nguồn và fix diff thực tế, `changed_lines`, `key_difference`, cùng đúng hai `reviews`. Mỗi review phải ghi reviewer khác nhau, thời điểm, `decision="approve"`, hash của payload trước review, và xác nhận `same_function_verified`, `security_fix_verified`, `source_revisions_verified`, `explanation_supported`. Reviewer duyệt cùng một payload hash; sửa payload thì phải duyệt lại.

**Giới hạn hiện tại của gói mã:** project có code dựng ứng viên Devign, tạo query specs, và kiểm tra/chọn/render cặp, nhưng không có đủ hồ sơ nguồn ReVeal, biên bản hai reviewer và pool release đã duyệt để sinh lại pool từ đầu. Những artefact đã đóng băng này phải được cung cấp ở các vị trí trên trước khi chạy arm B3. `build_specs_15arms.py` hiện gọi `contrastive_pair_builder.py`, tức builder heuristic cũ; không dùng cặp và `security_difference` do hai script đó tạo làm B3 cuối. Specs B3 cuối chỉ mang query/CPG; cặp và `Key difference` phải đến từ pool `b3-verified-patch-v1` đã duyệt và [`amended_b3.py`](../../shared/diagnostic_kit/src/grace_diag/amended_b3.py). Vì vậy, hiện chưa có lệnh trong project có thể tự sinh pool đã duyệt từ một checkout sạch.

## 1. Dựng bundle validation

Mở [01_build_bundles.ipynb](notebooks/01_build_bundles.ipynb) trên máy local với môi trường Python của dự án. Điền `KAGGLE_OWNER`, để `SPLIT = 'validation'` rồi chạy các cell. `MODEL_KERNEL` mặc định trỏ tới Notebook Output trong README gốc. Nếu dùng Kaggle Dataset chứa model, điền `MODEL_DATASET` và đặt `MODEL_KERNEL = None`. Freeze mặc định ở `GRACE/output/research_freeze_20261101`. Với arm phụ thuộc B2, trước hết chạy notebook B2 để tạo cache trong `GRACE/output/b2_frozen_donor/<dataset>/<split>` trực tiếp từ donor bank đã freeze. Đặt specs dạng `<dataset>_<split>_15arms.jsonl` trong `GRACE/data/specs` và pool `eligible_pairs.<dataset>.jsonl` trong `GRACE/data/b3_pairs/<arm>/<split>`.

Nếu có raw prompt đã freeze, điền `PROMPT_FILES` cho đủ các cặp `(seed, dataset)` của split. Giá trị là đường dẫn JSONL hoặc `outer.zip!inner.zip!prompts.jsonl`. Mỗi dòng cần `id`, `prompt` và `prompt_sha256`. Notebook so toàn bộ ID với freeze và hash tập prompt với records lịch sử nếu nhóm đã từng chạy. Nếu lệch, lấy đúng prompt hoặc dữ liệu nguồn đã freeze rồi dựng lại.

Có thể đặt input lịch sử dưới `GRACE/data/historical_inputs` theo [bảng vị trí artifact](../../shared/kaggle_workflow/historical_prompt_sources.json) rồi điền `ARCHIVE_ROOT` để chọn input theo arm, split, dataset và seed. Chỉ chọn cách này nếu bảng có đủ các nhóm của split. Với split dựng từ code, để `ARCHIVE_ROOT = None`.

Với test B3, `ARCHIVE_ROOT` cũng nhận được ZIP bàn giao B3-swap trong bảng. Builder khôi phục thứ tự hai demo rồi so hash từng prompt với run B3 trước khi đóng gói.

Notebook tạo thư mục `dataset` chứa ZIP và metadata, cùng thư mục `kernel` chứa notebook đã điền hash bundle. ZIP chứa raw prompt, manifest, runtime lock và scripts Kaggle. Nhãn đích giữ ở local.

## 2. Chạy validation trên Kaggle

Push bản stage của [02_validation.ipynb](notebooks/02_validation.ipynb) trong `validation/kernel`. Thay `<owner>` bằng username ở bước 1.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3/validation/dataset"
kaggle datasets status "<owner>/grace-b3-validation-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3/validation/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-validation"
kaggle kernels output "<owner>/grace-b3-validation" -p "GRACE/output/kaggle/B3/validation"
```

Nếu dataset đã tồn tại, dùng `kaggle datasets version -p "GRACE/output/kaggle/B3/validation/dataset" -m "Refresh validation bundle"`. Chờ dataset sẵn sàng rồi push kernel. Tải output khi kernel hoàn tất. Kết quả cần có `validation/output/status.json` với `state=complete` và `output/seed_<seed>/<dataset>/validation/records.jsonl` kèm `run_manifest.json`.

## 3. Khóa ngưỡng local

```powershell
python "GRACE/B3s/B3/notebooks/03_lock_thresholds.py"
```

Script chọn ngưỡng tối đa hóa MCC trên validation, từ 0.01 đến 0.99 bước 0.01. Khi MCC hòa trong 1e-9, chọn ngưỡng gần 0.50 nhất, rồi chọn ngưỡng nhỏ hơn nếu vẫn hòa.

Script kiểm tra census và SHA-256 của output validation. Giá trị mới chỉ được thêm nếu key `dataset|arm|seed` còn thiếu. Nếu đã có và trùng, script giữ nguyên `GRACE/thresholds.json` và cấp receipt để dựng test. Nếu khác, script in cả hai giá trị, thoát với mã lỗi và giữ nguyên file khóa. Kiểm tra lại arm, seed, prompt bundle, runtime và output validation trước khi chạy lại. Dựng test sau khi khóa thành công.

## 4. Chạy test trên Kaggle

Mở lại notebook bước 1, đổi sang `SPLIT = 'test'` và chạy các cell. Cập nhật `PROMPT_FILES` nếu dùng prompt có sẵn. Bundle test mang theo ngưỡng trong receipt của bước 3.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3/test/dataset"
kaggle datasets status "<owner>/grace-b3-test-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3/test/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-test"
kaggle kernels output "<owner>/grace-b3-test" -p "GRACE/output/kaggle/B3/test"
```

Nếu dataset đã tồn tại, dùng `kaggle datasets version -p "GRACE/output/kaggle/B3/test/dataset" -m "Refresh test bundle"`. Push bản stage của [04_test.ipynb](notebooks/04_test.ipynb) trong `test/kernel`. Test dùng `s >= tau` để ghi `pred_locked` và xuất `output/seed_<seed>/<dataset>/test/records.jsonl` kèm manifest. Đọc `test/output/status.json` để xác nhận đủ census. Ghép nhãn test đã freeze theo ID ở local để tính metric.

Nếu `status.json` ghi `timed_out`, lấy ZIP checkpoint từ output. Tạo dataset riêng tư chứa ZIP bằng `kaggle datasets init -p <checkpoint-dir>`, điền metadata, rồi chạy `kaggle datasets create -p <checkpoint-dir>`. Thêm ID dataset checkpoint vào `dataset_sources` trong `kernel-metadata.json` đã stage và push lại kernel. Checkpoint chỉ nối tiếp cùng bundle và split.

## 5. Nhập output vào cây dữ liệu Ext20

Sau khi tải output Kaggle xong, chạy importer một lần cho từng split. Script tự tìm các nhóm dataset/seed trong thư mục tải về, xác minh manifest, census, ID, model SHA và log-probability, rồi đặt file vào `GRACE/runs/final/{dataset}/{split}/B3/{seed}/`.

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3 --split validation `
  --source "GRACE/output/kaggle/B3/validation"
```

Sau bước khóa ngưỡng, tải output test rồi chạy:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3 --split test `
  --source "GRACE/output/kaggle/B3/test"
```

Mỗi nhóm output gồm `records.jsonl` đã chuẩn hóa cho Ext20, `source_records.jsonl` nguyên bản tải từ Kaggle, manifest nguồn và manifest nhập. Với validation, importer ghép `label` và `group` từ `GRACE/output/frozen_inputs/inputs.parquet` theo ID. Với test, importer chỉ đọc ID và điểm; không đọc nhãn test. Nếu cùng arm/dataset/split/seed đã có output khác, importer dừng thay vì ghi đè; chỉ dùng `--replace` khi muốn lưu bản hiện tại vào `superseded_imports/` trước khi thay. Chi tiết: [tài liệu importer](../../shared/kaggle_workflow/README_import_inference_output.md).

Xem [cách đối chiếu output theo ID với records tham chiếu](../../shared/README.md#chạy).

[Kaggle CLI datasets](https://github.com/Kaggle/kaggle-cli/blob/main/docs/datasets.md) · [Kaggle CLI kernels](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md)
