# GRACE V5 — V1 + GEPA, shared-contract implementation

V5 ports the V1 approach (raw Joern graph + one vulnerable and one non-vulnerable
retrieval demonstration) and adds DSPy/GEPA prompt-instruction optimization.
GEPA training examples come only from the contract's `train` split; a separate,
deterministic stratified sample from `validation` is used only for candidate
selection. The full `train` split remains the inference demonstration pool.
The frozen `test` split is evaluated only after optimization is saved.

The prompt's wording is intentionally not frozen to the shared template, as
requested; model, temperature, seed, token limit, retry policy, parser, context
limit, retrieval pool (50), dataset revisions, and evaluation code remain the
shared contract values. GEPA maximizes class-balanced per-example accuracy so
class prevalence alone cannot reward an always-one/always-zero prompt.

Install `requirements-cpu.txt` into the project's WSL venv, configure the shared
Vertex ADC login plus `JOERN_HOME`, `VERTEX_PROJECT`, and `VERTEX_LOCATION`, then
open `[notebooks]/run_full_v5.ipynb` and run top to bottom. It performs GEPA,
creates the complete test target manifest, Joern graphs, retrievals, prompts,
Vertex inference, and contract evaluation for Devign and ReVeal. Configure
`JOERN_HOME`, `VERTEX_PROJECT`, and `VERTEX_LOCATION` in the WSL environment.
GPU is not used in this pipeline, so there is no Kaggle notebook.

Outputs and checkpoints are under `[src]/<stage>/{input,output,code}`; the exact
GEPA train/validation record IDs and hashes, prompt, and optimizer settings are
saved alongside its artifacts. Do not use test labels for prompt selection.
