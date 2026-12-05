# B2-nocpg

**Tiếng Việt** | [English](README.en.md)

[README gốc](../../../README.md) · [Danh sách arm GRACE](../../README.md)

Giữ nguyên prompt B2 theo từng ID (cùng hàm đích, cùng demo và nhãn demo đã truy xuất) và chỉ bỏ khối danh sách nút và cạnh CPG của hàm đích. Arm này trả lời vế "bỏ đồ thị" của RQ1 (so với biến thể GRACE w/o graph của bài báo gốc) và được dùng ở Chương 5 để thay riêng điểm B2 trong LAVE.

B2-nocpg được chạy sau 15 arm đã đăng ký, nên không nằm trong [arms.yaml](../../shared/diagnostic_kit/configs/arms.yaml) và `workflow_io.ARMS`. Cấu hình của arm nằm trong [arms_nocpg.yaml](arms_nocpg.yaml) (`graph: none`, `demo: retrieved`, `label: true`). Bộ dựng bundle nhận arm này qua `EXTRA_ARMS` trong [build_bundle.py](../../shared/kaggle_workflow/build_bundle.py), và prompt được suy ra từ prompt B2 trong [prompt_inputs.py](../../shared/kaggle_workflow/prompt_inputs.py).

## Kết quả đã có trong repo

| Split | Records | Ngưỡng khóa |
|---|---|---|
| validation | `validation_outputs/<dataset>/b2_nocpg_<dataset>_validation/<dataset>/validation/records.jsonl` | `thresholds.json` và `threshold_lock.json` cùng thư mục (Devign τ = 0,74, ReVeal τ = 0,98) |
| test | `kaggle_test_output/<dataset>/b2_nocpg_<dataset>_test/<dataset>/test/records.jsonl` | dùng τ của validation |

Mỗi thư mục có `run_manifest.json` ghi SHA-256 của model, bundle và tập prompt. [prompt_donor_audit.json](prompt_donor_audit.json) đối chiếu từng hàng với B2: mọi donor trùng B2, và các prompt chỉ khác B2 ở khối đồ thị (các hàng mà B2 vốn không có CPG thì giữ nguyên). Tập prompt của bốn nhóm dataset/split được ghi làm mốc tham chiếu trong [historical_prompt_sets.json](../../shared/kaggle_workflow/historical_prompt_sets.json) (key `<split>|<dataset>|B2-nocpg|42`), nên khi dựng lại, notebook bước 1 sẽ dừng nếu prompt không khớp lần chạy gốc.

Các script dùng records này:

- [compute_constant_nocpg.py](../../benchmarking/compute_constant_nocpg.py): ΔAP/ΔAUROC/ΔMCC của B2 − B2-nocpg và của B2, B0 so với bộ phân loại hằng (Bảng RQ1 và bảng bộ phân loại hằng ở Chương 3).
- [step8_rq3_b2_replaced_by_nocpg.py](../../../LAVE/step8_rq3_b2_replaced_by_nocpg.py) và [rq3_lave_vs_b2_nocpg.py](../../../evaluating/ablation_rq2_rq4/rq3_lave_vs_b2_nocpg.py): biến thể LAVE thay B2 bằng B2-nocpg (Bảng bỏ từng nhóm tín hiệu ở Chương 5).

## Chạy lại từ đầu

Chạy các lệnh từ thư mục gốc của repo. Cài Kaggle CLI bằng `python -m pip install kaggle` và đăng nhập. Dùng Notebook Output hoặc Kaggle Dataset có file model `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf` (README gốc, mục 5.1).

### 1. Dựng bundle validation

Chạy notebook B2 trước để có cache `GRACE/output/b2_frozen_donor/<dataset>/<split>` dựng trực tiếp từ donor bank đã freeze (README gốc, mục 5.0 C). Mở [01_build_bundles.ipynb](notebooks/01_build_bundles.ipynb), điền `KAGGLE_OWNER`, để `SPLIT = 'validation'` rồi chạy các cell. Notebook lấy prompt B2 của từng ID, bỏ khối nút và cạnh, kiểm tra đủ ID so với freeze và so hash tập prompt với mốc tham chiếu nói trên. Output nằm trong `GRACE/output/kaggle/B2-nocpg/validation/` (`dataset/` chứa ZIP, `kernel/` chứa notebook đã điền hash bundle).

### 2. Chạy validation trên Kaggle

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B2-nocpg/validation/dataset"
kaggle datasets status "<owner>/grace-b2-nocpg-validation-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B2-nocpg/validation/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b2-nocpg-validation"
kaggle kernels output "<owner>/grace-b2-nocpg-validation" -p "GRACE/output/kaggle/B2-nocpg/validation"
```

Kết quả cần có `validation/output/status.json` với `state=complete` và `output/seed_42/<dataset>/validation/records.jsonl` kèm `run_manifest.json`.

### 3. Khóa ngưỡng local

```powershell
python "GRACE/B2s/B2-nocpg/notebooks/03_lock_thresholds.py"
```

B2-nocpg khóa ngưỡng riêng, không kế thừa B2. Quy tắc chọn ngưỡng giống mọi arm: MCC lớn nhất trên lưới 0,01–0,99 của validation, hòa thì chọn ngưỡng gần 0,50. Ngưỡng được ghi vào `GRACE/thresholds.json` với key `<dataset>|B2-nocpg|42`.

Đặt output validation vào cây mà các script phía sau đọc (script từ chối ghi đè lần chạy đã commit, trừ khi thêm `--replace`, khi đó bản cũ được chuyển sang thư mục `superseded_<thời điểm>`):

```powershell
python GRACE/B2s/B2-nocpg/place_outputs.py --split validation
```

### 4. Chạy test trên Kaggle

Mở lại notebook bước 1, đổi `SPLIT = 'test'` và chạy các cell. Bundle test mang theo ngưỡng trong receipt của bước 3.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B2-nocpg/test/dataset"
kaggle datasets status "<owner>/grace-b2-nocpg-test-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B2-nocpg/test/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b2-nocpg-test"
kaggle kernels output "<owner>/grace-b2-nocpg-test" -p "GRACE/output/kaggle/B2-nocpg/test"
python GRACE/B2s/B2-nocpg/place_outputs.py --split test
```

### 5. Tính lại các hiệu số

```powershell
python GRACE/benchmarking/compute_constant_nocpg.py
```

Output: `GRACE/benchmarking/output/constant_nocpg_deltas.json`. Biến thể LAVE thay B2 bằng B2-nocpg chạy theo README gốc, Phần II mục 4 và Phần IV.

## Ghi chú về lần chạy gốc

Lần chạy gốc (26–27/11/2026) dựng prompt bằng [run_matrix.py](../../shared/diagnostic_kit/scripts/run_matrix.py) với `--arms-config GRACE/B2s/B2-nocpg/arms_nocpg.yaml --dry-run` trên specs và donor đã khóa của B2, rồi chạy bằng bốn notebook Kaggle riêng chép runtime Qwen Q4 của B2. Bốn notebook đó không được giữ lại trong repo. Quy trình ở trên thay chúng bằng workflow chung của các arm khác, và hash tập prompt tham chiếu bảo đảm prompt dựng lại trùng prompt đã chạy. Records gốc ghi `arm = "B2_nocpg"`, records chạy lại ghi `arm = "B2-nocpg"`, và các script đọc đều chấp nhận cả hai tên.
