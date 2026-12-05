# B3 v2: dựng lại pool cặp ví dụ đối lập và chạy nhóm arm B3

**Tiếng Việt** | [English](README.en.md)

[README gốc](../../README.md) · [Danh sách arm GRACE](../README.md) · [B3 cũ](../B3s/B3/README.md)

Mọi kết quả B3, B3-nodiff, B3-swap và B3-flip trong khóa luận (bảng kết quả arm, Bảng RQ5, Bảng 3.4 về pool cặp) đến từ thư mục này, không phải từ lần chạy B3 cũ trong [GRACE/B3s](../B3s/B3/README.md). B3 cũ dùng một cặp cố định cho mỗi dataset nên đã được thay. Số liệu của B3 cũ vẫn nằm trong `GRACE/history/` và `GRACE/benchmarking/output/benchmark_results.json`, còn số liệu dùng trong khóa luận nằm trong [evidence/b3_deltas.json](evidence/b3_deltas.json).

Chạy mọi lệnh từ thư mục gốc repo, Python 3.11, cùng môi trường với README gốc (`GRACE/shared/environment/requirements.txt`). Kết quả trung gian ghi vào `GRACE/output/b3v2/` (không đưa lên Git). Bản sao các file cần để kiểm tra lại nằm trong `evidence/`.

## Đầu vào

| Đầu vào | Vị trí | Nguồn tạo |
|---|---|---|
| Freeze (donor, raw split, manifest) | `GRACE/output/research_freeze_20261101/` | README gốc, Bước 2 |
| Donor bank đã làm sạch | `GRACE/output/local_full/donor_bank/{devign,reveal}_new_bank.jsonl` | README gốc, Bước 2 |
| Cache CodeT5 train của ReVeal | `GRACE/output/local_full/reveal/embedding_cache/train/` | README gốc, Bước 4 |
| Query specs có CPG | `GRACE/data/specs/<dataset>_<split>_15arms.jsonl` | [README B3](../B3s/B3/README.md), mục tạo specs |
| Bảng nhãn frozen | `GRACE/output/frozen_inputs/inputs.parquet` | README gốc, mục 5.0 B |
| Model Qwen trên Kaggle | Notebook Output `qwen3coder30b-prepare-notebook` | README gốc, mục 5.1 |

## Bước 1: dựng cặp ứng viên

Devign: dựng lại hàm sau khi vá từ commit sửa lỗi của từng donor có lỗ hổng (tải patch từ GitHub, áp hunk ở mức token C). Một cặp chỉ được giữ khi hàm sau vá trùng một donor không có lỗ hổng.

```bash
python GRACE/B3s/B3/recover_train_patch_pairs.py --out GRACE/output/b3v2/recovery --patch-cache GRACE/output/b3v2/patch_cache
python GRACE/B3v2/build_pairs.py devign
```

ReVeal: metadata không có commit, nên mỗi donor có lỗ hổng được ghép với donor không có lỗ hổng do chính bộ truy xuất của GRACE chọn (CodeT5 đã whitening, top-50, top-5, rồi xếp lại 0,7 Jaccard + 0,3 AST). Đây là cặp tương tự, không phải cặp vá đã kiểm chứng.

```bash
python GRACE/B3v2/build_pairs.py reveal
```

Output: `GRACE/output/b3v2/pairs/{devign,reveal}_pairs.jsonl` (219 và 1.522 cặp). Khối `Key difference` của mỗi cặp được sinh tất định bởi [key_difference.py](key_difference.py) từ hai hàm và thông điệp commit (nếu có), không dùng hàm đích và không gọi LLM.

## Bước 2: duyệt cặp

```bash
python GRACE/B3v2/review_sim.py devign
python GRACE/B3v2/review_sim.py reveal
```

Hai lượt duyệt độc lập theo hai nhóm tiêu chí. Lượt A kiểm tra hai hàm là cùng một hàm và chỉ khác tối thiểu. Lượt B kiểm tra thay đổi có liên quan đến bảo mật và đi theo chiều sửa lỗi. Cặp chỉ vào pool khi cả hai lượt chấp thuận. Hai người duyệt do trợ lý AI mô phỏng, mỗi bản ghi mang `"simulated_by_ai": true`, nên không được gọi là duyệt thủ công.

Output: `GRACE/output/b3v2/pool/reviewed_<dataset>.jsonl` và `accepted_<dataset>.jsonl`. Devign có 91/219 cặp được cả hai chấp thuận, ReVeal 237/1.522 sau khi khử trùng. Sau bộ lọc độ dài ở bước 3, pool dùng được còn 84 và 201 cặp ([report_facts.json](../../evaluating/results/pen1/report_facts.json), khóa `b3_pool`). Bản sao các file cặp nằm trong [evidence/pairs](evidence/pairs).

## Bước 3: dựng prompt

```bash
python GRACE/B3v2/render_prompts.py devign validation
python GRACE/B3v2/render_prompts.py reveal validation
python GRACE/B3v2/render_prompts.py devign test
python GRACE/B3v2/render_prompts.py reveal test
```

Với mỗi hàm đích, các cặp trong pool được xếp theo trung bình Jaccard token giữa hàm đích và hai hàm của cặp (không dùng nhãn), rồi chọn cặp cao nhất mà prompt vừa ngân sách token mà không phải cắt demo hay `Key difference`. Bốn arm của cùng một hàm đích dùng chung cặp đó. Validation dựng B3 và B3-nodiff, test dựng đủ bốn arm. Output: `GRACE/output/b3v2/prompts/<arm>/<dataset>/<split>/prompts.jsonl` và `summary_<dataset>_<split>.json` (bản sao trong [evidence/prompt_summaries](evidence/prompt_summaries)).

## Bước 4: validation trên Kaggle và khóa ngưỡng

Mỗi bundle chứa một arm, một split và một dataset, nên hai dataset chạy song song ở hai phiên GPU. Dựng bundle validation cho B3 và B3-nodiff:

```bash
python GRACE/B3v2/build_bundle_v2.py B3 validation devign --owner <owner>
```

Lặp lại cho `B3 reveal`, `B3-nodiff devign`, `B3-nodiff reveal`. Bundle nằm ở `GRACE/output/b3v2/kaggle/<arm>/validation/<dataset>/` (`dataset/`, `kernel/`, `bundle_manifest.json`). Đẩy lên Kaggle và tải output về:

```bash
kaggle datasets create -p GRACE/output/b3v2/kaggle/B3/validation/devign/dataset
kaggle kernels push -p GRACE/output/b3v2/kaggle/B3/validation/devign/kernel --accelerator NvidiaTeslaT4
kaggle kernels status <owner>/grace-b3v2-b3-validation-devign
kaggle kernels output <owner>/grace-b3v2-b3-validation-devign -p GRACE/output/b3v2/results/B3/validation/devign
```

[kaggle_ops.py](kaggle_ops.py) gói ba thao tác trên (`stage`, `status`, `fetch`) và [watch_jobs.sh](watch_jobs.sh), [schedule_tests.py](schedule_tests.py) theo dõi và xếp lịch nhiều job. Các script này gắn với các tài khoản Kaggle và thư mục profile trên máy đã chạy, nên khi chạy ở máy khác cần sửa `ACCOUNTS` hoặc dùng trực tiếp các lệnh `kaggle` ở trên.

Khóa ngưỡng sau khi output validation có `status.json` báo `complete`:

```bash
python GRACE/B3v2/lock_v2.py B3 devign --output GRACE/output/b3v2/results/B3/validation/devign/output --bundle-manifest GRACE/output/b3v2/kaggle/B3/validation/devign/bundle_manifest.json
```

Lặp lại cho ba nhóm còn lại. Ngưỡng là MCC lớn nhất trên lưới 0,01–0,99 của validation, hòa thì chọn ngưỡng gần 0,50, và được ghi vào `GRACE/output/b3v2/thresholds_v2.json`, tách khỏi `GRACE/thresholds.json` của các arm khác. B3-swap và B3-flip kế thừa ngưỡng B3 của cùng dataset. Ngưỡng đã khóa: Devign B3 0,03, B3-nodiff 0,01, ReVeal B3 0,99, B3-nodiff 0,72 ([evidence/thresholds_v2.json](evidence/thresholds_v2.json)).

## Bước 5: test trên Kaggle

Chỉ dựng bundle test sau khi đã khóa ngưỡng. Mỗi bundle test mang ngưỡng của arm (hoặc của B3 với B3-swap, B3-flip).

```bash
python GRACE/B3v2/build_bundle_v2.py B3 test devign --owner <owner>
```

Lặp lại cho đủ bốn arm và hai dataset (8 job), đẩy lên Kaggle như bước 4 và tải output về `GRACE/output/b3v2/results/<arm>/test/<dataset>/`.

[lock_receipt_v2.json](lock_receipt_v2.json) ghi SHA-256 của pool, ngưỡng và bundle tại thời điểm khóa, trước khi lấy bất kỳ output test nào. [kaggle_timeline_v2.json](kaggle_timeline_v2.json) ghi mốc thời gian của các job Kaggle và đối chiếu hash của 8 output test với receipt.

## Bước 6: bootstrap

Chép output test và ngưỡng vào `evidence/` (giữ nguyên cấu trúc thư mục `results/<arm>/test/<dataset>/output/`), rồi chạy:

```bash
python GRACE/B3v2/compute_b3_deltas.py
```

Hoặc đọc thẳng từ `GRACE/output/b3v2`:

```bash
python GRACE/B3v2/compute_b3_deltas.py --results GRACE/output/b3v2/results --lock GRACE/output/b3v2/thresholds_v2.json
```

Script cần thêm `GRACE/benchmarking/output/benchmark_results.json` (cho B0, B1, B2) và `inputs.parquet`. Bootstrap giống [compute_arm_deltas.py](../benchmarking/compute_arm_deltas.py): 5.000 lượt, seed 20261117, lấy mẫu theo nhóm commit (Devign) hoặc file (ReVeal), ghép cặp. Output: [evidence/b3_deltas.json](evidence/b3_deltas.json), gồm AP, AUROC, MCC của từng arm B3 và hiệu số kèm CI 95% cho các cặp B3 − B2, B3 − B0, B3 − B1, B3-nodiff − B2, B3 − B3-nodiff, B3 − B3-swap, B3 − B3-flip.

## File trong thư mục

| File | Vai trò |
|---|---|
| [build_pairs.py](build_pairs.py) | Bước 1, dựng cặp ứng viên |
| [key_difference.py](key_difference.py) | Sinh khối `Key difference` tất định |
| [review_sim.py](review_sim.py) | Bước 2, hai lượt duyệt mô phỏng |
| [render_prompts.py](render_prompts.py) | Bước 3, chọn cặp và dựng prompt |
| [build_bundle_v2.py](build_bundle_v2.py) | Bước 4–5, dựng bundle Kaggle một arm/split/dataset |
| [lock_v2.py](lock_v2.py) | Bước 4, khóa ngưỡng validation |
| [kaggle_ops.py](kaggle_ops.py), [schedule_tests.py](schedule_tests.py), [watch_jobs.sh](watch_jobs.sh) | Đẩy, theo dõi, tải job Kaggle |
| [compute_b3_deltas.py](compute_b3_deltas.py) | Bước 6, bootstrap |
| `evidence/` | Pool, tóm tắt prompt, ngưỡng, output test và kết quả bootstrap đã dùng trong khóa luận |
