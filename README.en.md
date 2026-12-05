<p align="center">
  <img src="REPORT-LATEX/UET_VNU_logo_highres.png" alt="Logo of VNU University of Engineering and Technology" width="140">
</p>

<h1 align="center">Reproduction and Evaluation of Source Code Vulnerability Detection with Large Language Models</h1>

<p align="center">
  Source repository of a full-time undergraduate thesis in Computer Science<br>
  VNU University of Engineering and Technology, Vietnam National University, Hanoi, 2026
</p>

<p align="center"><a href="README.md">Tiếng Việt</a> | <b>English</b></p>

## Overview

The thesis studies function-level vulnerability detection for C/C++ source code on the Devign and ReVeal datasets. The first part reproduces GRACE (Lu et al., 2024), which combines retrieved demonstrations, the code property graph (CPG) and in-context learning, on the open-source model Qwen3-Coder-30B-A3B-Instruct (Q4_K_M quantization), and then diagnoses the role of each component through the arms B0–B3 and their variants. The second part proposes LAVE, a logistic regression model that combines the 34 source-code features of SRC-34, the LLM prediction scores, the sensitivity of those scores to the demonstration label and their interaction products. LAVE is compared with the control model PQVE, which uses SRC-34 only, with the GRACE arms and with the supervised classifier SUP-LR, using a paired group bootstrap.

## Thesis information

| Item | Details |
|---|---|
| Title | Reproduction and Evaluation of Source Code Vulnerability Detection with Large Language Models (Vietnamese: Nghiên cứu tái lập và đánh giá về phát hiện lỗ hổng mã nguồn bằng mô hình ngôn ngữ lớn) |
| Student | Nguyễn Quang Dũng |
| Student ID | 23021497 |
| Class | QH-2023-I/CQ-I-CS3 |
| Major | Computer Science |
| Supervisor | Dr. Nguyễn Đại Thọ |
| Institution | VNU University of Engineering and Technology, Vietnam National University, Hanoi |
| Year | 2026 |
| LaTeX source of the thesis | [REPORT-LATEX/](REPORT-LATEX/) (main file [main.tex](REPORT-LATEX/main.tex)) |

The thesis is written in Vietnamese. This English README is a translation of [README.md](README.md). When the two differ, the Vietnamese version is authoritative.

## Contents

[Repository map](#repository-map) · [Environment](#general-environment-requirements) · [Two ways to run](#two-ways-to-run) · [I. GRACE](#i-original-grace-b2-reproducing-the-pipeline) · [II. LAVE](#ii-lave-logistic-model-p_post) · [III. PQVE](#iii-pqve-logistic-model-p_pre) · [IV. Evaluation](#iv-evaluation-and-benchmark-export) · [V. Results](#v-results) · [VI. LAVE without interaction products](#vi-lave-without-the-interaction-product-matrix) · [VII. Manifest](#vii-run-manifest) · [VIII. Complementarity](#viii-supervised-anchors-pqve-b2-and-routing) · [IX. SUP-LR](#ix-side-analysis-of-sup-lr) · [References and license](#references-and-license)

- [I. Original GRACE (B2): reproducing the pipeline](#i-original-grace-b2-reproducing-the-pipeline)
  - [Step 1: Download the datasets and normalize IDs](#step-1--download-the-datasets-and-normalize-ids) · [Step 2: Clean and freeze the donor bank](#step-2--clean-and-freeze-the-donor-bank) · [Step 3: Extract CPGs](#step-3--extract-cpgs-with-joern) · [Step 4: CodeT5 vectors](#step-4--build-codet5-vectors)
  - [Step 5: Run the GRACE diagnostic arms](#step-5-run-the-grace-diagnostic-arms) · [5.5 Benchmark and bootstrap between arms](#55-benchmark-the-arms-that-were-run) · [Order of the arms](#order-of-the-arms) · [Per-arm READMEs](#per-arm-readmes) · [Raw responses](#raw-responses-from-the-actual-arm-runs)
- [II. LAVE logistic model (P_post)](#ii-lave-logistic-model-p_post)
- [III. PQVE logistic model (P_pre)](#iii-pqve-logistic-model-p_pre)
- [IV. Evaluation and benchmark export](#iv-evaluation-and-benchmark-export) · [Descriptive numbers in the thesis](#descriptive-numbers-in-the-thesis)
- [V. Results](#v-results)
- [VI. LAVE without the interaction product matrix](#vi-lave-without-the-interaction-product-matrix)
- [VII. Run manifest](#vii-run-manifest)
- [VIII. Supervised anchors, PQVE-B2 and routing](#viii-supervised-anchors-pqve-b2-and-routing)
- [IX. Side analysis of SUP-LR](#ix-side-analysis-of-sup-lr)

## Repository map

| Directory | Role |
|---|---|
| [GRACE/](GRACE/README.en.md) | GRACE reproduction: shared code (`shared/`), notebooks and READMEs of each arm (`B0/`, `B1s/`, `B2s/`, `B3s/`), the rebuild of the B3 group (`B3v2/`), benchmark and bootstrap between arms (`benchmarking/`), raw records of the runs (`history/`) and the threshold registry (`thresholds.json`). |
| [LAVE/](LAVE/README.en.md) | The proposed model LAVE (P_post): trains the SUP views, computes static code features, aggregates LLM scores, builds the 149-column matrix, trains, scores the test split and the RQ2/RQ3 variants. |
| [PQVE/](PQVE/README.en.md) | The control model PQVE (P_pre), which uses only the 34 SRC-34 features. |
| [evaluating/](evaluating/README.en.md) | Pairwise comparisons on the test split (ΔAP, ΔAUROC, ΔMCC with a 95% bootstrap CI), export of `benchmark.json` and of the descriptive numbers of the thesis (`report_facts.py`). |
| [Complementarity/](Complementarity/README.en.md) | Supervised anchors (SUP-LR, SUP-MLP, SUP-METRIC), PQVE-B2, the repair–harm table, routing under an LLM call budget, and cost. |
| [LAVE_Ablations/](LAVE_Ablations/README.en.md) | Control model LAVE without the 102 interaction products (47-column model). |
| [LAVE_vs_SUP/](LAVE_vs_SUP/README.en.md) | Side analysis: LAVE against SUP-LR and SUP-MLP, and diagnostics of why SUP-LR beats B2. |
| [manifest/](manifest/README.en.md) | Run manifest: SHA-256 and size of the files behind the result tables, with the commit and the environment. |
| [REPORT-LATEX/](REPORT-LATEX/) | LaTeX source of the thesis, HTML diagrams ([diagrams/](REPORT-LATEX/diagrams/README.en.md)) and the PDF figures used in the thesis ([images/](REPORT-LATEX/images/README.en.md)). |

## General environment requirements

| Component | Requirement |
|---|---|
| Operating system | Linux x86_64. On Windows, run inside WSL (Ubuntu 24.04). |
| Python | 3.11. Libraries of the GRACE pipeline are pinned in [GRACE/shared/environment/requirements.txt](GRACE/shared/environment/requirements.txt), those of LAVE, PQVE and the evaluation in [LAVE/requirements.txt](LAVE/requirements.txt) and [PQVE/requirements.txt](PQVE/requirements.txt). |
| Java and Joern | Needed by Step 3 (CPG extraction). Joern lives in `.tools/joern` inside the repository and `JOERN_HOME` points to it. Joern does not run natively on Windows. |
| GPU for LLM inference | Kaggle Notebook with 2 x NVIDIA Tesla T4 (configuration recorded in [inference_runtime_lock.json](GRACE/shared/kaggle_workflow/inference_runtime_lock.json)), and a logged-in Kaggle CLI. |
| Disk space | About 8 GB free when downloading the packaged bundles from Google Drive (Part II, Section 0). |

Every command in this README runs from the repository root, written `<repo-root>` (the folder that holds this README after cloning).

## Two ways to run

1. **Rerun from scratch.** Go through Part I, Steps 1–4 (download the datasets, clean, extract CPGs, build CodeT5 vectors), Step 5 (build the bundles, run Qwen inference on Kaggle, lock the thresholds, run test for every arm), then Parts II–IV and the analyses. This route needs Joern, a Kaggle GPU and many GPU hours per arm.
2. **Use the packaged artifacts and records.** Download the Drive bundles (Part I, item 5.0 A or Part II, Section 0) to get the datasets, donor bank, CodeT5 caches and CPGs, build `inputs.parquet` with `GRACE/build_frozen_inputs.py`, then use the raw records in `GRACE/history/`, `GRACE/B2s/B2-nocpg/` and `GRACE/B3v2/evidence/` together with the benchmark files already in the repository to start from item 5.5 and Parts II–IV without calling the LLM again.

## I. Original GRACE (B2): reproducing the pipeline

This part lists every step needed to rebuild the GRACE B2 inputs from the original datasets. Every command runs in WSL (Ubuntu 24.04) from the repository root (`<repo-root>`), and Joern also runs in WSL. All output paths below live in the repository under `GRACE/output/`.

### Environment

- Python 3.11 and Linux x86_64 for the full pipeline. Joern needs Java and does not run natively on Windows.
- Install the pinned libraries: `python -m pip install -r GRACE/shared/environment/requirements.txt`.
- For Joern, install it in `.tools/joern` inside the repository and point `JOERN_HOME` to it when running in WSL.

### Step 1 — Download the datasets and normalize IDs

- **Required scripts:** [download_contract_data.py](GRACE/shared/download_contract_data.py), [evaluation_contract.yaml](GRACE/shared/evaluation_contract.yaml).

- **Commands** (from the repository root):

  ```bash
  python GRACE/shared/download_contract_data.py --dataset devign --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/devign/raw
  python GRACE/shared/download_contract_data.py --dataset reveal --contract GRACE/shared/evaluation_contract.yaml --out GRACE/output/local_full/reveal/raw
  ```

- **Output:** `GRACE/output/local_full/{devign,reveal}/raw/`, with `train.jsonl`, `validation.jsonl`, `test.jsonl` and `data_manifest.json` for each dataset. IDs are normalized as `devign:<split>:<source_id>` or `reveal:<split>:<row_index>`.

- **Prebuilt output:** the six dataset splits are in the Drive bundle [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5). Download [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) and the [SHA-256 manifest](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view). The bundle also holds the donor bank and the CodeT5 cache of Steps 2 and 4.

### Step 2 — Clean and freeze the donor bank

- **Required scripts:** [freeze_research_data.py](GRACE/freeze_research_data.py). The script uses the raw datasets of Step 1 and the train CPG of Step 3.

- **Command:** once the train CPG of both Devign and ReVeal exists (Step 3), run from the repository root:

  ```bash
  python GRACE/freeze_research_data.py
  ```

- **Output:** `GRACE/output/research_freeze_20261101/{devign,reveal}/` with the donor bank, the data of each split, manifests, statistics and near-duplicate flags. `GRACE/output/research_freeze_20261101/freeze_manifest.json` records the hashes of the script and the artifacts. Devign keeps **21,691/21,854** donors and ReVeal keeps **17,636/18,187** donors. Near-duplicates with token 3-gram Jaccard ≥ 0.9 are flagged for audit, not removed from the evaluation automatically.

- **Prebuilt output:** the frozen donor bank and the freeze evidence are in the Drive bundle [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5), downloaded through [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) and the [SHA-256 manifest](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view).

> **Dependency order:** although it is listed as Step 2 because of its role, the freeze script needs `cpg/train.jsonl`. The actual order is Step 1 → build the train CPG of Step 3 → run the Step 2 command → finish the remaining CPG splits if they are not done yet.

### Step 3 — Extract CPGs with Joern

- **Required scripts:** [prepare_joern_cpg.py](GRACE/shared/prepare_joern_cpg.py), [graph_extractor.py](GRACE/shared/graph_extractor.py). Joern and Java must be installed separately.

- **Commands** (Linux/WSL, from the repository root):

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

- **Output:** `GRACE/output/local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/{train,validation,test}.jsonl`, with checkpoints and audit information. Samples for which Joern builds no graph still get an error record for inspection. The script uses at most 10 workers.

- **Prebuilt output:** the six CPG JSONL files and their provenance are in the Drive bundle [cpg](https://drive.google.com/drive/folders/1TDHuPeGgRmYgMB9kTifNjCrrtYjBgBJx). Download [part001](https://drive.google.com/file/d/1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T/view), [part002](https://drive.google.com/file/d/1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw/view), [part003](https://drive.google.com/file/d/1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31/view), [part004](https://drive.google.com/file/d/1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm/view), [part005](https://drive.google.com/file/d/1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f/view) and the [SHA-256 manifest](https://drive.google.com/file/d/1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM/view).

### Step 4 — Build CodeT5 vectors

- **Required scripts:** [prepare_embedding_cache.py](GRACE/shared/prepare_embedding_cache.py), [embedding_engine.py](GRACE/shared/embedding_engine.py). The model `Salesforce/codet5-base` is pinned at revision `02cd2d31bb7c6d0e4d91156167b2de044989c733`. Vectors are float32, 768-dimensional, masked-mean pooled, with a maximum length of 512.

- **Commands** (from the repository root):

  ```bash
  python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/devign/raw --out GRACE/output/local_full/devign/embedding_cache --batch-size 64
  python GRACE/shared/prepare_embedding_cache.py --raw-dir GRACE/output/local_full/reveal/raw --out GRACE/output/local_full/reveal/embedding_cache --batch-size 64
  ```

- **Output:** `GRACE/output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/`. Each split has `vectors.npy` and a `manifest.json` that records the ID order and the code SHA-256. The prebuilt caches also include `import_provenance.json`.

- **Prebuilt output:** the six CodeT5 caches are packed in the Drive bundle [vector_embedding](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5), downloaded through [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view) and the [SHA-256 manifest](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view). A separate Kaggle helper for Devign validation/test ([script](GRACE/shared/embeddings/prepare_embedding_cache_devign_kaggle.py)) is verified against the package manifest and needs Linux and a GPU.

### Step 5: Run the GRACE diagnostic arms
#### 5.0 Prepare and check the shared inputs

Run once before building the bundle of any arm. The data stay outside Git, in `GRACE/output/` and `GRACE/data/`. Never put validation/test labels into a Kaggle bundle.

##### A. Restore the packaged outputs from Google Drive (if Steps 1–4 are not rerun)

- **Datasets, frozen donor bank and CodeT5 cache:** download the three parts and the SHA-256 manifest (links in Steps 1, 2 and 4) into `GRACE/output/downloads/vector_embedding`, then join and check them:

  ```bash
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir GRACE/output/downloads/vector_embedding
  ```

- **CPG of the six splits:** download the six parts and the `*.parts.json` file (links in Step 3) into `GRACE/output/downloads/cpg`, then run:

  ```bash
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir GRACE/output/downloads/cpg
  ```

- Unpack the archives into the directory tree given under **Output** in Steps 1–4 (list the files of the ZIP first), then confirm the internal manifests and the ID/code hashes.

##### B. Fix the local data tree

The following inputs must all exist under `GRACE/`. If one is missing or wrong, stop and restore the right artifact.

| Input | Standard location | Produced by |
|---|---|---|
| Raw datasets, six splits | `output/local_full/{devign,reveal}/raw/` | Step 1 |
| Freeze with donor bank, manifests and raw splits | `output/research_freeze_20261101/{devign,reveal}/` and `freeze_manifest.json` | Step 2, after the train CPG of Step 3 |
| CPG, six splits | `output/local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/` | Step 3 |
| CodeT5 embeddings | `output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/` | Step 4 |
| Frozen validation/test label table | `output/frozen_inputs/inputs.parquet` | Command below, after Step 2 |
| B2 spec/prompt cache of each split | `output/b2_frozen_donor/{devign,reveal}/{validation,test}/` | B2 notebook (item C) |

Build the frozen label table from the freeze, from the repository root:

```bash
python GRACE/build_frozen_inputs.py
```

- **Input:** `{split}_raw.jsonl` and `{split}_manifest.jsonl` in `GRACE/output/research_freeze_20261101/{devign,reveal}/`.
- **Output:** `GRACE/output/frozen_inputs/inputs.parquet` (10,011 rows, columns `id`, `dataset`, `split`, `target_label`, `group_id`). The file holds test labels, so it stays local. If it already exists, the script only checks that it matches and never overwrites it.
- **Used by:** the import of the validation output of each arm, item 5.5, and Parts II–IV.

Inputs specific to B3 (CPG specs, reviewed contrastive pool): [README of B3](GRACE/B3s/B3/README.en.md#building-the-contrastive-demo-pool).

##### C. Standard procedure for B2 and the arms that depend on B2

Run the B2 notebook once for each split, with retrieval directly from `output/research_freeze_20261101/<dataset>/donors.jsonl`. Output: `output/b2_frozen_donor/<dataset>/<split>/`, whose manifest must record a donor SHA-256 equal to the one in `freeze_manifest.json`. Do not rerun only the rows whose demo was removed, and do not use `b2_reconciled`. The arms that depend on B2 reuse these specs/prompts. A cache built from a different donor bank is rejected, and the whole split must then be rebuilt.

##### D. Checks before building a bundle

1. `freeze_manifest.json` matches the freeze files and the donor bank of both datasets.
2. Census of each split: Devign validation/test 2,732, ReVeal validation 2,273 and test 2,274.
3. B2: every prompt set matches its reference hash, 10,011 prompts in total over the four dataset/split groups.
4. B3: go through the specs/pool checklist in the [README of B3](GRACE/B3s/B3/README.en.md#building-the-contrastive-demo-pool).
5. Open the `01_build_bundles.ipynb` of the arm. If any check fails, stop and do not push the bundle to Kaggle.

#### Common procedure

Every arm runs in the same order: build the arm's own bundle → run inference on validation → lock the threshold locally → build the test bundle carrying the locked threshold → run inference on test. Never use the bundle of another arm instead. The arm READMEs listed below give the exact configuration, Kaggle commands and outputs of each arm.

##### 5.1 Prepare the inference model

- **Files:** [model download notebook](GRACE/shared/kaggle_model_setup/qwen3coder30b-prepare-notebook.ipynb), [the notebook on Kaggle](https://www.kaggle.com/code/quangdung1111/qwen3coder30b-prepare-notebook).
- **How to run:** open the Kaggle notebook, enable Internet, run the cells and save a version so that the model becomes a Notebook Output. Add that output as an input when running the kernel of each arm.
- **Output:** the notebook downloads `/kaggle/working/qwen_gguf/Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf`. After the version is saved, the file is mounted under `/kaggle/input/` of the inference kernel.
- **Prebuilt output:** [Notebook Output on Kaggle](https://www.kaggle.com/code/quangdung1111/qwen3coder30b-prepare-notebook). The source is `ggml-org/Qwen3-Coder-30B-A3B-Instruct-GGUF`, revision `0ca51122012fe4a20dc82988ee58780b008ce4e3`. Expected SHA-256: `f6050b4da22869aa3fb9d94bb3314e9fc5a027d4741c1f97761c387d6b2b2335`.

##### 5.2 Build the bundle of one arm and split

- **Files:** the [B2 bundle notebook](GRACE/B2s/B2/notebooks/01_build_bundles.ipynb) as an example. Every arm has a notebook with the same name in its `notebooks/` folder. The shared configuration checks are in [arms.yaml](GRACE/shared/diagnostic_kit/configs/arms.yaml) and [protocol.yaml](GRACE/shared/diagnostic_kit/configs/protocol.yaml). The README of the arm lists the freeze inputs, the donor/spec/prompt caches and the values to fill in.
- **How to run:** from the repository root, open `01_build_bundles.ipynb`, choose `SPLIT = 'validation'` or `SPLIT = 'test'`, fill in the input sources as described in the arm README and run every cell. For test, build the bundle only after the threshold lock of the dataset/arm/seed exists. B2 illustrates the procedure in the [README of B2](GRACE/B2s/B2/README.en.md).
- **Output:** the notebook creates `dataset/` (ZIP bundle and metadata) and `kernel/` (staged Kaggle notebook) in `GRACE/output/kaggle/<arm>/<split>/`. The bundle holds the raw prompts, a manifest, the runtime lock and the inference scripts. Specs and target labels stay local.
- **Prebuilt output:** links to existing datasets, if any, are given in the README of each arm. Example of a B2 input: [grace-b2-four-split-inputs-zip on Kaggle](https://www.kaggle.com/datasets/quangdung1111/grace-b2-four-split-inputs-zip). There is no single bundle shared by every arm.

##### 5.3 Run validation and lock the threshold

- **Files:** the [02_validation.ipynb of B2](GRACE/B2s/B2/notebooks/02_validation.ipynb) as an example, using the `02_validation.ipynb` of the arm in question. See the [03_lock_thresholds.py of B2](GRACE/B2s/B2/notebooks/03_lock_thresholds.py) for the procedure. Every arm has its own threshold lock script. The rules are described in [protocol.yaml](GRACE/shared/diagnostic_kit/configs/protocol.yaml) and inherited thresholds are declared in [arms.yaml](GRACE/shared/diagnostic_kit/configs/arms.yaml).
- **How to run:** push the validation kernel and the input bundle with the commands of the arm README, and run the full official validation. Download the Kaggle output into `GRACE/output/kaggle/<arm>/validation/`, then run the threshold lock script of the arm from the repository root. `tau` is chosen by MCC on the 0.01–0.99 grid, ties go to the threshold closest to 0.50, and an arm declared as inheriting must use the threshold of its parent arm. Do not build or run test before the lock succeeds.
- **Output:** Kaggle writes `output/seed_<seed>/<dataset>/validation/records.jsonl`, `run_manifest.json` and `status.json`. The local script updates [thresholds.json](GRACE/thresholds.json) and writes a receipt and metadata used to build the test bundle. The download folder and the exact Kaggle commands are in each arm README.
- **Prebuilt output:** the records of the runs are in `GRACE/history/` (see Raw responses below), and the locked thresholds are in [thresholds.json](GRACE/thresholds.json).

##### 5.4 Build the bundle and run test with the locked threshold

- **Files:** the same `01_build_bundles.ipynb` builds the test bundle and `04_test.ipynb` runs test. Example for B2: [test notebook](GRACE/B2s/B2/notebooks/04_test.ipynb). See the [README of B2](GRACE/B2s/B2/README.en.md) and the README of the arm to run.
- **How to run:** once validation is locked, set `SPLIT = 'test'` in the bundle notebook, run it again, and push the test kernel and the input bundle with the commands of the arm README. The locked prediction is `pred_locked = 1` when `s >= tau`. Never choose or adjust a threshold from test labels or test metrics.
- **Output:** download the Kaggle output into `GRACE/output/kaggle/<arm>/test/`. `status.json` must report `complete`, with complete records under `output/seed_<seed>/<dataset>/test/records.jsonl` and `run_manifest.json`. Metrics are computed locally by joining the records by ID with the frozen test labels.
- **Prebuilt output:** the test records of the runs (labels removed) are in `GRACE/history/`.

##### 5.5 Benchmark the arms that were run

- **Files:** [14-arm benchmark notebook](GRACE/benchmarking/benchmark_grace_arms.ipynb), [threshold registry](GRACE/benchmarking/thresholds.json), [dependency lock](GRACE/benchmarking/requirements-lock.txt), and the frozen label table `GRACE/output/frozen_inputs/inputs.parquet` built in item 5.0. `inputs.parquet` holds test labels, so it stays local and is not published. Raw records are read from [GRACE/history](GRACE/history/) by default.
- **How to run:** from the repository root. Install the dependencies if needed, open the notebook and choose **Run All** to run the setup cell, the 14 arm cells and the final cell in order:

  ```bash
  python -m pip install -r GRACE/benchmarking/requirements-lock.txt
  python -m pip install jupyterlab
  jupyter lab GRACE/benchmarking/benchmark_grace_arms.ipynb
  ```

  The default is `DATA_SOURCE = "history"`. To use new inference, place the records at `GRACE/benchmarking/output/{dataset}/{split}/{arm}/{seed}/records.jsonl` and set `DATA_SOURCE = "output"`. The notebook checks IDs/labels and the hash of the threshold registry, and uses the locked threshold whenever an entry exists, including B2-flip/B2-rep, which inherit B2. For B3-family arms without a lock in the registry, it states the threshold derived from validation. No threshold is chosen from test.
- **Output:** `GRACE/benchmarking/output/benchmark_results.json`, a JSON with metrics by arm/dataset/split/seed and the per-ID scores for Ext20. The metrics are AP, AUROC, MCC, balanced accuracy, precision, recall, F1, Brier, NLL and the confusion counts. The notebook does not compute bootstrap CIs, McNemar or Holm.
- **Prebuilt output:** [benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json) with 14 arms/68 groups. The per-ID test predictions in the JSON have no labels, and the aggregate metrics were computed with the frozen labels kept locally. If the artifact is missing from the checkout, rerun the notebook once `inputs.parquet` exists (item 5.0). The [threshold registry](GRACE/benchmarking/thresholds.json) is packaged with the notebook.
- **Deltas between arms:** from the repository root, once `benchmark_results.json` exists:

  ```bash
  python GRACE/benchmarking/compute_arm_deltas.py
  ```

  Input: `benchmark_results.json` and `inputs.parquet`. Output: `GRACE/benchmarking/output/arm_deltas.json` (ΔAP/ΔAUROC/ΔMCC with 95% CIs for 9 arm pairs, and the prediction change rate of B2-flip and B2-rep against B2). Already in the repository.

- **Delta B2 − B2-nocpg and comparison with constant classifiers (RQ1):** run after the command above. It also needs the records and thresholds of B2-nocpg in [GRACE/B2s/B2-nocpg](GRACE/B2s/B2-nocpg/README.en.md) (already in the repository):

  ```bash
  python GRACE/benchmarking/compute_constant_nocpg.py
  ```

  Output: `GRACE/benchmarking/output/constant_nocpg_deltas.json` (B2 − B2-nocpg, and B2 and B0 against the always-vulnerable and always-non-vulnerable classifiers, with the same bootstrap as above). Already in the repository.

- **Deltas of the B3 group (RQ5):** the B3 numbers of the thesis come from the rebuilt contrastive pair pool in [GRACE/B3v2](GRACE/B3v2/README.en.md), not from the B3 rows of `benchmark_results.json` (those belong to the old B3 run with a single fixed pair). Run:

  ```bash
  python GRACE/B3v2/compute_b3_deltas.py
  ```

  Output: [GRACE/B3v2/evidence/b3_deltas.json](GRACE/B3v2/evidence/b3_deltas.json), with the test metrics of the four B3 arms and their deltas with B0, B1, B2 and between the B3 variants. Already in the repository.

#### Order of the arms

Run the arms in the order below. Every arm still has its own four steps: build bundle → validation → threshold lock → test.

1. **B2 first, then the B2 variants.** Build the prompt cache by retrieval directly from the frozen donor bank, then run validation, lock the B2 threshold and run test. B2 depends on no prediction or inference output of another arm. B2-nolabel, B2-labelonly, B2-rand, B2-flip and B2-rep take the B2 prompts/specs as input, and B2-rand also draws random donors from the same frozen donor bank. B2-flip and B2-rep inherit the B2 threshold, so their test bundles are built only after the B2 threshold is locked.
2. **B0.** Independent of the predictions and inference caches of the other arms, it only needs the frozen datasets. It can run after B2 as suggested.
3. **B1, then B1-full and B1-shuf.** The B1 arms take query specs/CPGs from the B2 cache but do not use the B2 predictions. B1-shuf also needs the B1 prompts and the frozen donor bank to pick replacement graphs, so run B1 before B1-shuf.
4. **B3, then B3-nodiff, B3-swap and B3-flip.** This group depends on no inference output of B0/B1/B2. It needs the CPG query specs and the reviewed contrastive pool described in the B3 README. B3-swap and B3-flip use the same pool/prompts as B3 and inherit the B3 threshold, so lock B3 on validation before building their test bundles. B3-nodiff uses a single-pair pool locked separately by the B3 procedure. The B3 results used in the thesis come from the rebuilt pool and the rerun of all four arms described in [GRACE/B3v2/README.en.md](GRACE/B3v2/README.en.md). To reproduce the numbers of the thesis, run the B3 group with that README instead of the old B3 procedure.
5. **B2-nocpg (run later, for RQ1).** It uses the B2 prompt of each ID with only the node and edge block of the target CPG removed, and locks its own threshold. Instructions are in [GRACE/B2s/B2-nocpg/README.en.md](GRACE/B2s/B2-nocpg/README.en.md).

Within each group, only the dependencies above force an arm to wait for the output or threshold of its parent. Test metrics are never used to build or choose prompts.

#### Per-arm READMEs

| Group | Instructions |
|---|---|
| B0 | [B0](GRACE/B0/README.en.md) |
| B1 | [B1](GRACE/B1s/B1/README.en.md), [B1-full](GRACE/B1s/B1-full/README.en.md), [B1-shuf](GRACE/B1s/B1-shuf/README.en.md) |
| B2 | [B2](GRACE/B2s/B2/README.en.md), [B2-flip](GRACE/B2s/B2-flip/README.en.md), [B2-rep](GRACE/B2s/B2-rep/README.en.md), [B2-rand](GRACE/B2s/B2-rand/README.en.md), [B2-nolabel](GRACE/B2s/B2-nolabel/README.en.md), [B2-labelonly](GRACE/B2s/B2-labelonly/README.en.md), [B2-nocpg](GRACE/B2s/B2-nocpg/README.en.md) |
| B3 (run used in the thesis) | [B3 v2: pool, prompts, Kaggle and bootstrap for all four arms](GRACE/B3v2/README.en.md) |
| B3 (old run, one fixed pair) | [B3](GRACE/B3s/B3/README.en.md), [B3-nodiff](GRACE/B3s/B3-nodiff/README.en.md), [B3-swap](GRACE/B3s/B3-swap/README.en.md), [B3-flip](GRACE/B3s/B3-flip/README.en.md) |

#### Raw responses from the actual arm runs

The raw records are kept in [`GRACE/history/`](GRACE/history/) with the layout:

```text
GRACE/history/{dataset}/{split}/{arm}/{seed}/records.jsonl
```

The folder holds 72 `records.jsonl` files from the selected runs: 11 main arms and 4 B3 arms, covering Devign/ReVeal, validation/test, seed 42 and the seeds 42/43/44 of B1-shuf and B2-rand. B3-swap and B3-flip have test only. Example: [B2 Devign validation seed 42](GRACE/history/devign/validation/B2/42/records.jsonl).

The full mapping of each file to arm/dataset/split/seed and its source run is in the [GRACE README, Raw inference records for Ext20](GRACE/README.en.md#raw-inference-records-for-ext20). The history records keep the raw content unchanged. Metric tables do not replace the raw responses.

**Test labels:** the test files in `GRACE/history/` have their top-level `label` field removed for publication. The full version and the label table `inputs.parquet` are kept locally. The test source links in the provenance table also point to the unlabeled versions.

## II. LAVE logistic model (P_post)

Logistic regression on 149 inputs: 34 SRC-34 + 10 LLM scores + 3 prompt signals + 102 interaction products. Details of each step are in [LAVE/README.en.md](LAVE/README.en.md). Run in WSL (Ubuntu 24.04) from the repository root, with Python 3.11:

```bash
cd <repo-root>
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r LAVE/requirements.txt
```

### 0. Prepare the Part I data (skip if Part I, Steps 1–4 are done)

The Part I data must be at the locations below (they are not in Git). If Part I was not run, download them from Drive:

| Bundle | Drive link | Contents | Download / unpacked |
|---|---|---|---|
| `vector_embedding` | [folder](https://drive.google.com/drive/folders/10uDqghAuyEjgBUvSsCtH_Ywb9GbjCTb5): [part001](https://drive.google.com/file/d/1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH/view), [part002](https://drive.google.com/file/d/1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq/view), [part003](https://drive.google.com/file/d/1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-/view), [manifest](https://drive.google.com/file/d/1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO/view) | 6 raw splits, 6 CodeT5 caches, donor bank and freeze evidence | 203 MB / 0.4 GB |
| `cpg` | [folder](https://drive.google.com/drive/folders/1TDHuPeGgRmYgMB9kTifNjCrrtYjBgBJx): [part001](https://drive.google.com/file/d/1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T/view), [part002](https://drive.google.com/file/d/1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw/view), [part003](https://drive.google.com/file/d/1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31/view), [part004](https://drive.google.com/file/d/1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm/view), [part005](https://drive.google.com/file/d/1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f/view), [manifest](https://drive.google.com/file/d/1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM/view) | 6 CPG JSONL files (needed by the freeze step) and provenance | 470 MB / 6.7 GB |

About 8 GB of free space and `curl` are needed:

```bash
dl=GRACE/output/downloads
mkdir -p "$dl/vector_embedding" "$dl/cpg"
while read -r dir name id; do
  curl -L -o "$dl/$dir/$name" "https://drive.usercontent.google.com/download?id=$id&export=download&confirm=t"
done <<'EOF'
vector_embedding GRACE_B2_vector_embedding_bundle.zip.parts.json 1VXTnGq04Sqgj-eSD9HegwRaVXzClhQOO
vector_embedding GRACE_B2_vector_embedding_bundle.zip.part001 1pcuFB6KF-GE5PBdzuwphOpzZzsyDPxAH
vector_embedding GRACE_B2_vector_embedding_bundle.zip.part002 1J6iZPtCgwm3QHMNL9GrtAl_yg03RwhGq
vector_embedding GRACE_B2_vector_embedding_bundle.zip.part003 1mVbA2wYUAq6MjZhMISQSc98GCvqovTP-
cpg GRACE_B2_cpg_bundle.zip.parts.json 1pF3xnCGrc1K9L3HFDhOm9fL9fZEGpldM
cpg GRACE_B2_cpg_bundle.zip.part001 1CY7f-Cqw7rToqjqBaO7Y8fr2euQ5J57T
cpg GRACE_B2_cpg_bundle.zip.part002 1rwAGbpRvTIIb4zkAGPrOkFfq7RipFRmw
cpg GRACE_B2_cpg_bundle.zip.part003 1mjRjDv6ZOIdwxtpE_oAgeRZw-rDTXT31
cpg GRACE_B2_cpg_bundle.zip.part004 1YYR6hxYAV94dDrZZlI8m81CtcmnGMBtm
cpg GRACE_B2_cpg_bundle.zip.part005 1k5z2xG3qw9Ys_mLeTQoilhN_Ee90i_6f
EOF
```

Join the parts, unpack them into the right tree and build the freeze:

```bash
for name in vector_embedding cpg; do
  python3 GRACE/shared/bundle_tools/join_bundle_parts.py --parts-dir "GRACE/output/downloads/$name"
done
python3 GRACE/shared/bundle_tools/place_bundles.py   --vector-zip GRACE/output/downloads/vector_embedding/GRACE_B2_vector_embedding_bundle.zip   --cpg-zip GRACE/output/downloads/cpg/GRACE_B2_cpg_bundle.zip
python3 GRACE/freeze_research_data.py
python3 GRACE/build_frozen_inputs.py
```

The results are under `GRACE/output/`:

| Directory | Contents | From |
|---|---|---|
| `local_full/{devign,reveal}/raw/` | `train/validation/test.jsonl`, `data_manifest.json` | Part I, Step 1 (bundle `vector_embedding`) |
| `local_full/{devign,reveal}/embedding_cache/{split}/` | `vectors.npy`, `manifest.json`, `import_provenance.json` | Part I, Step 4 (bundle `vector_embedding`) |
| `local_full/cpg_recovered_joern_final_20261031/{devign,reveal}/cpg/` | `{split}.jsonl` | Part I, Step 3 (bundle `cpg`) |
| `local_full/donor_bank/` | `*_new_bank.jsonl`, `freeze_evidence/` (including the reference `freeze_manifest.json`) | bundle `vector_embedding` |
| `research_freeze_20261101/` | `{devign,reveal}/{split}_raw.jsonl`, `{split}_manifest.jsonl`, `donors.jsonl`, `near_pairs.jsonl`, `stats.json` and `freeze_manifest.json` | Part I, Step 2 (`freeze_research_data.py`) |
| `frozen_inputs/inputs.parquet` | `id`, `dataset`, `split`, `target_label`, `group_id` of validation/test | Part I, item 5.0 B (`build_frozen_inputs.py`) |

Quick data check: `python LAVE/step1_train_sup.py --prepare-only`.

### 1. Build the input files

- **Input:**
  - The freeze `GRACE/output/research_freeze_20261101` (Part I, Step 2) and the CodeT5 cache `GRACE/output/local_full/{devign,reveal}/embedding_cache/` (Part I, Step 4).
  - [GRACE/benchmarking/output/benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json) (Part I, Step 5.5).
- **Commands:**

  ```bash
  python LAVE/step1_train_sup.py --output-root LAVE/output/sup_predictions
  python LAVE/step2_compute_source_metrics.py --output-dir LAVE/output/static_metrics
  python LAVE/step3_aggregate_llm_scores.py --benchmark-results GRACE/benchmarking/output/benchmark_results.json --output-dir LAVE/output/llm_10
  python LAVE/step4_build_interaction_matrix.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --llm-dir LAVE/output/llm_10 --output-dir LAVE/output/matrices
  python LAVE/verify_lave_inputs.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --llm-dir LAVE/output/llm_10 --benchmark-results GRACE/benchmarking/output/benchmark_results.json --matrix-dir LAVE/output/matrices --output LAVE/output/verification.json
  ```

- **Output:**
  - `LAVE/input/sup_inputs/`: lock and CodeT5 NPZ files.
  - `LAVE/output/sup_predictions/{devign,reveal}/sup_{validation,test}.npz`: 8 SUP/gate columns.
  - `LAVE/output/static_metrics/*_static_metrics.csv`: 26 static code features.
  - `LAVE/output/llm_10/*_llm_10.csv`: 10 LLM scores.
  - `LAVE/output/matrices/{devign,reveal}_{validation,test}_lave_raw47.npz`, `_lave_149.npz`, `*_validation_scalers.json`, `manifest.json`.
  - `LAVE/output/verification.json`.

### 2. Train LAVE

- **Input:** `LAVE/output/matrices/*_validation_lave_raw47.npz` and the label table `inputs.parquet` (path `GRACE/output/frozen_inputs/inputs.parquet`).
- **Command:**

  ```bash
  python LAVE/step6_train_lave.py --matrix-dir LAVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --output LAVE/output/model/lave_weights.npz
  ```

- **Output:** `LAVE/output/model/lave_weights.npz` (with the MCC threshold from the model's OOF predictions) and `lave_weights.json`.
- **Option:** `--interaction-penalty` (default 1.0).

### 3. Score the test split

- **Input:** `LAVE/output/model/lave_weights.npz`, `LAVE/output/matrices/*_test_lave_raw47.npz`, [GRACE/benchmarking/output/benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json).
- **Command:**

  ```bash
  python LAVE/step7_score_test.py --weights LAVE/output/model/lave_weights.npz --matrix-dir LAVE/output/matrices --benchmark-results GRACE/benchmarking/output/benchmark_results.json --output-dir LAVE/output/test
  ```

- **Output:** `LAVE/output/test/frozen_test_predictions.csv` (P_post, B2, B0) and `score_lock.json`.

### 4. Score the RQ2/RQ3 variants

- **Input:** `LAVE/output/matrices`, `inputs.parquet`, `LAVE/output/test` (Section 3). RQ3 also needs `GRACE/B2s/B2-nocpg/` (Qwen validation/test output of B2 without the CPG, already in the repository).
- **Commands:**

  ```bash
  for v in rq2_no_b2_flip_cue:RQ2_no_B2_flip_cue rq2_no_b2_nolabel_cue:RQ2_no_B2_nolabel_cue rq2_no_b2_rand_mean:RQ2_no_B2_rand_mean rq3_b2_replaced_by_nocpg:RQ3_B2_replaced_by_B2_nocpg; do
    python LAVE/step8_${v%%:*}.py --matrix-dir LAVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --step7-dir LAVE/output/test --output-dir LAVE/output/rq23/${v##*:}
  done
  ```

- **Output:** `LAVE/output/rq23/<variant>/frozen_predictions.csv` and `score_lock.json`.

## III. PQVE logistic model (P_pre)

Logistic regression on the 34 SRC-34 features, reusing the output of Steps 1 and 2 of Part II, Section 1. Details are in [PQVE/README.en.md](PQVE/README.en.md). The environment is the same as in Part II.

### 1. Build the 34-column matrix

- **Input:** `LAVE/output/sup_predictions/` and `LAVE/output/static_metrics/` (Part II, Section 1).
- **Commands:**

  ```bash
  python PQVE/step4_build_src34_matrix.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --output-dir PQVE/output/matrices
  python PQVE/verify_pqve_inputs.py --sup-dir LAVE/output/sup_predictions --metrics-dir LAVE/output/static_metrics --matrix-dir PQVE/output/matrices --lave-matrix-dir LAVE/output/matrices --output PQVE/output/verification.json
  ```

- **Output:** `PQVE/output/matrices/{devign,reveal}_{validation,test}_pqve_34.npz`, `manifest.json`, `PQVE/output/verification.json`.

### 2. Train PQVE

- **Input:** `PQVE/output/matrices/*_validation_pqve_34.npz` and `inputs.parquet`.
- **Command:**

  ```bash
  python PQVE/step6_train_pqve.py --matrix-dir PQVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --output PQVE/output/model/pqve_weights.npz
  ```

- **Output:** `PQVE/output/model/pqve_weights.npz`.

### 3. Score the test split

- **Input:** `PQVE/output/model/pqve_weights.npz`, `PQVE/output/matrices/*_test_pqve_34.npz`, `inputs.parquet`.
- **Command:**

  ```bash
  python PQVE/step7_evaluate_test.py --weights PQVE/output/model/pqve_weights.npz --matrix-dir PQVE/output/matrices --labels GRACE/output/frozen_inputs/inputs.parquet --output-dir PQVE/output/test
  ```

- **Output:** `PQVE/output/test/frozen_test_predictions.csv`, `score_lock.json`, `test_metrics.json`.

## IV. Evaluation and benchmark export

Computes AP/AUROC/MCC and Δ with 95% CIs for each pair of models. Run after Parts II and III. Details are in [evaluating/README.en.md](evaluating/README.en.md).

- **Input:**
  - `LAVE/output/test` (Part II, Section 3) and `LAVE/output/rq23` (Part II, Section 4).
  - `LAVE/output/model/lave_weights.npz` (Part II, Section 2), `PQVE/output/test` and `PQVE/output/model/pqve_weights.npz` (Part III), [thresholds.json](GRACE/benchmarking/thresholds.json).
  - `inputs.parquet`.
- **Command:**

  ```bash
  bash evaluating/run_all.sh pen1
  ```

- **Output:** `evaluating/results/pen1/` (one JSON per comparison and `summary.md`) and `evaluating/results/pen1/benchmark.json`.

### Descriptive numbers in the thesis

The descriptive numbers that no other evaluation script produces (size and positive rate of each split before and after cleaning, number of pairs in the B3 pool, positive prediction rate at threshold 0.5 of B1, B2 and B3, validation AUROC of the SUP models, the example `devign:test:21385` of Figure 4.1, and the locked $C$ and threshold of LAVE and PQVE) are recomputed from files of the repository by [evaluating/report_facts.py](evaluating/report_facts.py). Run after Parts II and III, once [GRACE/B3v2/evidence](GRACE/B3v2/evidence) exists:

```bash
python evaluating/report_facts.py
```

- **Input:** `inputs.parquet`, the freeze in `GRACE/output/research_freeze_20261101/`, `GRACE/B3v2/evidence/`, and the outputs of LAVE and PQVE.
- **Output:** [evaluating/results/pen1/report_facts.json](evaluating/results/pen1/report_facts.json). Already in the repository.

## V. Results

The numbers below come from the benchmark files produced by the code of each step, inside the project folder.

### 1. Benchmark of the arms

- **File:** [GRACE/benchmarking/output/benchmark_results.json](GRACE/benchmarking/output/benchmark_results.json), produced by the [benchmark notebook](GRACE/benchmarking/benchmark_grace_arms.ipynb) (Part I, Step 5.5).
- **Test split.** MCC at the threshold of each arm in [thresholds.json](GRACE/benchmarking/thresholds.json): B2 at its registered threshold, B0 and B1 at the thresholds recalibrated afterwards on the full validation split.

| Arm | Devign AP | Devign AUROC | Devign MCC | ReVeal AP | ReVeal AUROC | ReVeal MCC |
|---|---|---|---|---|---|---|
| B0 | 0.5153 | 0.5405 | 0.0922 | 0.1260 | 0.5740 | 0.0874 |
| B1 | 0.5023 | 0.5335 | 0.0788 | 0.1238 | 0.5841 | 0.0523 |
| B1-full | 0.4979 | 0.5311 | 0.0696 | 0.1227 | 0.5782 | 0.0849 |
| B1-shuf (seed 42) | 0.5079 | 0.5431 | 0.0847 | 0.1238 | 0.5777 | 0.0378 |
| B1-shuf (seed 43) | 0.4988 | 0.5343 | 0.0497 | 0.1228 | 0.5798 | 0.0945 |
| B1-shuf (seed 44) | 0.5002 | 0.5351 | 0.0661 | 0.1185 | 0.5683 | 0.0604 |
| B2 | 0.4856 | 0.5305 | 0.0597 | 0.1221 | 0.5662 | 0.0645 |
| B2-flip | 0.4857 | 0.5240 | 0.0337 | 0.1051 | 0.5261 | 0.0372 |
| B2-labelonly | 0.5132 | 0.5462 | 0.0849 | 0.1308 | 0.6005 | 0.1199 |
| B2-nolabel | 0.4856 | 0.5269 | 0.0518 | 0.1219 | 0.5721 | 0.0835 |
| B2-rand (seed 42) | 0.4961 | 0.5318 | 0.0343 | 0.1227 | 0.5805 | 0.0453 |
| B2-rand (seed 43) | 0.4980 | 0.5336 | 0.0664 | 0.1235 | 0.5747 | 0.0596 |
| B2-rand (seed 44) | 0.5006 | 0.5327 | 0.0589 | 0.1235 | 0.5748 | 0.0665 |
| B2-rep | 0.4856 | 0.5305 | 0.0597 | 0.1221 | 0.5662 | 0.0645 |
| B3 | 0.5024 | 0.5351 | 0.0735 | 0.1130 | 0.5292 | 0.0400 |
| B3-nodiff | 0.5007 | 0.5359 | 0.0530 | 0.1189 | 0.5572 | 0.0603 |
| B3-swap | 0.5048 | 0.5328 | 0.0728 | 0.1208 | 0.5613 | 0.0752 |
| B3-flip | 0.5095 | 0.5389 | 0.0880 | 0.1224 | 0.5644 | 0.0767 |

The four rows B3, B3-nodiff, B3-swap and B3-flip above belong to the old B3 run stored in `benchmark_results.json`. The B3 numbers used in the thesis come from [GRACE/B3v2/evidence/b3_deltas.json](GRACE/B3v2/evidence/b3_deltas.json) (see [GRACE/B3v2/README.en.md](GRACE/B3v2/README.en.md)).

### 2. Deltas between arms

- **File:** [GRACE/benchmarking/output/arm_deltas.json](GRACE/benchmarking/output/arm_deltas.json), produced by [compute_arm_deltas.py](GRACE/benchmarking/compute_arm_deltas.py) (Part I, Step 5.5).
- **Δ = M(A) − M(B)** on the test split, 95% CI from a paired group bootstrap (5,000 draws, seed 20261117).

| Comparison (A − B) | Dataset | ΔAP [95% CI] | ΔAUROC [95% CI] | ΔMCC [95% CI] |
|---|---|---|---|---|
| B2 − B0 | devign | −0.0297 [−0.0489; −0.0101] | −0.0100 [−0.0280; +0.0078] | −0.0325 [−0.0750; +0.0106] |
| B2 − B0 | reveal | −0.0039 [−0.0188; +0.0089] | −0.0079 [−0.0357; +0.0183] | −0.0229 [−0.0630; +0.0153] |
| B2 − B2-rand (seed 42) | devign | −0.0105 [−0.0256; +0.0054] | −0.0013 [−0.0158; +0.0140] | +0.0254 [−0.0152; +0.0673] |
| B2 − B2-rand (seed 42) | reveal | −0.0006 [−0.0126; +0.0106] | −0.0143 [−0.0352; +0.0064] | +0.0192 [−0.0299; +0.0675] |
| B2-nolabel − B1 | devign | −0.0167 [−0.0298; −0.0033] | −0.0066 [−0.0183; +0.0052] | −0.0270 [−0.0587; +0.0058] |
| B2-nolabel − B1 | reveal | −0.0020 [−0.0111; +0.0077] | −0.0120 [−0.0288; +0.0049] | +0.0312 [−0.0130; +0.0755] |
| B2-labelonly − B1 | devign | +0.0109 [+0.0028; +0.0185] | +0.0128 [+0.0050; +0.0204] | +0.0061 [−0.0235; +0.0366] |
| B2-labelonly − B1 | reveal | +0.0070 [+0.0008; +0.0138] | +0.0165 [+0.0041; +0.0294] | +0.0676 [+0.0251; +0.1085] |
| B2-labelonly − B2 | devign | +0.0276 [+0.0078; +0.0466] | +0.0158 [−0.0024; +0.0345] | +0.0251 [−0.0229; +0.0738] |
| B2-labelonly − B2 | reveal | +0.0087 [−0.0051; +0.0231] | +0.0344 [+0.0103; +0.0588] | +0.0554 [+0.0209; +0.0911] |
| B1 − B0 | devign | −0.0130 [−0.0277; +0.0023] | −0.0070 [−0.0197; +0.0057] | −0.0134 [−0.0459; +0.0183] |
| B1 − B0 | reveal | −0.0021 [−0.0121; +0.0059] | +0.0101 [−0.0092; +0.0287] | −0.0351 [−0.0743; +0.0014] |
| B1 − B1-shuf (seed 42) | devign | −0.0056 [−0.0223; +0.0114] | −0.0096 [−0.0233; +0.0041] | −0.0060 [−0.0426; +0.0322] |
| B1 − B1-shuf (seed 42) | reveal | +0.0000 [−0.0122; +0.0141] | +0.0064 [−0.0161; +0.0296] | +0.0145 [−0.0250; +0.0559] |
| B1-full − B1 | devign | −0.0044 [−0.0115; +0.0028] | −0.0024 [−0.0087; +0.0039] | −0.0092 [−0.0329; +0.0146] |
| B1-full − B1 | reveal | −0.0011 [−0.0065; +0.0041] | −0.0059 [−0.0146; +0.0033] | +0.0326 [−0.0109; +0.0772] |
| B2 − B1 | devign | −0.0167 [−0.0328; −0.0006] | −0.0030 [−0.0186; +0.0122] | −0.0191 [−0.0605; +0.0227] |
| B2 − B1 | reveal | −0.0018 [−0.0139; +0.0103] | −0.0179 [−0.0400; +0.0041] | +0.0121 [−0.0339; +0.0568] |

Share of predictions that change against B2 at the locked B2 threshold:

| Dataset | B2 threshold | B2-flip changed predictions | B2-rep changed predictions | Δ change rate (percentage points) [95% CI] |
|---|---|---|---|---|
| devign | 0.70 | 554 (20.28%) | 0 (0.00%) | +20.28 [+18.75; +21.76] |
| reveal | 0.12 | 243 (10.69%) | 0 (0.00%) | +10.69 [+9.15; +12.25] |

### 3. Benchmark of LAVE and PQVE

- **File:** [evaluating/results/pen1/benchmark.json](evaluating/results/pen1/benchmark.json) (LAVE, PQVE, B2, B0, SUP-LR, Part IV) and [PQVE/output/test/test_metrics.json](PQVE/output/test/test_metrics.json) (PQVE, Part III, Section 3).
- **Test split.** MCC of each model at its own threshold: LAVE and PQVE at the MCC-maximizing threshold on their own OOF validation predictions, B2 and B0 at the thresholds of [thresholds.json](GRACE/benchmarking/thresholds.json).

| Model | Devign AP | Devign AUROC | Devign MCC | ReVeal AP | ReVeal AUROC | ReVeal MCC |
|---|---|---|---|---|---|---|
| LAVE (P_post) | 0.6998 | 0.7353 | 0.3425 | 0.4664 | 0.8107 | 0.4068 |
| PQVE (P_pre) | 0.6849 | 0.7123 | 0.2813 | 0.3369 | 0.7839 | 0.3368 |
| B2 | 0.4856 | 0.5305 | 0.0597 | 0.1221 | 0.5662 | 0.0645 |
| B0 | 0.5153 | 0.5405 | 0.0922 | 0.1260 | 0.5740 | 0.0874 |
| SUP-LR | 0.6332 | 0.6563 | 0.2022 | 0.2679 | 0.7433 | 0.2396 |

### 4. Pairwise comparisons and contribution of each LAVE component

- **File:** [evaluating/results/pen1/benchmark.json](evaluating/results/pen1/benchmark.json) (all comparisons), the result of each comparison in [model_comparison/](evaluating/results/pen1/model_comparison) and [ablation_rq2_rq4/](evaluating/results/pen1/ablation_rq2_rq4), and the summary tables in `summary.md` of the same folders.
- **Δ = M(A) − M(B)** on the test split, 95% CI from a paired group bootstrap (5,000 draws, seed 20261117), MCC of each model at its own threshold.

#### 4.1. Pairwise comparisons between LAVE, PQVE, B2, B0 and SUP-LR

SUP-LR: logistic regression on frozen CodeT5 embeddings (the first of the 8 SUP columns of LAVE, fitted on the donor bank), with the threshold chosen on validation.

| Comparison (A − B) | Dataset | ΔAP [95% CI] | ΔAUROC [95% CI] | ΔMCC [95% CI] |
|---|---|---|---|---|
| LAVE − PQVE | devign | +0.0149 [−0.0027; +0.0327] | +0.0230 [+0.0099; +0.0367] | +0.0613 [+0.0275; +0.0941] |
| LAVE − PQVE | reveal | +0.1295 [+0.0833; +0.1713] | +0.0267 [+0.0066; +0.0467] | +0.0701 [+0.0227; +0.1174] |
| LAVE − B2 | devign | +0.2142 [+0.1747; +0.2530] | +0.2048 [+0.1678; +0.2437] | +0.2828 [+0.2190; +0.3484] |
| LAVE − B2 | reveal | +0.3443 [+0.2726; +0.4119] | +0.2445 [+0.1903; +0.2989] | +0.3423 [+0.2640; +0.4214] |
| LAVE − B0 | devign | +0.1845 [+0.1446; +0.2237] | +0.1948 [+0.1585; +0.2317] | +0.2504 [+0.1889; +0.3114] |
| LAVE − B0 | reveal | +0.3405 [+0.2672; +0.4089] | +0.2366 [+0.1798; +0.2914] | +0.3194 [+0.2339; +0.4024] |
| PQVE − B2 | devign | +0.1994 [+0.1588; +0.2391] | +0.1818 [+0.1423; +0.2232] | +0.2215 [+0.1580; +0.2878] |
| PQVE − B2 | reveal | +0.2148 [+0.1580; +0.2764] | +0.2178 [+0.1645; +0.2700] | +0.2723 [+0.2034; +0.3433] |
| PQVE − B0 | devign | +0.1696 [+0.1313; +0.2076] | +0.1718 [+0.1347; +0.2096] | +0.1891 [+0.1305; +0.2493] |
| PQVE − B0 | reveal | +0.2110 [+0.1535; +0.2707] | +0.2099 [+0.1551; +0.2636] | +0.2493 [+0.1760; +0.3228] |
| B2 − B0 | devign | −0.0297 [−0.0489; −0.0101] | −0.0100 [−0.0280; +0.0078] | −0.0325 [−0.0750; +0.0106] |
| B2 − B0 | reveal | −0.0039 [−0.0188; +0.0089] | −0.0079 [−0.0357; +0.0183] | −0.0229 [−0.0630; +0.0153] |
| SUP-LR − B2 | devign | +0.1476 [+0.1088; +0.1857] | +0.1258 [+0.0867; +0.1672] | +0.1425 [+0.0787; +0.2102] |
| SUP-LR − B2 | reveal | +0.1458 [+0.0925; +0.2080] | +0.1771 [+0.1220; +0.2317] | +0.1752 [+0.1077; +0.2414] |
| LAVE − SUP-LR | devign | +0.0666 [+0.0429; +0.0905] | +0.0790 [+0.0594; +0.0990] | +0.1403 [+0.0983; +0.1811] |
| LAVE − SUP-LR | reveal | +0.1986 [+0.1361; +0.2560] | +0.0674 [+0.0411; +0.0938] | +0.1672 [+0.1064; +0.2259] |

SUP-LR − B2 on Devign, split by commit ([evaluating/model_comparison/sup_lr_vs_b2_by_commit.py](evaluating/model_comparison/sup_lr_vs_b2_by_commit.py), results in [evaluating/results/pen1/model_comparison/sup_lr_vs_b2_by_commit.json](evaluating/results/pen1/model_comparison/sup_lr_vs_b2_by_commit.json)). The official Devign split is random by function, so 1,777/2,732 test functions (65.0%) have a commit that also appears in train. ReVeal has no `commit_id` in the freeze manifest, so this cannot be checked there.

| Test function group | n (commit) | AUROC SUP-LR / B2 | ΔAP [95% CI] | ΔAUROC [95% CI] | ΔMCC [95% CI] |
|---|---|---|---|---|---|
| Commit seen in train | 1,777 (1,135) | 0.6841 / 0.5128 | +0.1810 [+0.1282; +0.2297] | +0.1713 [+0.1185; +0.2255] | +0.2019 [+0.1193; +0.2881] |
| Commit not seen in train | 955 (933) | 0.5880 / 0.5453 | +0.0862 [+0.0408; +0.1287] | +0.0427 [−0.0037; +0.0899] | +0.0080 [−0.0748; +0.0899] |

#### 4.2. Contribution of each LAVE component (removing one component at a time, and against PQVE)

| Comparison (A − B) | Dataset | ΔAP [95% CI] | ΔAUROC [95% CI] | ΔMCC [95% CI] |
|---|---|---|---|---|
| LAVE − LAVE without B2-flip and the B2 − B2-flip signal | devign | +0.0001 [−0.0090; +0.0092] | +0.0039 [−0.0030; +0.0107] | +0.0308 [−0.0056; +0.0652] |
| LAVE − LAVE without B2-flip and the B2 − B2-flip signal | reveal | +0.0680 [+0.0390; +0.0959] | +0.0156 [+0.0040; +0.0271] | +0.0434 [+0.0032; +0.0829] |
| LAVE − LAVE without B2-nolabel and the B2 − B2-nolabel signal | devign | −0.0037 [−0.0093; +0.0010] | −0.0022 [−0.0051; +0.0008] | +0.0040 [−0.0110; +0.0187] |
| LAVE − LAVE without B2-nolabel and the B2 − B2-nolabel signal | reveal | +0.0078 [−0.0106; +0.0226] | −0.0008 [−0.0094; +0.0071] | +0.0035 [−0.0291; +0.0333] |
| LAVE − LAVE without the B2-rand mean | devign | −0.0001 [−0.0006; +0.0004] | +0.0000 [−0.0004; +0.0004] | −0.0060 [−0.0165; +0.0043] |
| LAVE − LAVE without the B2-rand mean | reveal | +0.0000 [−0.0007; +0.0007] | +0.0000 [−0.0006; +0.0006] | +0.0123 [+0.0003; +0.0234] |
| LAVE − LAVE with B2 replaced by B2_nocpg | devign | +0.0028 [−0.0083; +0.0139] | +0.0059 [−0.0014; +0.0131] | +0.0071 [−0.0185; +0.0321] |
| LAVE − LAVE with B2 replaced by B2_nocpg | reveal | +0.0445 [+0.0049; +0.0801] | +0.0142 [+0.0013; +0.0276] | +0.0366 [+0.0040; +0.0710] |
| LAVE − PQVE | devign | +0.0149 [−0.0027; +0.0327] | +0.0230 [+0.0099; +0.0367] | +0.0613 [+0.0275; +0.0941] |
| LAVE − PQVE | reveal | +0.1295 [+0.0833; +0.1713] | +0.0267 [+0.0066; +0.0467] | +0.0701 [+0.0227; +0.1174] |

## VI. LAVE without the interaction product matrix

LAVE with 47 columns (34 SRC-34 + 10 LLM scores + 3 prompt signals, without the 102 interaction products), with the same IDs, CV folds, C grid, C selection rule and evaluation threshold. The code is in [LAVE_Ablations/](LAVE_Ablations/README.en.md), separate from `LAVE/`. The environment is the same as in Part II.

- **Input:**
  - `LAVE/output/matrices` (Part II, Section 1) and `LAVE/output/test` (Part II, Section 3).
  - `PQVE/output/test` and `PQVE/output/model/pqve_weights.npz` (Part III).
  - `inputs.parquet`.
- **Command:**

  ```bash
  bash LAVE_Ablations/run_all.sh pen1
  ```

- **Output:**
  - `LAVE_Ablations/output/pen1/ABL_no_interaction_products/`: `frozen_predictions.csv`, `score_lock.json`.
  - `LAVE_Ablations/results/pen1/`: `lave_vs_no_interactions.json`, `no_interactions_vs_pqve.json` and `benchmark.json`.

### Results

- **File:** [LAVE_Ablations/results/pen1/benchmark.json](LAVE_Ablations/results/pen1/benchmark.json).
- **Test split.** MCC of each model at its own threshold (MCC maximum on OOF validation). Δ = M(A) − M(B), 95% CI from a paired group bootstrap (5,000 draws, seed 20261117).

| Model | Devign AP | Devign AUROC | Devign MCC | ReVeal AP | ReVeal AUROC | ReVeal MCC |
|---|---|---|---|---|---|---|
| LAVE (149 columns) | 0.6998 | 0.7353 | 0.3425 | 0.4664 | 0.8107 | 0.4068 |
| LAVE without the 102 products (47 columns) | 0.7036 | 0.7270 | 0.3289 | 0.3870 | 0.7936 | 0.3642 |
| PQVE (34 columns) | 0.6849 | 0.7123 | 0.2813 | 0.3369 | 0.7839 | 0.3368 |

| Comparison (A − B) | Dataset | ΔAP [95% CI] | ΔAUROC [95% CI] | ΔMCC [95% CI] |
|---|---|---|---|---|
| LAVE (149 columns) − LAVE without the 102 products (47 columns) | devign | −0.0038 [−0.0192; +0.0117] | +0.0083 [−0.0022; +0.0186] | +0.0136 [−0.0163; +0.0428] |
| LAVE (149 columns) − LAVE without the 102 products (47 columns) | reveal | +0.0794 [+0.0390; +0.1142] | +0.0171 [−0.0034; +0.0375] | +0.0426 [−0.0008; +0.0867] |
| LAVE without the 102 products (47 columns) − PQVE | devign | +0.0187 [+0.0086; +0.0287] | +0.0147 [+0.0062; +0.0230] | +0.0477 [+0.0203; +0.0741] |
| LAVE without the 102 products (47 columns) − PQVE | reveal | +0.0501 [+0.0324; +0.0692] | +0.0097 [−0.0018; +0.0214] | +0.0274 [−0.0061; +0.0603] |

## VII. Run manifest

The list of files (SHA-256, size) behind the tables of Parts V, VI and VIII, with the git commit and the Python and library versions.

- **Commands:**

  ```bash
  python manifest/build_manifest.py            # writes manifest/manifest.json
  python manifest/build_manifest.py --verify   # rehashes and reports missing or changed files
  ```

- **Output:** [manifest/manifest.json](manifest/manifest.json): `git`, `environment`, `tracked_files` (every file tracked by git), `inputs`, `benchmark`, `lave`, `pqve`, `evaluation`.

## VIII. Supervised anchors, PQVE-B2 and routing

Instructions and results: [Complementarity/README.en.md](Complementarity/README.en.md).

## IX. Side analysis of SUP-LR

The scripts in [LAVE_vs_SUP/](LAVE_vs_SUP/) only read locked scores and retrain no model. Run them in WSL from the repository root, after Parts II–IV and Part VIII (they need the SUP anchors of `Complementarity/`):

```bash
source ~/venv-lave/bin/activate
python LAVE_vs_SUP/lave_vs_sup.py            # LAVE − SUP-LR and LAVE − SUP-MLP, bootstrap as in Part IV
python LAVE_vs_SUP/why_sup_beats_b2.py       # diagnoses why SUP-LR beats B2 on test
python LAVE_vs_SUP/embedding_geometry.py     # whether CodeT5 vectors group Devign functions of the same commit
python LAVE_vs_SUP/reveal_source_check.py    # the matching analysis on ReVeal by source_id
```

- **Output:** [LAVE_vs_SUP/results/lave_vs_sup.json](LAVE_vs_SUP/results/lave_vs_sup.json), [summary.md](LAVE_vs_SUP/results/summary.md) and [why_sup_beats_b2.json](LAVE_vs_SUP/results/why_sup_beats_b2.json). The last two scripts only print their results.
- The SUP-LR − B2 numbers and the split by commit in the section "Other diagnostic results" of Chapter 3 come from `evaluating/model_comparison/sup_lr_vs_b2.py` and `sup_lr_vs_b2_by_commit.py` (Part V, item 4.1), not from this folder.

## References and license

- **Control method GRACE:** G. Lu, X. Ju, X. Chen, W. Pei and Z. Cai, "GRACE: Empowering LLM-based software vulnerability detection with graph structure and in-context learning", *Journal of Systems and Software*, vol. 212, 112031, 2024. Code and data released by the authors: [github.com/P-E-Vul/GRACE](https://github.com/P-E-Vul/GRACE). The reproduction in `GRACE/` follows the paper and this code, rerun on Qwen3-Coder instead of the original model.
- **Models and data:** [Qwen/Qwen3-Coder-30B-A3B-Instruct](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct) (GGUF build [ggml-org/Qwen3-Coder-30B-A3B-Instruct-GGUF](https://huggingface.co/ggml-org/Qwen3-Coder-30B-A3B-Instruct-GGUF)), the [Devign](https://huggingface.co/datasets/DetectVul/devign) and [ReVeal](https://huggingface.co/datasets/claudios/ReVeal) datasets. Each follows the license of its publisher.
- **Full bibliography:** [REPORT-LATEX/references.bib](REPORT-LATEX/references.bib).
- **License of the thesis code:** the repository has no `LICENSE` file yet. One must be added to state the terms for reusing the code. Until then, all rights to the code are reserved by the author.
