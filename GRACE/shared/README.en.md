# GRACE shared pipeline

[Tiếng Việt](README.md) | **English**

[Root README](../../README.en.md) · [GRACE arms](../README.en.md) · [Importer documentation](kaggle_workflow/README_import_inference_output.en.md)

This folder holds the code shared by the 14 packaged GRACE arms (B1H2 excluded). The core Python modules stay directly in `shared/` because they import each other by flat names.

## Layout

- `download_contract_data.py`, `evaluation_contract.yaml`: download and normalize the datasets according to the pinned contract.
- `prepare_joern_cpg.py`, `graph_extractor.py`: extract and represent CPGs.
- `embedding_engine.py`, `prepare_embedding_cache.py`: generic CodeT5 encoder and cache builder.
- `config.py`, `data_loader.py`, `prompt_builder.py`, `prompt_template.txt`, `retrieval_engine.py`: configuration, data loading, prompt construction and demo retrieval.
- `parser.py`, `evaluator.py`: parse answers and compute metrics.
- `export_diagnostic_specs.py`, `prepare_kaggle_bundle.py`: package prompts/specs for the Kaggle flow.
- `diagnostic_kit/src/grace_diag/`: probes and token budget management used when building prompts.
- `diagnostic_kit/scripts/run_matrix.py`, `configs/arms.yaml`, `configs/protocol.yaml`: the shared renderer. `--dry-run` only writes raw prompts and never calls the LLM.
- `diagnostic_kit/scripts/build_specs_15arms.py`, `contrastive_pair_builder.py`, `sink_evidence.py`, `amended_b3.py`: normalize multi-arm specs and build the B3 evidence/demos.
- `tier1_prompt_tools/prepare_cached.py`: notebook helper that prepares the B1/B2 prompts.
- `embeddings/`: separate Kaggle helper for Devign validation/test.
- `bundle_tools/`: join the ZIP parts from Drive and verify their SHA-256.
- `environment/`: dependency inputs and lockfile for Linux x86_64 and Python 3.11. Install from the repository root with `python -m pip install -r GRACE/shared/environment/requirements.txt`.
- `evidence/PROMPT_VERIFICATION.json`: comparison of the B2 prompts with the frozen donor bank.
- `manifests/SHARED_FILES_MANIFEST.json`: snapshot of the manifest of the original source package.

## Run

The step-by-step pipeline and the reproduction commands are in the [root README](../../README.en.md). Run the commands from the repository root. The flat-import Python modules need `GRACE/shared` on `PYTHONPATH` when called from another folder. Joern runs on Linux/WSL, see the root README for the local path of the tool.

Each arm has its packaging, validation, threshold lock and test procedure in its own README. [kaggle_workflow/](kaggle_workflow/) holds the shared packager, the Kaggle worker and the threshold lock script. [thresholds.json](../thresholds.json) stores the thresholds by dataset, arm and seed. [historical_prompt_sets.json](kaggle_workflow/historical_prompt_sets.json) stores the hashes of the prompt sets, used to check that the inputs match the historical records.

After downloading a Kaggle output, scores and log-probabilities can be compared ID by ID. Put the reference records under `GRACE/data/historical_records/` following the `source` paths of the historical manifest, then run from the repository root:

```powershell
python GRACE/shared/kaggle_workflow/compare_output.py --arm B2 --split test --reference-root GRACE/data/historical_records
```

The script checks the full ID set, prompt hashes, scores, log-probabilities, raw tokens and predictions at the current threshold. Use `--split validation` to compare validation.


To inspect raw prompts built from specs, prepare the split and the pinned tokenizer, then run from the repository root:

```powershell
python GRACE/shared/diagnostic_kit/scripts/run_matrix.py `
  --dataset devign --split validation `
  --specs GRACE/data/specs/devign_validation_15arms.jsonl `
  --arms B2 --tokenizer YOUR_PINNED_TOKENIZER_PATH `
  --dry-run --out GRACE/runs/prompts/B2/devign_validation
```

Replace `B2` with the arm to inspect. For `B2-rand` and `B1-shuf`, also pass donors with the data the renderer expects. To reproduce a run, use the step 1 notebook of the arm, which applies the arm's own prompt rules and checks the hashes before building the ZIP.
