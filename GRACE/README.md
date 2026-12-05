# Các gói arm GRACE

**Tiếng Việt** | [English](README.en.md)

[README gốc](../README.md) · [Mã dùng chung](shared/README.md) · [Benchmark các arm](../README.md#55-tính-điểm-benchmark-của-các-arm-đã-chạy)

Hướng dẫn chạy và nhập output inference của từng arm nằm cùng thư mục với arm đó. Mọi records được nhập đều nằm trong repository này, dưới `GRACE/runs/final/`.

- [B0](B0/README.md)
- [B1](B1s/B1/README.md)
- [B1-full](B1s/B1-full/README.md)
- [B1-shuf](B1s/B1-shuf/README.md)
- [B2](B2s/B2/README.md)
- [B2-flip](B2s/B2-flip/README.md)
- [B2-rep](B2s/B2-rep/README.md)
- [B2-rand](B2s/B2-rand/README.md)
- [B2-nolabel](B2s/B2-nolabel/README.md)
- [B2-labelonly](B2s/B2-labelonly/README.md)
- [B2-nocpg](B2s/B2-nocpg/README.md) (chạy sau, cho RQ1)
- [B3 v2](B3v2/README.md): lần dựng lại pool và chạy lại bốn arm B3, là nguồn số liệu B3 trong khóa luận
- [B3](B3s/B3/README.md) (lần chạy cũ, một cặp cố định)
- [B3-nodiff](B3s/B3-nodiff/README.md)
- [B3-swap](B3s/B3-swap/README.md)
- [B3-flip](B3s/B3-flip/README.md)
- [B1-H2](B1s/B1-H2/README.md) (chỉ nhập output có sẵn, không chạy lại được)

Importer dùng chung là [import_inference_output.py](shared/kaggle_workflow/import_inference_output.py). Script này kiểm tra từng output Kaggle đã tải về trước khi ghi vào cây đầu vào Ext20.

## Raw inference records cho Ext20

Các records dưới `GRACE/history/` được chọn từ những lượt trong [RUNS.md](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/RUNS.md). Bố cục theo `history/{dataset}/{split}/{arm}/{seed}/records.jsonl`. Validation `records.jsonl` được giữ nguyên; bản test bỏ trường top-level `label`. Bản đầy đủ test labels ở lại trong nguồn local riêng. Không chép manifest, bảng metric, log nhập hay file hỗ trợ đối chiếu.

Trên GRACE-summary/main, validation ở `runs/final/`; test (đã bỏ nhãn) ở `runs/public_redacted/`.

Chọn nguồn theo sổ RUNS: B1-H2 dùng lượt Kaggle, không dùng Colab exploratory; B1-shuf và B2-rand giữ các seed 42/43/44; B2-rand dùng bộ final đã ghép. Với B3-swap, lấy I-30 hoàn tất thay vì checkpoint I-29; B3-flip lấy I-31. B3-swap/B3-flip không có validation inference riêng nên chỉ có records test, ngưỡng kế thừa từ B3.

| File local trong history | Arm | Dataset | Split | Seed | Nguồn trên GitHub |
|---|---|---|---|---:|---|
| `history/devign/test/B0/42/records.jsonl` | B0 | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B0/42/records.jsonl) |
| `history/devign/validation/B0/42/records.jsonl` | B0 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B0/42/records.jsonl) |
| `history/reveal/test/B0/42/records.jsonl` | B0 | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B0/42/records.jsonl) |
| `history/reveal/validation/B0/42/records.jsonl` | B0 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B0/42/records.jsonl) |
| `history/devign/test/B1/42/records.jsonl` | B1 | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1/42/records.jsonl) |
| `history/devign/validation/B1/42/records.jsonl` | B1 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1/42/records.jsonl) |
| `history/reveal/test/B1/42/records.jsonl` | B1 | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1/42/records.jsonl) |
| `history/reveal/validation/B1/42/records.jsonl` | B1 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1/42/records.jsonl) |
| `history/devign/test/B1-H2/42/records.jsonl` | B1-H2 | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-H2/42/records.jsonl) |
| `history/devign/validation/B1-H2/42/records.jsonl` | B1-H2 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-H2/42/records.jsonl) |
| `history/reveal/test/B1-H2/42/records.jsonl` | B1-H2 | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-H2/42/records.jsonl) |
| `history/reveal/validation/B1-H2/42/records.jsonl` | B1-H2 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-H2/42/records.jsonl) |
| `history/devign/test/B1-full/42/records.jsonl` | B1-full | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-full/42/records.jsonl) |
| `history/devign/validation/B1-full/42/records.jsonl` | B1-full | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-full/42/records.jsonl) |
| `history/reveal/test/B1-full/42/records.jsonl` | B1-full | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-full/42/records.jsonl) |
| `history/reveal/validation/B1-full/42/records.jsonl` | B1-full | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-full/42/records.jsonl) |
| `history/devign/test/B1-shuf/42/records.jsonl` | B1-shuf | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-shuf/42/records.jsonl) |
| `history/devign/test/B1-shuf/43/records.jsonl` | B1-shuf | devign | test | 43 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-shuf/43/records.jsonl) |
| `history/devign/test/B1-shuf/44/records.jsonl` | B1-shuf | devign | test | 44 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-shuf/44/records.jsonl) |
| `history/devign/validation/B1-shuf/42/records.jsonl` | B1-shuf | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-shuf/42/records.jsonl) |
| `history/devign/validation/B1-shuf/43/records.jsonl` | B1-shuf | devign | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-shuf/43/records.jsonl) |
| `history/devign/validation/B1-shuf/44/records.jsonl` | B1-shuf | devign | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-shuf/44/records.jsonl) |
| `history/reveal/test/B1-shuf/42/records.jsonl` | B1-shuf | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-shuf/42/records.jsonl) |
| `history/reveal/test/B1-shuf/43/records.jsonl` | B1-shuf | reveal | test | 43 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-shuf/43/records.jsonl) |
| `history/reveal/test/B1-shuf/44/records.jsonl` | B1-shuf | reveal | test | 44 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-shuf/44/records.jsonl) |
| `history/reveal/validation/B1-shuf/42/records.jsonl` | B1-shuf | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-shuf/42/records.jsonl) |
| `history/reveal/validation/B1-shuf/43/records.jsonl` | B1-shuf | reveal | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-shuf/43/records.jsonl) |
| `history/reveal/validation/B1-shuf/44/records.jsonl` | B1-shuf | reveal | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-shuf/44/records.jsonl) |
| `history/devign/test/B2/42/records.jsonl` | B2 | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2/42/records.jsonl) |
| `history/devign/validation/B2/42/records.jsonl` | B2 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2/42/records.jsonl) |
| `history/reveal/test/B2/42/records.jsonl` | B2 | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2/42/records.jsonl) |
| `history/reveal/validation/B2/42/records.jsonl` | B2 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2/42/records.jsonl) |
| `history/devign/test/B2-flip/42/records.jsonl` | B2-flip | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-flip/42/records.jsonl) |
| `history/devign/validation/B2-flip/42/records.jsonl` | B2-flip | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-flip/42/records.jsonl) |
| `history/reveal/test/B2-flip/42/records.jsonl` | B2-flip | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-flip/42/records.jsonl) |
| `history/reveal/validation/B2-flip/42/records.jsonl` | B2-flip | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-flip/42/records.jsonl) |
| `history/devign/test/B2-labelonly/42/records.jsonl` | B2-labelonly | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-labelonly/42/records.jsonl) |
| `history/devign/validation/B2-labelonly/42/records.jsonl` | B2-labelonly | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-labelonly/42/records.jsonl) |
| `history/reveal/test/B2-labelonly/42/records.jsonl` | B2-labelonly | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-labelonly/42/records.jsonl) |
| `history/reveal/validation/B2-labelonly/42/records.jsonl` | B2-labelonly | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-labelonly/42/records.jsonl) |
| `history/devign/test/B2-nolabel/42/records.jsonl` | B2-nolabel | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-nolabel/42/records.jsonl) |
| `history/devign/validation/B2-nolabel/42/records.jsonl` | B2-nolabel | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-nolabel/42/records.jsonl) |
| `history/reveal/test/B2-nolabel/42/records.jsonl` | B2-nolabel | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-nolabel/42/records.jsonl) |
| `history/reveal/validation/B2-nolabel/42/records.jsonl` | B2-nolabel | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-nolabel/42/records.jsonl) |
| `history/devign/test/B2-rand/42/records.jsonl` | B2-rand | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rand/42/records.jsonl) |
| `history/devign/test/B2-rand/43/records.jsonl` | B2-rand | devign | test | 43 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rand/43/records.jsonl) |
| `history/devign/test/B2-rand/44/records.jsonl` | B2-rand | devign | test | 44 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rand/44/records.jsonl) |
| `history/devign/validation/B2-rand/42/records.jsonl` | B2-rand | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rand/42/records.jsonl) |
| `history/devign/validation/B2-rand/43/records.jsonl` | B2-rand | devign | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rand/43/records.jsonl) |
| `history/devign/validation/B2-rand/44/records.jsonl` | B2-rand | devign | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rand/44/records.jsonl) |
| `history/reveal/test/B2-rand/42/records.jsonl` | B2-rand | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rand/42/records.jsonl) |
| `history/reveal/test/B2-rand/43/records.jsonl` | B2-rand | reveal | test | 43 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rand/43/records.jsonl) |
| `history/reveal/test/B2-rand/44/records.jsonl` | B2-rand | reveal | test | 44 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rand/44/records.jsonl) |
| `history/reveal/validation/B2-rand/42/records.jsonl` | B2-rand | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rand/42/records.jsonl) |
| `history/reveal/validation/B2-rand/43/records.jsonl` | B2-rand | reveal | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rand/43/records.jsonl) |
| `history/reveal/validation/B2-rand/44/records.jsonl` | B2-rand | reveal | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rand/44/records.jsonl) |
| `history/devign/test/B2-rep/42/records.jsonl` | B2-rep | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rep/42/records.jsonl) |
| `history/devign/validation/B2-rep/42/records.jsonl` | B2-rep | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rep/42/records.jsonl) |
| `history/reveal/test/B2-rep/42/records.jsonl` | B2-rep | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rep/42/records.jsonl) |
| `history/reveal/validation/B2-rep/42/records.jsonl` | B2-rep | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rep/42/records.jsonl) |
| `history/devign/test/B3/42/records.jsonl` | B3 | devign | test | 42 | [GitHub (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_verified_patch_test_10h/b3_test_release_20261110/seed_42/devign/test/records.jsonl) |
| `history/devign/validation/B3/42/records.jsonl` | B3 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/b3_lznt_resume_retry_20261109/b3-new-dual-resume-v2-retry1/remote_output/b3_new_dual_validation_resume_v2_20261109/devign/seed_42/devign/validation/records.jsonl) |
| `history/reveal/test/B3/42/records.jsonl` | B3 | reveal | test | 42 | [GitHub (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_verified_patch_test_10h/b3_test_release_20261110/seed_42/reveal/test/records.jsonl) |
| `history/reveal/validation/B3/42/records.jsonl` | B3 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/b3_lznt_resume_retry_20261109/b3-new-dual-resume-v2-retry1/remote_output/b3_new_dual_validation_resume_v2_20261109/reveal/seed_42/reveal/validation/records.jsonl) |
| `history/devign/test/B3-nodiff/42/records.jsonl` | B3-nodiff | devign | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B3-nodiff/42/records.jsonl) |
| `history/devign/validation/B3-nodiff/42/records.jsonl` | B3-nodiff | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261109/b3_nodiff_validation_runtime_loc/b3_nodiff_validation/devign/seed_42/devign/validation/records.jsonl) |
| `history/reveal/test/B3-nodiff/42/records.jsonl` | B3-nodiff | reveal | test | 42 | [GitHub (đã bỏ label test)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B3-nodiff/42/records.jsonl) |
| `history/reveal/validation/B3-nodiff/42/records.jsonl` | B3-nodiff | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261109/b3_nodiff_validation_runtime_loc/b3_nodiff_validation/reveal/seed_42/reveal/validation/records.jsonl) |
| `history/devign/test/B3-swap/42/records.jsonl` | B3-swap | devign | test | 42 | [GitHub I-30 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_swap_test_resume_latest/b3_swap_test_release_20261110/seed_42/devign/test/records.jsonl) |
| `history/reveal/test/B3-swap/42/records.jsonl` | B3-swap | reveal | test | 42 | [GitHub I-30 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_swap_test_resume_latest/b3_swap_test_release_20261110/seed_42/reveal/test/records.jsonl) |
| `history/devign/test/B3-flip/42/records.jsonl` | B3-flip | devign | test | 42 | [GitHub I-31 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_flip_test_20261110_v1/b3_flip_test_release_20261110/seed_42/devign/test/records.jsonl) |
| `history/reveal/test/B3-flip/42/records.jsonl` | B3-flip | reveal | test | 42 | [GitHub I-31 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_flip_test_20261110_v1/b3_flip_test_release_20261110/seed_42/reveal/test/records.jsonl) |
