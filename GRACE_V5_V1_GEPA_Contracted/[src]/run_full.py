"""Run V5/V6 stages through the already contract-locked V3/V4 engine."""
from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path
import yaml

HERE = Path(__file__).resolve()
PROJECT = HERE.parent.parent
GRADUATION = PROJECT.parent
ENGINE = GRADUATION / "GRACE_V3_EnhancedV1_Contracted" / "[src]" / "_shared" / "pipeline.py"


def load_shared_runtime_env() -> None:
    """Prefer the workspace's shared routing config over stale kernel variables."""
    env_file = GRADUATION / ".env"
    if not env_file.is_file():
        return
    wanted = {"JOERN_HOME", "VERTEX_PROJECT", "VERTEX_LOCATION"}
    for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, raw_value = line.partition("=")
        key = key.strip()
        if not sep or key not in wanted:
            continue
        raw_value = raw_value.strip()
        if raw_value.startswith(('"', "'")):
            parsed = shlex.split(raw_value, comments=True)
            value = parsed[0] if parsed else ""
        else:
            value = raw_value.split("#", 1)[0].strip()
        if value:
            os.environ[key] = value


def run(command: list[str], env: dict[str, str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True, env=env)


def main() -> None:
    load_shared_runtime_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", choices=("v5", "v6"), required=True)
    ap.add_argument("--dataset", choices=("devign", "reveal"), required=True)
    ap.add_argument("--project-root", type=Path, default=PROJECT, help="V5/V6 project root")
    ap.add_argument("--joern-home", default=os.environ.get("JOERN_HOME"))
    ap.add_argument("--project", default=os.environ.get("VERTEX_PROJECT"))
    ap.add_argument("--location", default=os.environ.get("VERTEX_LOCATION"))
    ap.add_argument("--retrieval-workers", type=int, default=4)
    args = ap.parse_args()
    if not args.joern_home or not args.project or not args.location:
        raise SystemExit("Set JOERN_HOME, VERTEX_PROJECT, VERTEX_LOCATION before running full test.")
    joern_home = Path(args.joern_home).expanduser()
    required_joern = (joern_home / "joern-parse", joern_home / "joern-export")
    missing_joern = [str(path) for path in required_joern if not path.is_file()]
    if missing_joern:
        raise SystemExit(
            "Invalid JOERN_HOME: expected joern-parse and joern-export directly under "
            f"{joern_home}; missing: {', '.join(missing_joern)}. "
            "Check Graduation-Project/.env and rerun the notebook setup cell."
        )
    not_executable = [str(path) for path in required_joern if not os.access(path, os.X_OK)]
    if not_executable:
        raise SystemExit(f"Joern launchers are not executable: {', '.join(not_executable)}")
    env = os.environ.copy()
    env["GRACE_PROJECT_ROOT"] = str(GRADUATION / "GRACE_V3_EnhancedV1_Contracted")
    selected_project = args.project_root.resolve()
    version_root = selected_project / "[src]"
    frozen_path = selected_project / "[CONTRACT]" / "runs" / f"{args.dataset}_test_full.yaml"
    frozen = yaml.safe_load(frozen_path.read_text(encoding="utf-8"))
    expected_version = "v5_v1_gepa_contracted" if args.version == "v5" else "v6_v2_contracted"
    if frozen.get("version") != expected_version or frozen.get("dataset") != args.dataset or frozen.get("split") != "test" or frozen.get("target_limit") is not None or frozen.get("purpose") != "full_test_after_configuration_freeze":
        raise ValueError(f"Invalid or non-full-test frozen selection: {frozen_path}")
    run_id = frozen["run_id"]
    out = {
        "targets": version_root / "01_target_manifest" / "output" / run_id,
        "graphs": version_root / "02_graph_evidence" / "output" / run_id,
        "retrieval": version_root / ("03_v1_retrieval" if args.version == "v5" else "03_v2_retrieval") / "output" / run_id,
        "prompts": version_root / "04_prompt_freeze" / "output" / run_id,
        "inference": version_root / "05_inference" / "output" / run_id,
        "evaluation": version_root / "06_evaluation" / "output" / run_id,
    }
    dataset, split = args.dataset, "test"
    def call(*parts):
        run([sys.executable, str(ENGINE), *map(str, parts)], env)

    call("targets", "--dataset", dataset, "--split", split, "--output", out["targets"])
    call("graphs", "--targets", out["targets"] / "targets.jsonl", "--joern-home", args.joern_home, "--output", out["graphs"], "--timeout", frozen["execution"]["joern_timeout_seconds"], "--workers", frozen["execution"]["joern_workers"])
    selector, per_class, retrieval_variant, graph_view = (
        (frozen["retrieval"]["selector"], frozen["retrieval"]["per_class"], "v3", frozen["graph"]["view"])
        if args.version == "v5" else
        (frozen["retrieval"]["selector"], frozen["retrieval"]["per_class"], "v4", frozen["graph"]["view"])
    )
    call("retrieve", "--dataset", dataset, "--split", split, "--targets", out["targets"] / "targets.jsonl", "--output", out["retrieval"], "--variant", retrieval_variant, "--selector", selector, "--per-class", per_class, "--workers", args.retrieval_workers)
    prompt_args = ["prompts", "--dataset", dataset, "--split", split, "--retrievals", out["retrieval"] / "retrievals.jsonl", "--graphs", out["graphs"] / "graphs.jsonl", "--output", out["prompts"], "--variant", args.version, "--graph-view", graph_view, "--selector", selector]
    if args.version == "v5":
        prompt_args += ["--instruction-file", version_root / "00_gepa_optimization" / "output" / dataset / "optimized_instruction.txt"]
    call(*prompt_args)
    call("infer", "--dataset", dataset, "--split", split, "--prompts", out["prompts"] / "prompts.jsonl", "--output", out["inference"], "--project", args.project, "--location", args.location)
    call("evaluate", "--responses", out["inference"] / "raw_responses.jsonl", "--labels", out["targets"] / "sealed_labels.jsonl", "--output", out["evaluation"])


if __name__ == "__main__":
    main()
