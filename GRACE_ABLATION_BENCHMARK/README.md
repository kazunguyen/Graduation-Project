# GRACE independent ablation benchmark

This folder now contains a benchmark-local pipeline for running one registered ablation pair at a time. It does not invoke the V3/V4/V5 full runners to build every arm. It reuses only shared contract/data/Joern/evaluation utilities where they are common, while the factor-specific retrieval and prompt variants are generated here. The actual Vertex inference for **every** control and treatment arm goes through ` [src]/infer_enum.py` and uses enum `0`/`1`.

Enum is a common output-format condition, **not an improvement factor**. It keeps emitted responses parseable across the ablation matrix; it cannot prove that hidden reasoning completed. Every arm reads dataset, model, temperature, seed, retry policy, parser, and metrics from `STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`. The enum schema is recorded as a benchmark-wide extension. `max_tokens` stays at the shared-contract value 256, and the enum runner refuses to run if it differs.

## What is implemented

`[src]/run_ablation.py` has two commands:

1. `prepare`: loads one contract dataset/split, writes public target IDs separately from sealed labels, and either validates/reuses a graph artifact with exact record/source hashes or builds/resumes Joern graphs using the shared V3 graph stage.
2. `run`: reads one ablation definition from `[CONTRACT]/ablation_matrix.yaml`, constructs both prompt arms using the same targets/train pool/context policy, sends both arms through enum inference, evaluates with the shared contract parser, then writes paired metrics and report.

The matrix currently includes independent tests for graph presence, demo presence, tri-signal retrieval, stratified-vs-random demo selection, graph verbalization, graph slicing, security-CoT instruction, MMR, demo count, GEPA instruction, demo order, and a diagnostic demo-label flip. Each contrast changes one registered factor; the label-flip arm is diagnostic only, not a deployable improvement. Graph slicing intentionally matches the V4 implementation's heuristic candidate filter; it is not a newly implemented Joern dataflow slicer.

GEPA uses the already-frozen V5 `optimized_instruction.txt` for that dataset. If the artifact does not exist, run the V5 GEPA optimization on the permitted train/validation subsets first. Since GEPA used selected validation IDs to choose its prompt, `prepare` automatically excludes those IDs from the benchmark validation cohort (for **all** ablations), based on the saved V5 optimization manifest. A9 refuses to build if this exclusion is absent. This benchmark does not optimize GEPA on test.

## Run from WSL

Select the WSL Python environment containing the V3/V5 requirements and Vertex ADC. The examples use the V5 environment created earlier; adjust it only if your environment path differs. Set `VERTEX_PROJECT` and `VERTEX_LOCATION` in the notebook/kernel environment; do not put credentials in the command line.

```bash
cd /mnt/c/MY-FILES/LAB-THAY-THO
PY=/mnt/c/MY-FILES/.venv-grace-v5/bin/python
RUNNER="Graduation-Project/GRACE_ABLATION_BENCHMARK/[src]/run_ablation.py"
PREPARED="Graduation-Project/GRACE_ABLATION_BENCHMARK/[src]/input/devign_validation_smoke25"

# Smoke preparation: fixed first 25 validation targets and corresponding graphs.
# Omit --limit for full validation. Reuse --graphs only if the runner verifies
# exact canonical record IDs and source hashes; otherwise Joern rebuilds/resumes.
"$PY" "$RUNNER" prepare --dataset devign --split validation --limit 25 \
  --output "$PREPARED" --joern-home /opt/joern --joern-workers 4

# Run one paired ablation. Both arms use enum and the same prepared IDs.
"$PY" "$RUNNER" run --ablation-id A2_tri_signal_retrieval \
  --dataset devign --split validation --prepared "$PREPARED" \
  --output "Graduation-Project/GRACE_ABLATION_BENCHMARK/[src]/output/devign_validation_smoke25/A2_tri_signal_retrieval" \
  --project "$VERTEX_PROJECT" --location "$VERTEX_LOCATION"
```

The `prepare` output is reusable across every ablation for that same dataset/split/cohort. Prepare full validation once without `--limit`, then use the same prepared folder for every `run`. Each run output contains control/treatment prompts and manifests, prompt-build and enum-inference checkpoints, shared-parser predictions/metrics, and a paired `comparison/benchmark.md` report. A failed run can be resumed using its fingerprinted checkpoints.

### Run from the notebook

Open `[notebooks]/run_independent_ablation.ipynb` through VS Code Remote - WSL/Jupyter and select the WSL Python environment at `/mnt/c/MY-FILES/.venv-grace-v5/bin/python`. Run cells from top to bottom. The first cells check WSL, the venv, imports, `.env` project/location keys, ADC, Joern, and the selected ablation without printing secret values or making Vertex calls. The notebook defaults to the full Devign validation cohort and `A2_tri_signal_retrieval`; edit the first configuration cell to choose `reveal` or another registered ablation.

The full validation cohort and graph artifacts are prepared/reused as before. The old empty-response run used the Gemini SDK with Gemini-only `response_mime_type`/`response_schema` fields against a Qwen MaaS model. The runner now uses Vertex's OpenAI-compatible Chat Completions endpoint, converts the shared contract model path to the MaaS ID (`qwen/qwen3-coder-480b-a35b-instruct-maas`), and passes contract `temperature`, `seed`, and `max_tokens=256`. It leaves the frozen prompt unchanged; the shared prompt/parser enforce the exact final-line enum `0`/`1`. A one-request diagnostic probe runs first and writes to a timestamped folder under `[src]/output/diagnostics/vertex_openai_compatible_probe_*`.

After the probe reports `valid_enum: True`, explicitly set both `CONFIRM_VERTEX_REQUESTS = True` and `CONFIRM_FULL_VALIDATION = True` to launch the full paid run. New traces and metrics go to `inference_vertex_openai_v1`, `evaluation_vertex_openai_v1`, and `comparison_vertex_openai_v1`, preserving the old SDK run for audit. The notebook reads `VERTEX_PROJECT` and `VERTEX_LOCATION` from `Graduation-Project/.env` if they are not already set in WSL and checks ADC availability. ADC must already be configured in WSL. Outputs/checkpoints are under `[src]/input` and `[src]/output`.

## Ablation IDs

| ID | Isolated factor |
|---|---|
| `A0_graph_presence` | Raw graph off vs on, no demonstrations |
| `A1_demo_presence` | No demonstrations vs one per class, graph fixed |
| `A2_tri_signal_retrieval` | Code-only rank vs code/call/guard tri-signal, selector fixed |
| `A3_stratified_vs_random` | Top-per-class vs random from the same top-50 pool |
| `A4_graph_verbalization` | Raw vs verbalized full graph |
| `A5_graph_slice` | Full raw graph vs V4 slice-candidate view |
| `A6_security_cot` | Fixed instruction vs security-analysis instruction |
| `A7_mmr_selector` | Stratified vs MMR, same candidate pool/count |
| `A8_demo_count` | One vs two demonstrations per class |
| `A9_gepa_prompt` | Fixed instruction vs frozen GEPA instruction |
| `A10_demo_order` | Same examples in opposite presentation order |
| `A11_demo_label_flip_diagnostic` | Flip labels shown on same demonstrations; diagnostic only |

Run validation pairs for screening/configuration selection. **Do not select using test.** `run` refuses the test split unless `--confirm-frozen-test` is explicitly passed after configuration freeze. Historical V3/V4/V5 and Grace-Code/Paper test results have already been inspected, so further analyses on those artifacts are exploratory; use a locked, previously unseen cohort for a confirmatory claim.

The report compares against always-0 and always-1 baselines, includes coverage/invalid rate, and uses the common-valid record-ID intersection for paired bootstrap and exact McNemar. Low or unequal coverage must remain visible; quality on valid-only rows cannot be reported without it.

## Important endpoint note

The runner intentionally does not send Gemini-specific `response_mime_type` or `response_schema` fields to Qwen. It sends the existing prompt through the OpenAI-compatible MaaS Chat Completions API and checks the shared parser's exact enum output. The code does not switch models automatically. If the endpoint has retired, pause and update/version the shared contract before running.

No Vertex inference is started merely by opening this folder. The full-validation commands make paid requests; smoke test first.
