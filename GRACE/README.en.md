# GRACE arm packages

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [Shared code](shared/README.en.md) · [Arm benchmark](../README.en.md#55-benchmark-the-arms-that-were-run)

The instructions for running each arm and importing its inference output live in the arm's own folder. Every imported record stays inside this repository, under `GRACE/runs/final/`.

- [B0](B0/README.en.md)
- [B1](B1s/B1/README.en.md)
- [B1-full](B1s/B1-full/README.en.md)
- [B1-shuf](B1s/B1-shuf/README.en.md)
- [B2](B2s/B2/README.en.md)
- [B2-flip](B2s/B2-flip/README.en.md)
- [B2-rep](B2s/B2-rep/README.en.md)
- [B2-rand](B2s/B2-rand/README.en.md)
- [B2-nolabel](B2s/B2-nolabel/README.en.md)
- [B2-labelonly](B2s/B2-labelonly/README.en.md)
- [B2-nocpg](B2s/B2-nocpg/README.en.md) (run later, for RQ1)
- [B3 v2](B3v2/README.en.md): the rebuild of the pool and the rerun of the four B3 arms, source of the B3 numbers in the thesis
- [B3](B3s/B3/README.en.md) (old run, one fixed pair)
- [B3-nodiff](B3s/B3-nodiff/README.en.md)
- [B3-swap](B3s/B3-swap/README.en.md)
- [B3-flip](B3s/B3-flip/README.en.md)
- [B1-H2](B1s/B1-H2/README.en.md) (import of an existing output only, cannot be rerun)

The shared importer is [import_inference_output.py](shared/kaggle_workflow/import_inference_output.py). It validates each downloaded Kaggle output before writing the Ext20 input tree.

## Raw inference records for Ext20

The records under `GRACE/history/` were selected from the runs listed in [RUNS.md](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/RUNS.md). The layout is `history/{dataset}/{split}/{arm}/{seed}/records.jsonl`. Validation `records.jsonl` files are kept unchanged, and the test copies have their top-level `label` field removed. The full test labels stay in a separate local source. Manifests, metric tables, import logs and comparison helper files are not copied.

On GRACE-summary/main, validation is in `runs/final/` and test (labels removed) is in `runs/public_redacted/`.

Sources were chosen from the RUNS log. B1-H2 uses the Kaggle run, not the exploratory Colab run. B1-shuf and B2-rand keep seeds 42/43/44, and B2-rand uses the joined final set. For B3-swap, the completed I-30 is used instead of the I-29 checkpoint, and B3-flip uses I-31. B3-swap and B3-flip have no separate validation inference, so they only have test records, with thresholds inherited from B3.

| Local file in history | Arm | Dataset | Split | Seed | Source on GitHub |
|---|---|---|---|---:|---|
| `history/devign/test/B0/42/records.jsonl` | B0 | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B0/42/records.jsonl) |
| `history/devign/validation/B0/42/records.jsonl` | B0 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B0/42/records.jsonl) |
| `history/reveal/test/B0/42/records.jsonl` | B0 | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B0/42/records.jsonl) |
| `history/reveal/validation/B0/42/records.jsonl` | B0 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B0/42/records.jsonl) |
| `history/devign/test/B1/42/records.jsonl` | B1 | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1/42/records.jsonl) |
| `history/devign/validation/B1/42/records.jsonl` | B1 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1/42/records.jsonl) |
| `history/reveal/test/B1/42/records.jsonl` | B1 | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1/42/records.jsonl) |
| `history/reveal/validation/B1/42/records.jsonl` | B1 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1/42/records.jsonl) |
| `history/devign/test/B1-H2/42/records.jsonl` | B1-H2 | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-H2/42/records.jsonl) |
| `history/devign/validation/B1-H2/42/records.jsonl` | B1-H2 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-H2/42/records.jsonl) |
| `history/reveal/test/B1-H2/42/records.jsonl` | B1-H2 | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-H2/42/records.jsonl) |
| `history/reveal/validation/B1-H2/42/records.jsonl` | B1-H2 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-H2/42/records.jsonl) |
| `history/devign/test/B1-full/42/records.jsonl` | B1-full | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-full/42/records.jsonl) |
| `history/devign/validation/B1-full/42/records.jsonl` | B1-full | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-full/42/records.jsonl) |
| `history/reveal/test/B1-full/42/records.jsonl` | B1-full | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-full/42/records.jsonl) |
| `history/reveal/validation/B1-full/42/records.jsonl` | B1-full | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-full/42/records.jsonl) |
| `history/devign/test/B1-shuf/42/records.jsonl` | B1-shuf | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-shuf/42/records.jsonl) |
| `history/devign/test/B1-shuf/43/records.jsonl` | B1-shuf | devign | test | 43 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-shuf/43/records.jsonl) |
| `history/devign/test/B1-shuf/44/records.jsonl` | B1-shuf | devign | test | 44 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B1-shuf/44/records.jsonl) |
| `history/devign/validation/B1-shuf/42/records.jsonl` | B1-shuf | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-shuf/42/records.jsonl) |
| `history/devign/validation/B1-shuf/43/records.jsonl` | B1-shuf | devign | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-shuf/43/records.jsonl) |
| `history/devign/validation/B1-shuf/44/records.jsonl` | B1-shuf | devign | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B1-shuf/44/records.jsonl) |
| `history/reveal/test/B1-shuf/42/records.jsonl` | B1-shuf | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-shuf/42/records.jsonl) |
| `history/reveal/test/B1-shuf/43/records.jsonl` | B1-shuf | reveal | test | 43 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-shuf/43/records.jsonl) |
| `history/reveal/test/B1-shuf/44/records.jsonl` | B1-shuf | reveal | test | 44 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B1-shuf/44/records.jsonl) |
| `history/reveal/validation/B1-shuf/42/records.jsonl` | B1-shuf | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-shuf/42/records.jsonl) |
| `history/reveal/validation/B1-shuf/43/records.jsonl` | B1-shuf | reveal | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-shuf/43/records.jsonl) |
| `history/reveal/validation/B1-shuf/44/records.jsonl` | B1-shuf | reveal | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B1-shuf/44/records.jsonl) |
| `history/devign/test/B2/42/records.jsonl` | B2 | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2/42/records.jsonl) |
| `history/devign/validation/B2/42/records.jsonl` | B2 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2/42/records.jsonl) |
| `history/reveal/test/B2/42/records.jsonl` | B2 | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2/42/records.jsonl) |
| `history/reveal/validation/B2/42/records.jsonl` | B2 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2/42/records.jsonl) |
| `history/devign/test/B2-flip/42/records.jsonl` | B2-flip | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-flip/42/records.jsonl) |
| `history/devign/validation/B2-flip/42/records.jsonl` | B2-flip | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-flip/42/records.jsonl) |
| `history/reveal/test/B2-flip/42/records.jsonl` | B2-flip | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-flip/42/records.jsonl) |
| `history/reveal/validation/B2-flip/42/records.jsonl` | B2-flip | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-flip/42/records.jsonl) |
| `history/devign/test/B2-labelonly/42/records.jsonl` | B2-labelonly | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-labelonly/42/records.jsonl) |
| `history/devign/validation/B2-labelonly/42/records.jsonl` | B2-labelonly | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-labelonly/42/records.jsonl) |
| `history/reveal/test/B2-labelonly/42/records.jsonl` | B2-labelonly | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-labelonly/42/records.jsonl) |
| `history/reveal/validation/B2-labelonly/42/records.jsonl` | B2-labelonly | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-labelonly/42/records.jsonl) |
| `history/devign/test/B2-nolabel/42/records.jsonl` | B2-nolabel | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-nolabel/42/records.jsonl) |
| `history/devign/validation/B2-nolabel/42/records.jsonl` | B2-nolabel | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-nolabel/42/records.jsonl) |
| `history/reveal/test/B2-nolabel/42/records.jsonl` | B2-nolabel | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-nolabel/42/records.jsonl) |
| `history/reveal/validation/B2-nolabel/42/records.jsonl` | B2-nolabel | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-nolabel/42/records.jsonl) |
| `history/devign/test/B2-rand/42/records.jsonl` | B2-rand | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rand/42/records.jsonl) |
| `history/devign/test/B2-rand/43/records.jsonl` | B2-rand | devign | test | 43 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rand/43/records.jsonl) |
| `history/devign/test/B2-rand/44/records.jsonl` | B2-rand | devign | test | 44 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rand/44/records.jsonl) |
| `history/devign/validation/B2-rand/42/records.jsonl` | B2-rand | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rand/42/records.jsonl) |
| `history/devign/validation/B2-rand/43/records.jsonl` | B2-rand | devign | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rand/43/records.jsonl) |
| `history/devign/validation/B2-rand/44/records.jsonl` | B2-rand | devign | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rand/44/records.jsonl) |
| `history/reveal/test/B2-rand/42/records.jsonl` | B2-rand | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rand/42/records.jsonl) |
| `history/reveal/test/B2-rand/43/records.jsonl` | B2-rand | reveal | test | 43 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rand/43/records.jsonl) |
| `history/reveal/test/B2-rand/44/records.jsonl` | B2-rand | reveal | test | 44 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rand/44/records.jsonl) |
| `history/reveal/validation/B2-rand/42/records.jsonl` | B2-rand | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rand/42/records.jsonl) |
| `history/reveal/validation/B2-rand/43/records.jsonl` | B2-rand | reveal | validation | 43 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rand/43/records.jsonl) |
| `history/reveal/validation/B2-rand/44/records.jsonl` | B2-rand | reveal | validation | 44 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rand/44/records.jsonl) |
| `history/devign/test/B2-rep/42/records.jsonl` | B2-rep | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B2-rep/42/records.jsonl) |
| `history/devign/validation/B2-rep/42/records.jsonl` | B2-rep | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/devign/validation/B2-rep/42/records.jsonl) |
| `history/reveal/test/B2-rep/42/records.jsonl` | B2-rep | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B2-rep/42/records.jsonl) |
| `history/reveal/validation/B2-rep/42/records.jsonl` | B2-rep | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/final/reveal/validation/B2-rep/42/records.jsonl) |
| `history/devign/test/B3/42/records.jsonl` | B3 | devign | test | 42 | [GitHub (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_verified_patch_test_10h/b3_test_release_20261110/seed_42/devign/test/records.jsonl) |
| `history/devign/validation/B3/42/records.jsonl` | B3 | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/b3_lznt_resume_retry_20261109/b3-new-dual-resume-v2-retry1/remote_output/b3_new_dual_validation_resume_v2_20261109/devign/seed_42/devign/validation/records.jsonl) |
| `history/reveal/test/B3/42/records.jsonl` | B3 | reveal | test | 42 | [GitHub (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_verified_patch_test_10h/b3_test_release_20261110/seed_42/reveal/test/records.jsonl) |
| `history/reveal/validation/B3/42/records.jsonl` | B3 | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/b3_lznt_resume_retry_20261109/b3-new-dual-resume-v2-retry1/remote_output/b3_new_dual_validation_resume_v2_20261109/reveal/seed_42/reveal/validation/records.jsonl) |
| `history/devign/test/B3-nodiff/42/records.jsonl` | B3-nodiff | devign | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/devign/test/B3-nodiff/42/records.jsonl) |
| `history/devign/validation/B3-nodiff/42/records.jsonl` | B3-nodiff | devign | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261109/b3_nodiff_validation_runtime_loc/b3_nodiff_validation/devign/seed_42/devign/validation/records.jsonl) |
| `history/reveal/test/B3-nodiff/42/records.jsonl` | B3-nodiff | reveal | test | 42 | [GitHub (test label removed)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/runs/public_redacted/reveal/test/B3-nodiff/42/records.jsonl) |
| `history/reveal/validation/B3-nodiff/42/records.jsonl` | B3-nodiff | reveal | validation | 42 | [GitHub (raw)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261109/b3_nodiff_validation_runtime_loc/b3_nodiff_validation/reveal/seed_42/reveal/validation/records.jsonl) |
| `history/devign/test/B3-swap/42/records.jsonl` | B3-swap | devign | test | 42 | [GitHub I-30 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_swap_test_resume_latest/b3_swap_test_release_20261110/seed_42/devign/test/records.jsonl) |
| `history/reveal/test/B3-swap/42/records.jsonl` | B3-swap | reveal | test | 42 | [GitHub I-30 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_swap_test_resume_latest/b3_swap_test_release_20261110/seed_42/reveal/test/records.jsonl) |
| `history/devign/test/B3-flip/42/records.jsonl` | B3-flip | devign | test | 42 | [GitHub I-31 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_flip_test_20261110_v1/b3_flip_test_release_20261110/seed_42/devign/test/records.jsonl) |
| `history/reveal/test/B3-flip/42/records.jsonl` | B3-flip | reveal | test | 42 | [GitHub I-31 (raw, no label)](https://github.com/kazunguyen/GRACE-summary/blob/f7595642c7edcfffc31d637c6f11cfddf22700a8/Runs-management/kaggle_outputs_20261111/b3_flip_test_20261110_v1/b3_flip_test_release_20261110/seed_42/reveal/test/records.jsonl) |
