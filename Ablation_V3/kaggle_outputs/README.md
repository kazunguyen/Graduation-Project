# Downloaded Kaggle Outputs

Downloaded 2026-10-14. Each source is preserved under its own directory with the original Kaggle Output layout.

| Source | Directory | Files | Size | Validated preparation per encoder |
| --- | --- | ---: | ---: | ---: |
| duchuynguyen1802/reveal-semantic-models-all-off-ipynb, **v4** | `Reveal/all_off/` | 51 | 311.8 MiB | 2,274 retrievals + prompts |
| duchuynguyen1802/reveal-semantic-models-all-on-ipynb | `Reveal/all_on/` | 51 | 447.1 MiB | 2,274 retrievals + prompts |
| quangdung1111/devign-semantic-models-all-off-ipynb | `Devign/all_off/` | 51 | 339.2 MiB | 2,732 retrievals + prompts |

Reveal all-off's default latest version v5 is cancelled and has no Output files. The completed v4 was downloaded instead; API evidence is stored in `Reveal/all_off/remote_versions.json`. The download script pins v4 for that source unless explicitly overridden.

Each run contains BGE-Code-v1 and CodeT5-base preparation outputs under:

```text
<Dataset>/<setting>/ablation_v3_bundle/workspace/Graduation-Project/Ablation_V3/
  <Dataset>/outputs/<setting>/<model>/test/
    ablation_v3_manifest.json
    prompts/prompts.jsonl
    retrieval/retrievals.jsonl
```

The downloaded versions do not include `shared_cache` embedding/ranking arrays. Their complete validated retrieval/prompt artifacts are sufficient for the current runner's preparation resume path, which skips encoder loading for complete arms.

`download_index.json` records the sources and destinations. Each source's `download_manifest.json` records file sizes and SHA-256 hashes. `validation_report.json` records full target coverage, prompt hashes/instructions, matching demonstrations, and retrieval schema validation for all six encoder arms. No model download or inference was performed.

To reuse these outputs locally, call the updated `run_notebook` with `resume_inputs` pointing to this `kaggle_outputs` directory. For Kaggle, attach the saved outputs as Input alongside the artifact Dataset; the default resume scan searches `/kaggle/input`.

## Git storage

The three copies of `Ablation_V2/Devign/Code-CPG/devign_test_reextracted/graphs.jsonl` are each 122,471,564 bytes and are excluded from Git by `../.gitignore`. Other downloaded files, including retrieval checkpoints and logs, are versioned. Download manifests retain the excluded files' sizes and SHA-256 hashes.

After cloning, run `python Ablation_V3/download_kaggle_outputs.py` with Kaggle credentials to restore the excluded graph files before performing the full download integrity verification. The `.gitattributes` in this directory preserves downloaded bytes across operating systems.
