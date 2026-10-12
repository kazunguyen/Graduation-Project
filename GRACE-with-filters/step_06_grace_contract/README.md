# Step 06 - Freeze GRACE V2 execution contract

## Chosen GRACE version

This experiment uses **GRACE V2 CoT + GraphVerb** from
`GRACE_V2_CoT_GraphVerb/devign/scripts/v2_grace.py`.

It is the current in-repository GRACE improvement: BGE-Code retrieval with
**four** demonstrations, GraphVerb graph context, and a fixed chain-of-thought security prompt. The
Hiếu verifier is not selected here because its source is not present in this
repository. Prompt optimization is explicitly disabled: no GEPA, DSPy, prompt
search, or prompt tuning is executed by this step or the upcoming OOF runner.

## Why this step exists

Before spending resources on OOF GRACE calls, freeze every behavior that could
otherwise make a result non-reproducible: LLM, prompt source, retrieval policy,
parser/fallback, cache key, trace schema, and prefilter policy lineage.

Step 6 itself makes no Joern, retrieval, or LLM call. It creates a grouped OOF
work manifest for **all outer-train records**. The prefilter is intentionally
bypassed only during OOF generation: reliability training requires a
leakage-safe GRACE correctness label for every outer-train group. The frozen
prefilter policy will be used later for cascade validation/test routing.

## Input

| Input | Source |
| --- | --- |
| `manifest.jsonl` | Step 01 split manifest. |
| `routing_policy.json` | Step 05 frozen policy, including model/config hashes. |
| `grace_v2_cot_graphverb_no_prompt_optimization.json` | This step's frozen config. |
| `v2_grace.py` | GRACE V2 source whose SHA-256 is recorded. |

## Run

From `GRACE-with-filters` in WSL:

```bash
python step_06_grace_contract/src/prepare_grace_contract.py \
  --manifest step_01_manifest/output/manifest.jsonl \
  --routing-policy step_05_threshold_policy/output/validation_sweep/routing_policy.json \
  --grace-source-script ../GRACE_V2_CoT_GraphVerb/devign/scripts/v2_grace.py \
  --output-dir step_06_grace_contract/output/devign_oof_contract
```

Use `--overwrite` only to regenerate this contract after deliberately changing
one of its inputs. Do not change the frozen config after Step 7 begins.

## Output

| File | Purpose |
| --- | --- |
| `contract/grace_execution_contract.json` | Frozen GRACE/prefilter provenance and cache specification. |
| `source_snapshot/v2_grace.py` | Immutable source snapshot whose SHA-256 appears in the contract. |
| `schemas/grace_trace.schema.json` | Required trace structure for every GRACE call, including failures. |
| `artifacts/oof_execution_manifest.jsonl` | One work unit per `code_hash`, no target field exposed to LLM execution. |
| `artifacts/oof_label_manifest.jsonl` | Sealed target join for the later reliability target. |
| `reports/oof_population.json` | Record/unit count and duplicate-call savings. |

Step 7 will assign the execution units to five group-stratified folds, build a
retrieval pool from the other four folds, and produce traces that conform to
this contract.
