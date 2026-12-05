# B3 v2: rebuilding the contrastive pair pool and running the B3 arms

[Tiếng Việt](README.md) | **English**

[Root README](../../README.en.md) · [GRACE arms](../README.en.md) · [Old B3](../B3s/B3/README.en.md)

Every result of B3, B3-nodiff, B3-swap and B3-flip in the thesis (the arm results table, the RQ5 table, Table 3.4 on the pair pool) comes from this folder, not from the old B3 run in [GRACE/B3s](../B3s/B3/README.en.md). The old B3 used one fixed pair per dataset and has been replaced. The numbers of the old B3 are still in `GRACE/history/` and `GRACE/benchmarking/output/benchmark_results.json`, while the numbers used in the thesis are in [evidence/b3_deltas.json](evidence/b3_deltas.json).

Run every command from the repository root with Python 3.11, in the same environment as the root README (`GRACE/shared/environment/requirements.txt`). Intermediate results go to `GRACE/output/b3v2/` (not in Git). Copies of the files needed to check the results are in `evidence/`.

## Inputs

| Input | Location | Produced by |
|---|---|---|
| Freeze (donors, raw splits, manifests) | `GRACE/output/research_freeze_20261101/` | Root README, Step 2 |
| Cleaned donor bank | `GRACE/output/local_full/donor_bank/{devign,reveal}_new_bank.jsonl` | Root README, Step 2 |
| ReVeal train CodeT5 cache | `GRACE/output/local_full/reveal/embedding_cache/train/` | Root README, Step 4 |
| Query specs with CPG | `GRACE/data/specs/<dataset>_<split>_15arms.jsonl` | [B3 README](../B3s/B3/README.en.md), specs section |
| Frozen label table | `GRACE/output/frozen_inputs/inputs.parquet` | Root README, item 5.0 B |
| Qwen model on Kaggle | Notebook Output `qwen3coder30b-prepare-notebook` | Root README, item 5.1 |

## Step 1: build candidate pairs

Devign: rebuild the patched function from the fix commit of each vulnerable donor (download the patch from GitHub and apply the hunk at the C token level). A pair is kept only when the patched function equals a non-vulnerable donor.

```bash
python GRACE/B3s/B3/recover_train_patch_pairs.py --out GRACE/output/b3v2/recovery --patch-cache GRACE/output/b3v2/patch_cache
python GRACE/B3v2/build_pairs.py devign
```

ReVeal: the metadata has no commit, so each vulnerable donor is paired with the non-vulnerable donor chosen by GRACE's own retrieval (whitened CodeT5, top-50, top-5, then reranked by 0.7 Jaccard + 0.3 AST). These are similarity pairs, not verified patch pairs.

```bash
python GRACE/B3v2/build_pairs.py reveal
```

Output: `GRACE/output/b3v2/pairs/{devign,reveal}_pairs.jsonl` (219 and 1,522 pairs). The `Key difference` block of each pair is generated deterministically by [key_difference.py](key_difference.py) from the two functions and the commit message (when there is one), without the target function and without calling an LLM.

## Step 2: review the pairs

```bash
python GRACE/B3v2/review_sim.py devign
python GRACE/B3v2/review_sim.py reveal
```

Two independent reviews with two different sets of criteria. Review A checks that the two functions are the same function with a minimal difference. Review B checks that the change is security-relevant and goes in the fixing direction. A pair enters the pool only when both reviews approve it. The two reviewers are simulated by an AI assistant, and every record carries `"simulated_by_ai": true`, so they must not be described as a manual review.

Output: `GRACE/output/b3v2/pool/reviewed_<dataset>.jsonl` and `accepted_<dataset>.jsonl`. Devign has 91/219 pairs approved by both, ReVeal 237/1,522 after deduplication. After the length filter of step 3, the usable pool has 84 and 201 pairs ([report_facts.json](../../evaluating/results/pen1/report_facts.json), key `b3_pool`). Copies of the pair files are in [evidence/pairs](evidence/pairs).

## Step 3: build the prompts

```bash
python GRACE/B3v2/render_prompts.py devign validation
python GRACE/B3v2/render_prompts.py reveal validation
python GRACE/B3v2/render_prompts.py devign test
python GRACE/B3v2/render_prompts.py reveal test
```

For each target function, the pairs of the pool are ranked by the mean token Jaccard between the target and the two functions of the pair (no label is used), and the highest-ranked pair whose prompt fits the token budget without truncating the demos or the `Key difference` is chosen. The four arms of the same target use that same pair. Validation builds B3 and B3-nodiff, test builds all four arms. Output: `GRACE/output/b3v2/prompts/<arm>/<dataset>/<split>/prompts.jsonl` and `summary_<dataset>_<split>.json` (copies in [evidence/prompt_summaries](evidence/prompt_summaries)).

## Step 4: validation on Kaggle and threshold lock

Each bundle holds one arm, one split and one dataset, so the two datasets run in parallel in two GPU sessions. Build the validation bundles of B3 and B3-nodiff:

```bash
python GRACE/B3v2/build_bundle_v2.py B3 validation devign --owner <owner>
```

Repeat for `B3 reveal`, `B3-nodiff devign` and `B3-nodiff reveal`. The bundles are in `GRACE/output/b3v2/kaggle/<arm>/validation/<dataset>/` (`dataset/`, `kernel/`, `bundle_manifest.json`). Push them to Kaggle and download the output:

```bash
kaggle datasets create -p GRACE/output/b3v2/kaggle/B3/validation/devign/dataset
kaggle kernels push -p GRACE/output/b3v2/kaggle/B3/validation/devign/kernel --accelerator NvidiaTeslaT4
kaggle kernels status <owner>/grace-b3v2-b3-validation-devign
kaggle kernels output <owner>/grace-b3v2-b3-validation-devign -p GRACE/output/b3v2/results/B3/validation/devign
```

[kaggle_ops.py](kaggle_ops.py) wraps these three operations (`stage`, `status`, `fetch`), and [watch_jobs.sh](watch_jobs.sh) and [schedule_tests.py](schedule_tests.py) monitor and schedule several jobs. These scripts are tied to the Kaggle accounts and profile folders of the machine that ran them, so on another machine edit `ACCOUNTS` or use the `kaggle` commands above directly.

Lock the threshold once the validation output has a `status.json` that reports `complete`:

```bash
python GRACE/B3v2/lock_v2.py B3 devign --output GRACE/output/b3v2/results/B3/validation/devign/output --bundle-manifest GRACE/output/b3v2/kaggle/B3/validation/devign/bundle_manifest.json
```

Repeat for the three other groups. The threshold maximizes MCC on the 0.01–0.99 validation grid, ties go to the threshold closest to 0.50, and it is written to `GRACE/output/b3v2/thresholds_v2.json`, separate from `GRACE/thresholds.json` of the other arms. B3-swap and B3-flip inherit the B3 threshold of the same dataset. Locked thresholds: Devign B3 0.03, B3-nodiff 0.01, ReVeal B3 0.99, B3-nodiff 0.72 ([evidence/thresholds_v2.json](evidence/thresholds_v2.json)).

## Step 5: test on Kaggle

Build the test bundles only after the thresholds are locked. Each test bundle carries the threshold of its arm (or of B3 for B3-swap and B3-flip).

```bash
python GRACE/B3v2/build_bundle_v2.py B3 test devign --owner <owner>
```

Repeat for all four arms and both datasets (8 jobs), push them to Kaggle as in step 4 and download the output to `GRACE/output/b3v2/results/<arm>/test/<dataset>/`.

[lock_receipt_v2.json](lock_receipt_v2.json) records the SHA-256 of the pool, thresholds and bundles at lock time, before any test output was fetched. [kaggle_timeline_v2.json](kaggle_timeline_v2.json) records the timeline of the Kaggle jobs and checks the hashes of the 8 test outputs against the receipt.

## Step 6: bootstrap

Copy the test outputs and the thresholds into `evidence/` (keeping the layout `results/<arm>/test/<dataset>/output/`), then run:

```bash
python GRACE/B3v2/compute_b3_deltas.py
```

Or read directly from `GRACE/output/b3v2`:

```bash
python GRACE/B3v2/compute_b3_deltas.py --results GRACE/output/b3v2/results --lock GRACE/output/b3v2/thresholds_v2.json
```

The script also needs `GRACE/benchmarking/output/benchmark_results.json` (for B0, B1, B2) and `inputs.parquet`. The bootstrap is the same as in [compute_arm_deltas.py](../benchmarking/compute_arm_deltas.py): 5,000 draws, seed 20261117, resampling by commit group (Devign) or file group (ReVeal), paired. Output: [evidence/b3_deltas.json](evidence/b3_deltas.json), with AP, AUROC and MCC of each B3 arm and the deltas with 95% CIs for the pairs B3 − B2, B3 − B0, B3 − B1, B3-nodiff − B2, B3 − B3-nodiff, B3 − B3-swap and B3 − B3-flip.

## Files in this folder

| File | Role |
|---|---|
| [build_pairs.py](build_pairs.py) | Step 1, builds the candidate pairs |
| [key_difference.py](key_difference.py) | Deterministic `Key difference` block |
| [review_sim.py](review_sim.py) | Step 2, the two simulated reviews |
| [render_prompts.py](render_prompts.py) | Step 3, chooses the pair and builds the prompts |
| [build_bundle_v2.py](build_bundle_v2.py) | Steps 4–5, builds the Kaggle bundle of one arm/split/dataset |
| [lock_v2.py](lock_v2.py) | Step 4, locks the validation threshold |
| [kaggle_ops.py](kaggle_ops.py), [schedule_tests.py](schedule_tests.py), [watch_jobs.sh](watch_jobs.sh) | Push, monitor and fetch Kaggle jobs |
| [compute_b3_deltas.py](compute_b3_deltas.py) | Step 6, bootstrap |
| `evidence/` | Pool, prompt summaries, thresholds, test outputs and bootstrap results used in the thesis |
