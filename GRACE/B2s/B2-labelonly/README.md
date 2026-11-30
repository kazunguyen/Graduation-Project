# B2-labelonly inference outputs

After the arm's Kaggle inference notebook finishes, download its output into `GRACE/output/kaggle/B2-labelonly/validation` or `GRACE/output/kaggle/B2-labelonly/test`. The importer scans all dataset/seed groups in that download.

## Validation import

Run from the Graduation-Project root after downloading Kaggle output:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B2-labelonly --split validation `
  --source "GRACE/output/kaggle/B2-labelonly/validation"
```

Validation labels and groups are joined locally by ID from the Ext20 metadata parquet.

## Test import

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B2-labelonly --split test `
  --source "GRACE/output/kaggle/B2-labelonly/test"
```

The importer verifies test IDs without reading test labels.

## Destination

For each discovered dataset and seed, output is stored inside this project at:

`GRACE/runs/final/{dataset}/{split}/B2-labelonly/{seed}/`

It contains Ext20-ready `records.jsonl`, the original downloaded rows as `source_records.jsonl`, and source/import manifests. Different output cannot overwrite an existing import unless `--replace` is supplied; that option backs up the previous import under `superseded_imports/`.

See [shared importer documentation](../../shared/kaggle_workflow/README_import_inference_output.md).
