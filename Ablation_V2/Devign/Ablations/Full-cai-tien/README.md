> Notebook Full hiện gọi code-based v2, output test_v2/. Xem [README v2](../README.md). Nội dung dưới đây mô tả pipeline helper/lần chạy lịch sử.

# Full-cai-tien — Devign

Entry notebook: `full_cai_tien_devign.ipynb`.

The notebook runs the contract-controlled full improvement arm in this order:

1. Load canonical Devign targets and sealed labels separately.
2. Verify CPG and GraphVerb by `record_id` plus `code_sha256`.
3. Retrieve two vulnerable and two non-vulnerable training demonstrations with the contract tri-signal score and MMR.
4. Render the frozen binary prompt with the GEPA Devign instruction and hidden security-CoT ordering.
5. Call Vertex with the shared model, generation and retry contract.
6. Parse only an exact final `0`/`1` and report invalid rate, confusion matrix, MCC and balanced accuracy.

This notebook is configured for the frozen Devign test cohort. The cohort is recorded in `../../Contract/devign_test_manifest.json` and contains 2,732 targets. Test requires the explicit `ALLOW_TEST_AFTER_FREEZE=1` guard in the notebook; do not change target IDs, order, or hashes between ablations.

The helper module is kept beside the notebook so the pipeline can be syntax-tested and reviewed without executing a notebook kernel.
