# V4 reusable artifacts

This folder stores validated upstream artifacts copied from a compatible GRACE V3 run. The V4 full-test notebook exposes the switch `REUSE_DATA_FROM_V3` near the top.

- `True`: validate the source run, shared-contract hash, artifact hashes, dataset/split/limit, and exact target/label/graph IDs; then reuse only targets, sealed labels, and Joern PDGs. Target extraction and Joern export are skipped.
- `False`: do not consume this archive; run V4 target extraction and Joern export normally.

V3 retrievals/demonstrations, prompts, raw model responses, predictions, and metrics are deliberately **not** reused. V4 uses a different MMR retrieval and GraphVerb/slice prompt, so those stages must be regenerated. Inference calls Vertex again when the V4 inference cell is run.

Each archive contains `targets/`, `graphs/`, and `reuse_manifest.json`. The manifest records the source V3 run, shared contract hash, and SHA-256 for copied artifacts. The notebook refuses reuse on a missing/mismatched hash or incompatible dataset/split/target limit. If more than one V3 run matches, set `REUSE_SOURCE_RUN_ID` to the intended run ID.

Current archive: `v3_devign_test_full/` (Devign test, 2,732 targets). ReVeal or another split requires a matching completed V3 run; do not point a run at this Devign archive.
