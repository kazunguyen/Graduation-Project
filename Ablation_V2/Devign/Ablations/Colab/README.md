> Active v3 Colab flow: prepare/freeze Reproduced-Code-Based/devign/test_v3/, then run python build_colab_bundle.py to create devign_retrieval_bundle_v3.tar.gz. The notebook writes test_v3/ and _v3/ under a separate Drive v3 folder. The instructions below describe the earlier v2 bundle.

# Devign retrieval on Google Colab

`devign_retrieval_colab.ipynb` prepares and freezes all 16 code-based v2 arms. It never calls Vertex/LLM, CodeT5, or Joern.

1. Run `build_colab_bundle.py` locally from the project's Python environment. It checks the frozen baseline and creates `devign_retrieval_bundle.tar.gz` in this folder. The archive is generated locally and gitignored.
2. Upload that archive to Google Drive, for example `MyDrive/DevignColab/devign_retrieval_bundle.tar.gz`.
3. Upload/open the notebook in Colab, select a CPU runtime (`Hardware accelerator: None`), mount Drive, and set the bundle/output paths in the first configuration cell.
4. Run all cells. It extracts to Colab's local disk, processes arms one at a time, checkpoints completed arms to Drive, and records elapsed time and CPU/RAM information. Re-running after a disconnect restores those checkpoints.

The archive preserves the input directory layout and includes the exact frozen source files, source run manifest/freeze, Devign train/test parquet snapshots, CodeT5 vectors and projection, semantic candidates, relevant Joern feature files, and the existing PDG. It excludes unrelated cache entries and model weights. The outputs are written under a separate `Devign-retrieval-v2` Drive folder. Copy each `test_v2/` folder and the `_v2/` cache back locally. Recreate only the freeze locally by calling `CodeBasedPipeline(local_config, arm).freeze()` for each arm; this updates the root-specific freeze without rerunning retrieval. Then local inference can use those prompts.

The present runner prepares targets sequentially within an arm. Its `workers` setting does not fan that loop out to CPU workers. The notebook therefore runs arms sequentially, which avoids simultaneous cache work and gives a clean CPU timing baseline. Parallel workers should be considered only after measuring this run and changing the runner to parallelize a safe per-target stage.
