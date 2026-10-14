"""Paste this whole file into a NEW cell in the failed Kaggle session.
Run it once, then rerun ONLY the results = run_notebook(...) cell.
Do not rerun the old bootstrap: it would copy the old attached bundle again.
This repairs prompt files/schema without deleting existing embedding/ranking caches.
"""
import importlib
from pathlib import Path

repair_root = Path(globals().get("ROOT", "/kaggle/working/ablation_v3_bundle/workspace")).resolve()
repair_runner = repair_root / "Graduation-Project/Ablation_V3/ablation_v3_runner.py"
if not repair_runner.is_file():
    raise FileNotFoundError("Run the notebook bootstrap first; the extracted runtime runner is missing.")
if Path("/kaggle/input") in repair_root.parents:
    raise RuntimeError("The runtime must be under writable /kaggle/working, not /kaggle/input.")

legacy_prompts = {'Devign': "In the above code snippet, check for potential security vulnerabilities and output either 'Vulnerable' or 'Non-vulnerable'. You are now an excellent programmer. You are conducting a function vulnerability detection task for C/C++ language.\n", 'Reveal': "Historical Reveal V1 instruction, preserved for reference only:\n\nIn the above code snippet, check for potential security vulnerabilities and output either 'Vulnerable' or 'Non-vulnerable'. You are now an excellent programmer. You are conducting a function vulnerability detection task for C/C++ language.\n\nSource: Reveal_grace_enhanced/basep.py. This legacy prompt uses textual class names and does not satisfy the current frozen binary output contract. Do not pass it directly to the ablation model; normalize and freeze any C3 control prompt before the test run.\n"}

for repair_dataset, repair_text in legacy_prompts.items():
    repair_file = repair_root / "Graduation-Project/Ablation_V2" / repair_dataset / "Contract/prompt_goc_v1_legacy.txt"
    repair_file.parent.mkdir(parents=True, exist_ok=True)
    repair_file.write_text(repair_text, encoding="utf-8")
repair_source = repair_runner.read_text(encoding="utf-8")
for repair_old_schema in (
    '"retrieval_schema_version": f"ablation_v3_{setting}_{model_key}_v1"',
    '"retrieval_schema_version": f"ablation_v3_{dataset}_{setting}_{model_key}_v1"',
):
    repair_source = repair_source.replace(repair_old_schema, '"retrieval_schema_version": base.RETRIEVAL_SCHEMA_VERSION')
repair_runner.write_text(repair_source, encoding="utf-8")
import ablation_v3_runner as repair_module
importlib.invalidate_caches()
repair_module = importlib.reload(repair_module)
run_notebook = repair_module.run_notebook
RUN_INFERENCE = False
print("Legacy prompt files and retrieval schema repaired; existing caches kept; inference disabled.")
print("Now rerun ONLY the cell containing results = run_notebook(...).")
