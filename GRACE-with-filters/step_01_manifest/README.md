# Step 01 - Devign manifest and group-stratified split

This step creates the only split manifest used by later prefilter, GRACE, and reliability experiments.

## Input

`input/devign/function.json` is a copied, immutable Devign source dataset. Its records must contain `project`, `commit_id`, `target`, and `func`.

## Method

1. Normalize each C/C++ function while preserving quoted strings and character literals.
2. Compute `code_hash = SHA-256(normalized_code)`.
3. Keep every record with a consistent label. Records with the same hash are assigned to the same split.
4. Use an outer 10-fold `StratifiedGroupKFold` to select the test fold.
5. Use an inner 9-fold `StratifiedGroupKFold` on the remainder to select validation. The resulting target ratio is approximately 8:1:1.
6. Write groups with contradictory labels to a dedicated audit file; they are never silently used for training or evaluation.

This mirrors the Devign/Big-Vul split protocol in the reference selective GRACE-style paper. It groups duplicates instead of deleting them.

## Run

From `Graduation-Project/GRACE-with-filters`:

```powershell
py -3 step_01_manifest/src/build_manifest.py
```

The script requires `scikit-learn>=1.1`. It refuses to overwrite an existing output directory unless `--overwrite` is supplied.

## Output

| File | Contents |
| --- | --- |
| `output/manifest.jsonl` | One record per usable function, including `record_id`, label, code hash, and split. |
| `output/fold_assignments.csv` | One row per hash group, useful for leakage audits. |
| `output/split_summary.json` | Counts and class balance per split. |
| `output/conflicting_label_groups.jsonl` | Explicitly excluded groups whose identical normalized code has inconsistent labels. |
| `output/normalization_spec.json` | Versioned hashing and split parameters. |

Do not use these outputs together with an older historical V1/V2 test set for threshold tuning. They define the new experiment protocol.
