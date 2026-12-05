# Import inference output from Kaggle

[Tiếng Việt](README_import_inference_output.md) | **English**

[Root README](../../../README.en.md) · [Shared code](../README.en.md)

This importer places downloaded outputs inside this project, in a separate directory for each arm.

## Run after each Kaggle inference

Download the complete Kaggle output directory (or its ZIP) so that it includes both `records.jsonl` and `run_manifest.json`. Then, from the `Graduation-Project` root, run one command for the completed split:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B2 --split validation `
  --source "C:/path/to/downloaded/validation"
```

After the validation threshold is locked and the test inference has been downloaded, run the same command with `--split test` and that test output directory. Replace `B2` with the arm named by that arm's README. The importer accepts the full downloaded folder, a ZIP, or one `records.jsonl` whose parent follows the Kaggle `seed_<n>/<dataset>/<split>/` structure.

The fixed project-relative inputs are:

- Ext20 frozen input metadata: `GRACE/output/frozen_inputs/inputs.parquet` (kept local, not in Git)
- [Inference runtime lock](inference_runtime_lock.json)

## Output location

Every import is written under:

```text
GRACE/runs/final/{dataset}/{split}/{arm}/{seed}/
```

For example, B2's Devign validation output for seed 42 is stored in `GRACE/runs/final/devign/validation/B2/42/`. Dataset, split, arm, and seed therefore have distinct folders. All paths are inside `Graduation-Project`.

Each imported group contains:

- `records.jsonl`: normalized records for downstream use;
- `source_records.jsonl`: exact original Kaggle bytes;
- `run_manifest.json`: normalized manifest and output hash;
- `source_run_manifest.json`: exact Kaggle manifest;
- `import_manifest.json`: source, frozen metadata hash for validation, and import provenance.

Validation records are joined by ID to the frozen `label` and `group` in `inputs.parquet`. Test records are copied without parsing or joining labels; the importer checks test IDs using only `split`, `dataset`, and `id` columns. It also checks the Kaggle manifest identity and hash, expected row count, ID coverage, runtime model SHA, and score values before writing anything. A batch is fully validated before any group is imported.

Existing different output is not overwritten unless `--replace` is supplied; replacement first keeps a copy under `superseded_imports/`. Re-importing the same source is idempotent.

`GRACE/runs/final/` is git-ignored because inference records are large. The imported records remain on this machine inside `Graduation-Project`, ready to be used as Ext20 inputs. The current packed Ext20 run also contains `scores.parquet`; importing new Kaggle outputs does not rebuild that parquet or redirect an existing analysis script automatically. Any Ext20 analysis that currently reads the packed parquet must be explicitly pointed at these newly imported records (or have its score table regenerated) before it reports results from them.
