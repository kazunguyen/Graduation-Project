# B3-nodiff

[Tiếng Việt](README.md) | **English**

[Root README](../../../README.en.md) · [GRACE arms](../../README.en.md)

Uses the per-split specs and exactly one reviewed TRAIN pair for each dataset. Keeps the same pair for validation and test and removes the Key difference.

Run the commands from the repository root. Install the Kaggle CLI with `python -m pip install kaggle` and log in. Use a Notebook Output or a Kaggle Dataset that holds the model file `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf`. The notebook checks the SHA-256 of the model before loading it.

## 1. Build the validation bundle

Open [01_build_bundles.ipynb](notebooks/01_build_bundles.ipynb) on a local machine with the project's Python environment. Fill in `KAGGLE_OWNER`, keep `SPLIT = 'validation'` and run the cells. `MODEL_KERNEL` points by default to the Notebook Output given in the root README. When the model comes from a Kaggle Dataset, fill in `MODEL_DATASET` and set `MODEL_KERNEL = None`. The freeze defaults to `GRACE/output/research_freeze_20261101`. For an arm that depends on B2, first run the B2 notebook to build the cache in `GRACE/output/b2_frozen_donor/<dataset>/<split>` directly from the frozen donor bank. Put the specs as `<dataset>_<split>_15arms.jsonl` in `GRACE/data/specs` and the pool `eligible_pairs.<dataset>.jsonl` in `GRACE/data/b3_pairs/<arm>/<split>`.

When frozen raw prompts exist, fill in `PROMPT_FILES` for every `(seed, dataset)` pair of the split. Each value is a JSONL path or `outer.zip!inner.zip!prompts.jsonl`. Every line needs `id`, `prompt` and `prompt_sha256`. The notebook compares all IDs with the freeze, and the hash of the prompt set with the historical records when the group has been run before. On a mismatch, get the right prompts or the frozen source data and rebuild.

Historical inputs can be placed under `GRACE/data/historical_inputs` following the [artifact location table](../../shared/kaggle_workflow/historical_prompt_sources.json), then `ARCHIVE_ROOT` selects the input by arm, split, dataset and seed. Use this only when the table covers every group of the split. For a split built from code, keep `ARCHIVE_ROOT = None`.

The notebook creates a `dataset` folder with the ZIP and its metadata, and a `kernel` folder with the notebook carrying the bundle hash. The ZIP holds the raw prompts, a manifest, the runtime lock and the Kaggle scripts. Target labels stay local.

## 2. Run validation on Kaggle

Push the staged copy of [02_validation.ipynb](notebooks/02_validation.ipynb) in `validation/kernel`. Replace `<owner>` with the username of step 1.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3-nodiff/validation/dataset"
kaggle datasets status "<owner>/grace-b3-nodiff-validation-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3-nodiff/validation/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-nodiff-validation"
kaggle kernels output "<owner>/grace-b3-nodiff-validation" -p "GRACE/output/kaggle/B3-nodiff/validation"
```

If the dataset already exists, use `kaggle datasets version -p "GRACE/output/kaggle/B3-nodiff/validation/dataset" -m "Refresh validation bundle"`. Wait until the dataset is ready, then push the kernel. Download the output when the kernel finishes. The result must contain `validation/output/status.json` with `state=complete` and `output/seed_<seed>/<dataset>/validation/records.jsonl` with its `run_manifest.json`.

## 3. Lock the threshold locally

```powershell
python "GRACE/B3s/B3-nodiff/notebooks/03_lock_thresholds.py"
```

The script picks the threshold that maximizes validation MCC, from 0.01 to 0.99 in steps of 0.01. When MCC ties within 1e-9, it picks the threshold closest to 0.50, then the smaller one if still tied.

The script checks the census and the SHA-256 of the validation output. A new value is added only when the key `dataset|arm|seed` is missing. If the key exists with the same value, the script leaves `GRACE/thresholds.json` unchanged and issues a receipt for building test. If the value differs, the script prints both values, exits with an error code and leaves the lock file unchanged. Check the arm, seed, prompt bundle, runtime and validation output before running again. Build test only after a successful lock.

## 4. Run test on Kaggle

Reopen the notebook of step 1, set `SPLIT = 'test'` and run the cells. Update `PROMPT_FILES` when existing prompts are used. The test bundle carries the threshold from the receipt of step 3.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3-nodiff/test/dataset"
kaggle datasets status "<owner>/grace-b3-nodiff-test-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3-nodiff/test/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-nodiff-test"
kaggle kernels output "<owner>/grace-b3-nodiff-test" -p "GRACE/output/kaggle/B3-nodiff/test"
```

If the dataset already exists, use `kaggle datasets version -p "GRACE/output/kaggle/B3-nodiff/test/dataset" -m "Refresh test bundle"`. Push the staged copy of [04_test.ipynb](notebooks/04_test.ipynb) in `test/kernel`. Test uses `s >= tau` to write `pred_locked` and outputs `output/seed_<seed>/<dataset>/test/records.jsonl` with a manifest. Read `test/output/status.json` to confirm the full census. Join the frozen test labels by ID locally to compute the metrics.

If `status.json` reports `timed_out`, take the checkpoint ZIP from the output. Create a private dataset holding the ZIP with `kaggle datasets init -p <checkpoint-dir>`, fill in the metadata, then run `kaggle datasets create -p <checkpoint-dir>`. Add the ID of the checkpoint dataset to `dataset_sources` in the staged `kernel-metadata.json` and push the kernel again. A checkpoint only resumes the same bundle and split.

## 5. Import the output into the Ext20 data tree

Once the Kaggle output is downloaded, run the importer once per split. The script finds the dataset/seed groups in the download folder, verifies the manifest, census, IDs, model SHA and log-probabilities, then places the files in `GRACE/runs/final/{dataset}/{split}/B3-nodiff/{seed}/`.

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3-nodiff --split validation `
  --source "GRACE/output/kaggle/B3-nodiff/validation"
```

After the threshold lock, download the test output and run:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3-nodiff --split test `
  --source "GRACE/output/kaggle/B3-nodiff/test"
```

Each output group holds `records.jsonl` normalized for Ext20, the original Kaggle `source_records.jsonl`, the source manifest and the import manifest. For validation, the importer joins `label` and `group` from `GRACE/output/frozen_inputs/inputs.parquet` by ID. For test, the importer reads only IDs and scores and never reads test labels. If the same arm/dataset/split/seed already has a different output, the importer stops instead of overwriting. Use `--replace` only to keep the current copy in `superseded_imports/` before replacing it. Details: [importer documentation](../../shared/kaggle_workflow/README_import_inference_output.en.md).

See [how to compare the output by ID with the reference records](../../shared/README.en.md#run).

[Kaggle CLI datasets](https://github.com/Kaggle/kaggle-cli/blob/main/docs/datasets.md) · [Kaggle CLI kernels](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md)
