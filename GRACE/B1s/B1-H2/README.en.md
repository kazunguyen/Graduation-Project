# B1-H2 inference outputs

[Tiếng Việt](README.md) | **English**

[Root README](../../../README.en.md) · [GRACE arms](../../README.en.md)

> Import-only note: the current shared GRACE inference generator intentionally does not include B1-H2. This README records where to place an existing B1-H2 Kaggle output for Ext20; it does not claim that this project can rerun that arm.

## Validation import

Run from the Graduation-Project root after downloading Kaggle output:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B1-H2 --split validation `
  --source "GRACE/output/kaggle/B1-H2/validation"
```

Validation labels and groups are joined locally by ID from the Ext20 metadata parquet.

## Test import

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B1-H2 --split test `
  --source "GRACE/output/kaggle/B1-H2/test"
```

The importer verifies test IDs without reading test labels.

## Destination

For each discovered dataset and seed, output is stored inside this project at:

`GRACE/runs/final/{dataset}/{split}/B1-H2/{seed}/`

It contains Ext20-ready `records.jsonl`, the original downloaded rows as `source_records.jsonl`, and source/import manifests. Different output cannot overwrite an existing import unless `--replace` is supplied; that option backs up the previous import under `superseded_imports/`.

See [shared importer documentation](../../shared/kaggle_workflow/README_import_inference_output.en.md).
