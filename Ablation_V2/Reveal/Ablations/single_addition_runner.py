"""Code-based v2 entry points. Historical test/ artifacts are preserved."""
from code_based_runner import ARM_SPECS as ALL_ARM_SPECS, run_arm, run_stage
ARM_SPECS = {k: v for k, v in ALL_ARM_SPECS.items() if k == "grace_baseline" or k.startswith("plus_c")}

def run_single_addition(config, arm):
    if arm not in ARM_SPECS:
        raise ValueError(f"Unknown single-addition arm: {arm}")
    return run_arm(config, arm)

def run_single_addition_stage(config, arm, stage):
    if arm not in ARM_SPECS:
        raise ValueError(f"Unknown single-addition arm: {arm}")
    return run_stage(config, arm, stage)
