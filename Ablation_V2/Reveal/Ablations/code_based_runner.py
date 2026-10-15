"""Use the shared code-based implementation without copying it."""
import importlib.util
import sys
from pathlib import Path

_name = "ablation_v2_shared_code_runner"
if _name not in sys.modules:
    _path = Path(__file__).resolve().parents[2] / "Devign" / "Ablations" / "code_based_runner.py"
    _spec = importlib.util.spec_from_file_location(_name, _path)
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[_name] = _module
    _spec.loader.exec_module(_module)
_module = sys.modules[_name]
ARM_SPECS = _module.ARM_SPECS
AblationConfig = _module.AblationConfig
CodeBasedPipeline = _module.CodeBasedPipeline
run_stage = _module.run_stage
run_arm = _module.run_arm
