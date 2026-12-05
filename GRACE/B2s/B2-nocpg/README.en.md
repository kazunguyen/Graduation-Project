# B2-nocpg

[Tiếng Việt](README.md) | **English**

[Root README](../../../README.en.md) · [GRACE arms](../../README.en.md)

Keeps the B2 prompt of each ID (same target function, same retrieved demo and demo label) and removes only the node and edge block of the target CPG. This arm answers the "without the graph" half of RQ1 (against the GRACE w/o graph variant of the original paper) and is used in Chapter 5 to replace only the B2 score inside LAVE.

B2-nocpg was run after the 15 registered arms, so it is not in [arms.yaml](../../shared/diagnostic_kit/configs/arms.yaml) or in `workflow_io.ARMS`. Its configuration is in [arms_nocpg.yaml](arms_nocpg.yaml) (`graph: none`, `demo: retrieved`, `label: true`). The bundle builder accepts this arm through `EXTRA_ARMS` in [build_bundle.py](../../shared/kaggle_workflow/build_bundle.py), and the prompt is derived from the B2 prompt in [prompt_inputs.py](../../shared/kaggle_workflow/prompt_inputs.py).

## Results already in the repository

| Split | Records | Locked threshold |
|---|---|---|
| validation | `validation_outputs/<dataset>/b2_nocpg_<dataset>_validation/<dataset>/validation/records.jsonl` | `thresholds.json` and `threshold_lock.json` in the same folder (Devign τ = 0.74, ReVeal τ = 0.98) |
| test | `kaggle_test_output/<dataset>/b2_nocpg_<dataset>_test/<dataset>/test/records.jsonl` | uses the validation τ |

Each folder has a `run_manifest.json` that records the SHA-256 of the model, the bundle and the prompt set. [prompt_donor_audit.json](prompt_donor_audit.json) compares every row with B2: every donor matches B2, and the prompts differ from B2 only in the graph block (rows where B2 had no CPG stay unchanged). The prompt sets of the four dataset/split groups are recorded as references in [historical_prompt_sets.json](../../shared/kaggle_workflow/historical_prompt_sets.json) (key `<split>|<dataset>|B2-nocpg|42`), so when the prompts are rebuilt, the step 1 notebook stops if they do not match the original run.

Scripts that use these records:

- [compute_constant_nocpg.py](../../benchmarking/compute_constant_nocpg.py): ΔAP/ΔAUROC/ΔMCC of B2 − B2-nocpg and of B2 and B0 against constant classifiers (the RQ1 table and the constant classifier table of Chapter 3).
- [step8_rq3_b2_replaced_by_nocpg.py](../../../LAVE/step8_rq3_b2_replaced_by_nocpg.py) and [rq3_lave_vs_b2_nocpg.py](../../../evaluating/ablation_rq2_rq4/rq3_lave_vs_b2_nocpg.py): the LAVE variant with B2 replaced by B2-nocpg (the table of removing one signal group at a time in Chapter 5).

## Rerun from scratch

Run the commands from the repository root. Install the Kaggle CLI with `python -m pip install kaggle` and log in. Use a Notebook Output or a Kaggle Dataset that holds the model file `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf` (root README, item 5.1).

### 1. Build the validation bundle

Run the B2 notebook first to get the cache `GRACE/output/b2_frozen_donor/<dataset>/<split>` built directly from the frozen donor bank (root README, item 5.0 C). Open [01_build_bundles.ipynb](notebooks/01_build_bundles.ipynb), fill in `KAGGLE_OWNER`, keep `SPLIT = 'validation'` and run the cells. The notebook takes the B2 prompt of each ID, removes the node and edge block, checks that every ID of the freeze is present and compares the hash of the prompt set with the reference above. The output is in `GRACE/output/kaggle/B2-nocpg/validation/` (`dataset/` with the ZIP, `kernel/` with the notebook carrying the bundle hash).

### 2. Run validation on Kaggle

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B2-nocpg/validation/dataset"
kaggle datasets status "<owner>/grace-b2-nocpg-validation-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B2-nocpg/validation/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b2-nocpg-validation"
kaggle kernels output "<owner>/grace-b2-nocpg-validation" -p "GRACE/output/kaggle/B2-nocpg/validation"
```

The result must contain `validation/output/status.json` with `state=complete` and `output/seed_42/<dataset>/validation/records.jsonl` with its `run_manifest.json`.

### 3. Lock the threshold locally

```powershell
python "GRACE/B2s/B2-nocpg/notebooks/03_lock_thresholds.py"
```

B2-nocpg locks its own threshold and does not inherit from B2. The rule is the same as for every arm: the largest MCC on the 0.01–0.99 validation grid, ties going to the threshold closest to 0.50. The threshold is written to `GRACE/thresholds.json` under the key `<dataset>|B2-nocpg|42`.

Place the validation output into the tree that the later scripts read (the script refuses to overwrite the committed run unless `--replace` is given, in which case the old copy moves to a `superseded_<timestamp>` folder):

```powershell
python GRACE/B2s/B2-nocpg/place_outputs.py --split validation
```

### 4. Run test on Kaggle

Reopen the notebook of step 1, set `SPLIT = 'test'` and run the cells. The test bundle carries the threshold from the receipt of step 3.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B2-nocpg/test/dataset"
kaggle datasets status "<owner>/grace-b2-nocpg-test-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B2-nocpg/test/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b2-nocpg-test"
kaggle kernels output "<owner>/grace-b2-nocpg-test" -p "GRACE/output/kaggle/B2-nocpg/test"
python GRACE/B2s/B2-nocpg/place_outputs.py --split test
```

### 5. Recompute the deltas

```powershell
python GRACE/benchmarking/compute_constant_nocpg.py
```

Output: `GRACE/benchmarking/output/constant_nocpg_deltas.json`. The LAVE variant with B2 replaced by B2-nocpg runs as described in the root README, Part II Section 4 and Part IV.

## Notes on the original run

The original run (26–27/11/2026) built the prompts with [run_matrix.py](../../shared/diagnostic_kit/scripts/run_matrix.py) using `--arms-config GRACE/B2s/B2-nocpg/arms_nocpg.yaml --dry-run` on the locked B2 specs and donors, then ran them with four separate Kaggle notebooks copying the Qwen Q4 runtime of B2. Those four notebooks were not kept in the repository. The procedure above replaces them with the shared workflow of the other arms, and the reference prompt-set hashes guarantee that the rebuilt prompts match the prompts that were run. The original records have `arm = "B2_nocpg"`, rerun records have `arm = "B2-nocpg"`, and the reading scripts accept both names.
