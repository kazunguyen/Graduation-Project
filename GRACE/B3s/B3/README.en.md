# B3

[Tiếng Việt](README.md) | **English**

[Root README](../../../README.en.md) · [GRACE arms](../../README.en.md) · [B3 v2](../../B3v2/README.en.md)

> This is the old B3 run. The B3, B3-nodiff, B3-swap and B3-flip numbers of the thesis come from the rebuilt pool and the rerun in [GRACE/B3v2](../../B3v2/README.en.md).

Uses the per-split specs and a pool of TRAIN pairs confirmed by two reviewers. Choose the pool of the right Devign and ReVeal release.

Run the commands from the repository root. Install the Kaggle CLI with `python -m pip install kaggle` and log in. Use a Notebook Output or a Kaggle Dataset that holds the model file `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf`. The notebook checks the SHA-256 of the model before loading it.

## Building the contrastive demo pool

This section describes the final procedure used for B3 in the Ext20 report. The pool is built separately for each dataset and only from the frozen TRAIN donors. Validation/test samples are only queries for building specs/prompts. They are never used as demos or to choose pairs. Do not rerun every old experimental script to build the final pool.

### 1. Freeze the TRAIN donors

Run the shared freeze step first. Only IDs with `keep_in_bank=true` in `GRACE/output/research_freeze_20261101/<dataset>/train_manifest.jsonl` can be donors. The freeze has already removed code that duplicates the evaluation splits, groups of duplicated train code and groups with conflicting labels, following the rules of Step 2 in the root README. Keep the ID/code/label/CPG links of `donors.jsonl` unchanged, and do not rebuild the donor bank with a different deduplication.

### 2. List patch candidates from the vulnerable donors

Among the TRAIN donors, take the vulnerable functions (`target=1`) and follow the provenance of the source code to find the fix:

- **Devign:** use `project` and `commit_id` to fetch the FFmpeg/QEMU patch, and match its hunks with the vulnerable function in the donor bank. Rebuild the patched version of the same function from the relevant changes of the hunk. [`recover_train_patch_pairs.py`](recover_train_patch_pairs.py) recovers the Devign candidates. Its output stays in a pending-review state.
- **ReVeal:** the frozen metadata is not enough to trace the commit mechanically. A separate curl source record was prepared to confirm the function, revision and patch. Do not guess commits or put unverified records into the pool.

A vulnerable function does not automatically have a valid pair. If no patch is found or the source cannot be verified, the candidate is dropped.

The queue of Devign **candidates** can be built from the repository root. The command needs Internet access to fetch the source patches, and keeps its cache and output in `GRACE/output/`:

```powershell
python "GRACE/B3s/B3/recover_train_patch_pairs.py" `
  --freeze-root "GRACE/output/research_freeze_20261101" `
  --out "GRACE/output/b3_train_patch_recovery" `
  --patch-cache "GRACE/output/b3_patch_cache/patches" `
  --workers 8
```

The files `devign_patched_review_pairs.jsonl`, `devign_unresolved_review_queue.jsonl` and `review_decision_template.csv` are the inputs of the verification/review step. Do **not** turn `devign_patched_review_pairs.jsonl` directly into the final pool: the script only creates candidates, does not certify that the non-vulnerable donor is the same function after the fix, and records no reviewer decision.

### 3. Pair the pre/post-patch functions with non-vulnerable donors

Compare the patched version with the non-vulnerable donors (`target=0`) of the same dataset and the same frozen donor bank. Create a pair only when the patched code matches the same non-vulnerable function exactly after token normalization and the provenance confirms that the two versions are the two sides of the same security change. Without a match or without evidence, no pair is created. The result of this step is a **candidate pool**, not an accepted pool.

### 4. Independent review and pool freeze

Two reviewers independently examine the same record, identified by its hash. The record must hold the code of both sides, the source patch/commit, the labels and an explanation of why the patch fixes a security problem. A pair is kept only when both reviewers confirm that:

- the two code snippets are the same function before and after the patch;
- the patch really fixes the stated security problem;
- the revision and the patch source are verified;
- the explanation matches the change in the patch.

Decisions must be bound to the exact record hash. Pairs not approved by both reviewers, stale records, or records whose content changed after review are dropped or wait for a new review. Only the pool after this step may be saved as `eligible_pairs.<dataset>.jsonl`.

### 5. Build the query specs and choose the pair for each prompt

Each query spec of a split holds exactly `id`, `query_code`, `nodes` and `edges` from the frozen CPG. The target label, the B2 demo, the pair demo and the `Key difference` are never written into a B3 spec. The selector never receives the target label. Build one file per dataset/split with [`prepare_b3_specs.py`](prepare_b3_specs.py):

```powershell
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset devign --split validation
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset devign --split test
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset reveal --split validation
python "GRACE/B3s/B3/prepare_b3_specs.py" --dataset reveal --split test
```

The script joins the CPG of each split with the frozen raw split by ID, checks that the source code matches line by line and the census, then writes the specs to `GRACE/data/specs/<dataset>_<split>_15arms.jsonl` with a manifest hash. The script refuses to overwrite. If the file exists, compare the manifest/hash and reuse it, or move the old copy away before rebuilding. This step builds **query specs** and chooses no demo.

For a query (x), a vulnerable donor (v) and a non-vulnerable donor (n), compute:

\[
S((v,n),x)=\frac{J(T_x,T_v)+J(T_x,T_n)}{2},\qquad
J(A,B)=\frac{|A\cap B|}{|A\cup B|},
\]

where (T) is the set of code tokens. Go through the whole reviewed pool, take the pair with the highest (S), and break ties by `pair_id` in lexicographic order. Never choose by the target label or by an inference result.

The `Key difference` is built from the changed lines of the patch (Before patch/After patch) together with the security rationale of the reviewed record. It describes the verified source change and is never written specifically for the query. The code that chooses the pair and builds this part is [`amended_b3.py`](../../shared/diagnostic_kit/src/grace_diag/amended_b3.py), and the renderer of the variants is in `grace_diag/probes.py`.

### 6. Build the four arms with the same procedure

Each arm uses exactly the specs and the reviewed pool of its dataset/split:

| Arm | Difference in the contrastive demo |
|---|---|
| B3 | Vulnerable demo, then non-vulnerable demo, with the true labels and the `Key difference`. |
| B3-nodiff | Same pair and order as B3, without the `Key difference`. This variant must use the locked single pair of each dataset. |
| B3-swap | Same pair, labels and `Key difference`, with the two demos swapped. |
| B3-flip | Same code and order, with the displayed labels of both demos and the label words of the `Key difference` flipped. |

### Artifacts needed before building a bundle

```text
GRACE/output/research_freeze_20261101/<dataset>/
GRACE/data/specs/<dataset>_<split>_15arms.jsonl
GRACE/data/b3_pairs/<arm>/<split>/eligible_pairs.<dataset>.jsonl
```

The B3-swap/B3-flip pool must come from the same reviewed pairs as B3, and no new review pool is built for a variant. B3-nodiff uses the locked single-pair pool. The bundle builder checks the review evidence in the pool, the donor code hashes, the specs census and the token limits, and stops if anything is missing or wrong.

Each line of the final pool must follow the contract checked by [`amended_b3.py`](../../shared/diagnostic_kit/src/grace_diag/amended_b3.py): `dataset`, `pair_id`, `vulnerable_id`, `patched_id`, the hashes `before_sha256`/`after_sha256`, a `source` with repository/path/function, the full `fix_commit`/`parent_commit`, the source URL, the rationale, the `before`/`after` code, the source diff and the actual fix diff, `changed_lines`, `key_difference`, and exactly two `reviews`. Each review must record a different reviewer, a time, `decision="approve"`, the hash of the payload before review, and confirm `same_function_verified`, `security_fix_verified`, `source_revisions_verified` and `explanation_supported`. Both reviewers review the same payload hash, and any edit of the payload needs a new review.

**Current limitation of the code package:** the project has the code that builds the Devign candidates, creates the query specs, and checks/chooses/renders the pairs, but it lacks the ReVeal source records, the minutes of the two reviewers and the reviewed pool release needed to regenerate the pool from scratch. These frozen artifacts must be provided at the locations above before running the B3 arms. `build_specs_15arms.py` currently calls `contrastive_pair_builder.py`, the old heuristic builder. Do not use the pairs and the `security_difference` produced by these two scripts as the final B3. The final B3 specs carry only the query/CPG, and the pairs and the `Key difference` must come from the reviewed pool `b3-verified-patch-v1` and [`amended_b3.py`](../../shared/diagnostic_kit/src/grace_diag/amended_b3.py). Therefore, no command in the project can yet generate the reviewed pool from a clean checkout.

## 1. Build the validation bundle

Open [01_build_bundles.ipynb](notebooks/01_build_bundles.ipynb) on a local machine with the project's Python environment. Fill in `KAGGLE_OWNER`, keep `SPLIT = 'validation'` and run the cells. `MODEL_KERNEL` points by default to the Notebook Output given in the root README. When the model comes from a Kaggle Dataset, fill in `MODEL_DATASET` and set `MODEL_KERNEL = None`. The freeze defaults to `GRACE/output/research_freeze_20261101`. For an arm that depends on B2, first run the B2 notebook to build the cache in `GRACE/output/b2_frozen_donor/<dataset>/<split>` directly from the frozen donor bank. Put the specs as `<dataset>_<split>_15arms.jsonl` in `GRACE/data/specs` and the pool `eligible_pairs.<dataset>.jsonl` in `GRACE/data/b3_pairs/<arm>/<split>`.

When frozen raw prompts exist, fill in `PROMPT_FILES` for every `(seed, dataset)` pair of the split. Each value is a JSONL path or `outer.zip!inner.zip!prompts.jsonl`. Every line needs `id`, `prompt` and `prompt_sha256`. The notebook compares all IDs with the freeze, and the hash of the prompt set with the historical records when the group has been run before. On a mismatch, get the right prompts or the frozen source data and rebuild.

Historical inputs can be placed under `GRACE/data/historical_inputs` following the [artifact location table](../../shared/kaggle_workflow/historical_prompt_sources.json), then `ARCHIVE_ROOT` selects the input by arm, split, dataset and seed. Use this only when the table covers every group of the split. For a split built from code, keep `ARCHIVE_ROOT = None`.

For B3 test, `ARCHIVE_ROOT` also accepts the B3-swap delivery ZIP listed in the table. The builder restores the order of the two demos and compares the hash of each prompt with the B3 run before packaging.

The notebook creates a `dataset` folder with the ZIP and its metadata, and a `kernel` folder with the notebook carrying the bundle hash. The ZIP holds the raw prompts, a manifest, the runtime lock and the Kaggle scripts. Target labels stay local.

## 2. Run validation on Kaggle

Push the staged copy of [02_validation.ipynb](notebooks/02_validation.ipynb) in `validation/kernel`. Replace `<owner>` with the username of step 1.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3/validation/dataset"
kaggle datasets status "<owner>/grace-b3-validation-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3/validation/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-validation"
kaggle kernels output "<owner>/grace-b3-validation" -p "GRACE/output/kaggle/B3/validation"
```

If the dataset already exists, use `kaggle datasets version -p "GRACE/output/kaggle/B3/validation/dataset" -m "Refresh validation bundle"`. Wait until the dataset is ready, then push the kernel. Download the output when the kernel finishes. The result must contain `validation/output/status.json` with `state=complete` and `output/seed_<seed>/<dataset>/validation/records.jsonl` with its `run_manifest.json`.

## 3. Lock the threshold locally

```powershell
python "GRACE/B3s/B3/notebooks/03_lock_thresholds.py"
```

The script picks the threshold that maximizes validation MCC, from 0.01 to 0.99 in steps of 0.01. When MCC ties within 1e-9, it picks the threshold closest to 0.50, then the smaller one if still tied.

The script checks the census and the SHA-256 of the validation output. A new value is added only when the key `dataset|arm|seed` is missing. If the key exists with the same value, the script leaves `GRACE/thresholds.json` unchanged and issues a receipt for building test. If the value differs, the script prints both values, exits with an error code and leaves the lock file unchanged. Check the arm, seed, prompt bundle, runtime and validation output before running again. Build test only after a successful lock.

## 4. Run test on Kaggle

Reopen the notebook of step 1, set `SPLIT = 'test'` and run the cells. Update `PROMPT_FILES` when existing prompts are used. The test bundle carries the threshold from the receipt of step 3.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3/test/dataset"
kaggle datasets status "<owner>/grace-b3-test-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3/test/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-test"
kaggle kernels output "<owner>/grace-b3-test" -p "GRACE/output/kaggle/B3/test"
```

If the dataset already exists, use `kaggle datasets version -p "GRACE/output/kaggle/B3/test/dataset" -m "Refresh test bundle"`. Push the staged copy of [04_test.ipynb](notebooks/04_test.ipynb) in `test/kernel`. Test uses `s >= tau` to write `pred_locked` and outputs `output/seed_<seed>/<dataset>/test/records.jsonl` with a manifest. Read `test/output/status.json` to confirm the full census. Join the frozen test labels by ID locally to compute the metrics.

If `status.json` reports `timed_out`, take the checkpoint ZIP from the output. Create a private dataset holding the ZIP with `kaggle datasets init -p <checkpoint-dir>`, fill in the metadata, then run `kaggle datasets create -p <checkpoint-dir>`. Add the ID of the checkpoint dataset to `dataset_sources` in the staged `kernel-metadata.json` and push the kernel again. A checkpoint only resumes the same bundle and split.

## 5. Import the output into the Ext20 data tree

Once the Kaggle output is downloaded, run the importer once per split. The script finds the dataset/seed groups in the download folder, verifies the manifest, census, IDs, model SHA and log-probabilities, then places the files in `GRACE/runs/final/{dataset}/{split}/B3/{seed}/`.

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3 --split validation `
  --source "GRACE/output/kaggle/B3/validation"
```

After the threshold lock, download the test output and run:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3 --split test `
  --source "GRACE/output/kaggle/B3/test"
```

Each output group holds `records.jsonl` normalized for Ext20, the original Kaggle `source_records.jsonl`, the source manifest and the import manifest. For validation, the importer joins `label` and `group` from `GRACE/output/frozen_inputs/inputs.parquet` by ID. For test, the importer reads only IDs and scores and never reads test labels. If the same arm/dataset/split/seed already has a different output, the importer stops instead of overwriting. Use `--replace` only to keep the current copy in `superseded_imports/` before replacing it. Details: [importer documentation](../../shared/kaggle_workflow/README_import_inference_output.en.md).

See [how to compare the output by ID with the reference records](../../shared/README.en.md#run).

[Kaggle CLI datasets](https://github.com/Kaggle/kaggle-cli/blob/main/docs/datasets.md) · [Kaggle CLI kernels](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md)
