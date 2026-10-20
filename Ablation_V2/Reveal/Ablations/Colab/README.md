> Active v3 Colab flow: prepare/freeze Reproduced-Code-Based/reveal/test_v3/, then run python build_colab_bundle.py to create reveal_retrieval_bundle_v3.tar.gz. The notebook writes test_v3/ and _v3/ under a separate Drive v3 folder. The instructions below describe the earlier v2 bundle.

# ReVeal retrieval on Google Colab

reveal_retrieval_colab.ipynb prepares and freezes all 16 code-based v2 arms. It does not call Vertex/LLM, CodeT5, or Joern.

1. From the project Python environment, run python build_colab_bundle.py in this folder. The builder verifies the frozen ReVeal source preparation and packages only required runtime inputs.
2. Upload reveal_retrieval_bundle.tar.gz to Google Drive at MyDrive/RevealColab/reveal_retrieval_bundle.tar.gz.
3. Open reveal_retrieval_colab.ipynb in Colab, select a CPU runtime, then run all cells.
4. Completed arm checkpoints, timings, and shared ranking/PDG-offset caches are saved to MyDrive/Reveal-retrieval-v2. On restart, valid checkpoints and caches are restored before processing continues.

The bundle contains the source freeze, the full Devign shared runner used by the Reveal wrapper, ReVeal contract and GEPA artifacts, pinned train/test Parquet snapshots, CodeT5 vectors and projection, semantic candidates, required Joern feature cache entries, and the existing ReVeal PDG for C6. It excludes model weights, Joern executables, inference outputs, and unrelated cache entries.

After Colab finishes, copy each arm test_v2 directory and the _v2 cache to the matching local Reveal/Ablations paths. Recreate local freezes with CodeBasedPipeline(local_config, arm).freeze() before running local inference notebooks. The runner prepares targets sequentially; its workers setting does not parallelize that loop.