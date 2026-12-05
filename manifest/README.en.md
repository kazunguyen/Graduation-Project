# Run manifest

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [Part VII of the root README](../README.en.md#vii-run-manifest)

[build_manifest.py](build_manifest.py) records the list of files (SHA-256, size) behind the tables of Parts V, VI and VIII of the root README, with the git commit (and any uncommitted change) and the Python and library versions. Run it in WSL from the repository root, with the [LAVE](../LAVE/README.en.md) environment active.

```bash
python manifest/build_manifest.py            # writes manifest/manifest.json
python manifest/build_manifest.py --verify   # rehashes and reports missing or changed files
```

- **Output:** [manifest.json](manifest.json), with the keys:

| Key | Contents |
|---|---|
| `git` | Commit, branch, tags at the commit and uncommitted changes |
| `environment` | Python version, platform and libraries |
| `tracked_files` | Every file tracked by git (code and committed outputs) |
| `inputs` | Frozen label table, manifests of the freeze and of the embedding cache, benchmark scores and threshold registry |
| `benchmark` | `GRACE/benchmarking/output` and `GRACE/history` |
| `lave` | `LAVE/input` and `LAVE/output` |
| `pqve` | `PQVE/output` |
| `evaluation` | `evaluating/results`, `LAVE_Ablations/{output,results}`, `Complementarity/{output,results}` |
