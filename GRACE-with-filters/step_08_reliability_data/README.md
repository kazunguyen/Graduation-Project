# Step 08 — audit and materialize GRACE reliability data

Run the audit first. It validates coverage, raw-record expansion, OOF retrieval
isolation, and the Step 06 OOF population without changing Stage 07 files.

```bash
python step_08_reliability_data/src/audit_staged_grace.py \
  --stage07-dir step_07_grace_staged \
  --contract-dir step_06_grace_contract/output/devign_oof_contract \
  --output step_08_reliability_data/output/staged_grace_audit.json
```

The current checked-in Stage 07 artifacts additionally contain 35 `status=ok`
responses with parsed value `2`, which are not valid labels. Update the caller
and rerun Cell 05b: it now treats those as incomplete and retries only them.
Then rerun Stage 06; it refuses to replace predictions until all values are
binary. The artifacts also do not persist the frozen execution identity
required by the Step 06 contract. The audit therefore reports
`provenance_verified: false`. Do not train, tune, or report a final
reliability model until an auditable attestation or a rerun with the frozen
trace schema resolves that gap.

For explicitly exploratory work only, materialize OOF train and validation
tables (no API, GPU, Joern, or LLM calls):

```bash
python step_08_reliability_data/src/materialize_reliability_table.py \
  --stage07-dir step_07_grace_staged \
  --audit-report step_08_reliability_data/output/staged_grace_audit.json \
  --output-dir step_08_reliability_data/output/reliability_table_exploratory \
  --allow-unverified-provenance
```

Add `--include-test-features` only after the model/routing design is frozen;
that optional file omits `target` and `grace_correct`. Output is atomic. If a
complete table already exists with the same input hashes, use `--resume`; any
changed input or option is rejected rather than overwritten.

Retrieval hiện cố định hai demo cho mỗi nhãn. Vì vậy bảng reliability mới dùng
`retrieval_vulnerable_score_sum`, `retrieval_nonvulnerable_score_sum` và
`retrieval_label_score_margin`; không dùng count/ratio demo vulnerable làm
feature.
