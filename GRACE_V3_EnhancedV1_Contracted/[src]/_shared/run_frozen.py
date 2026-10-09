"""Run a GRACE V3/V4 pipeline from one immutable YAML selection.

The YAML owns experimental choices.  Joern and Vertex values are machine
settings supplied through arguments/environment and are recorded in the ledger.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve()
PROJECT_ROOT = Path(os.environ.get("GRACE_PROJECT_ROOT", str(HERE.parents[2]))).resolve()
sys.path.insert(0, str(PROJECT_ROOT / "[src]" / "_shared"))
from contract_runtime import load_frozen_run, provenance  # noqa: E402


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def load_shared_project_env() -> None:
    """Load only Vertex routing settings from Graduation-Project/.env.

    Explicit process environment variables take precedence. Secret credentials
    are not read or copied; Google auth continues to use ADC as usual.
    """
    env_file = PROJECT_ROOT.parent / ".env"
    if not env_file.is_file():
        return
    wanted = {"VERTEX_PROJECT", "VERTEX_LOCATION"}
    for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, separator, raw_value = line.partition("=")
        key = key.strip()
        if not separator or key not in wanted or key in os.environ:
            continue
        raw_value = raw_value.strip()
        if raw_value.startswith(("'", '"')):
            parsed = shlex.split(raw_value, comments=True)
            value = parsed[0] if parsed else ""
        else:
            value = raw_value.split("#", 1)[0].strip()
        if value:
            os.environ[key] = value


def file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    load_shared_project_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-config", type=Path, required=True, help="Frozen YAML under [CONTRACT]/runs")
    parser.add_argument("--stage", choices=("audit", "targets", "graphs", "retrieve", "prompts", "infer", "evaluate", "all"), default="all")
    parser.add_argument("--joern-home", type=Path, default=os.environ.get("JOERN_HOME"))
    parser.add_argument("--vertex-project", default=os.environ.get("VERTEX_PROJECT"))
    parser.add_argument("--vertex-location", default=os.environ.get("VERTEX_LOCATION"))
    parser.add_argument("--retrieval-workers", type=int, default=1, help="CPU processes for the retrieval stage")
    args = parser.parse_args()
    if args.retrieval_workers < 1:
        raise ValueError("--retrieval-workers must be at least 1")

    frozen = load_frozen_run(args.run_config)
    run_id, dataset, split = frozen["run_id"], frozen["dataset"], frozen["split"]
    src = PROJECT_ROOT / "[src]"
    engine = HERE.parent / "pipeline.py"
    output = {
        "audit": src / "00_contract_audit" / "output" / run_id,
        "targets": src / "01_target_manifest" / "output" / run_id,
        "graphs": src / "02_graph_evidence" / "output" / run_id,
        "retrieve": src / ("03_v1_retrieval" if frozen["version"].startswith("v3") else "03_v2_retrieval") / "output" / run_id,
        "prompts": src / "04_prompt_freeze" / "output" / run_id,
        "infer": src / "05_inference" / "output" / run_id,
        "evaluate": src / "06_evaluation" / "output" / run_id,
    }
    ledger = output["audit"] / "run_ledger.json"
    runtime = {
        "run_config_path": str(frozen["path"]), "run_config_sha256": frozen["sha256"],
        "frozen_selection": {key: frozen[key] for key in ("run_id", "version", "purpose", "dataset", "split", "target_limit", "retrieval", "graph", "execution")},
        "contract_provenance": provenance(),
        "machine_settings": {"joern_home": str(args.joern_home) if args.joern_home else None, "vertex_project": args.vertex_project, "vertex_location": args.vertex_location, "retrieval_workers": args.retrieval_workers},
        "outputs": {key: str(value) for key, value in output.items()},
    }
    write_json(ledger, runtime)
    if args.stage == "audit":
        print(f"FROZEN: {run_id}; ledger={ledger}")
        return

    def execute(stage: str, command: list[str]) -> None:
        if args.stage not in {stage, "all"}:
            return
        subprocess.run([sys.executable, str(engine), *command], check=True)

    target_command = ["targets", "--dataset", dataset, "--split", split, "--output", str(output["targets"])]
    if frozen["target_limit"] is not None:
        target_command.extend(["--limit", str(frozen["target_limit"])])
    execute("targets", target_command)
    if args.stage in {"graphs", "all"}:
        if not args.joern_home:
            raise ValueError("JOERN_HOME or --joern-home is required for the graph stage")
        execute("graphs", ["graphs", "--targets", str(output["targets"] / "targets.jsonl"), "--joern-home", str(args.joern_home), "--output", str(output["graphs"]), "--timeout", str(frozen["execution"]["joern_timeout_seconds"]), "--workers", str(frozen["execution"].get("joern_workers", 4))])
    execute("retrieve", ["retrieve", "--dataset", dataset, "--split", split, "--targets", str(output["targets"] / "targets.jsonl"), "--output", str(output["retrieve"]), "--variant", "v3" if frozen["version"].startswith("v3") else "v4", "--selector", frozen["retrieval"]["selector"], "--per-class", str(frozen["retrieval"]["per_class"]), "--workers", str(args.retrieval_workers)])
    execute("prompts", ["prompts", "--dataset", dataset, "--split", split, "--retrievals", str(output["retrieve"] / "retrievals.jsonl"), "--graphs", str(output["graphs"] / "graphs.jsonl"), "--output", str(output["prompts"]), "--variant", "v3" if frozen["version"].startswith("v3") else "v4", "--graph-view", frozen["graph"]["view"], "--selector", frozen["retrieval"]["selector"]])
    if args.stage in {"infer", "all"}:
        if not args.vertex_project or not args.vertex_location:
            raise ValueError("VERTEX_PROJECT and VERTEX_LOCATION environment variables (or arguments) are required for inference")
        execute("infer", ["infer", "--dataset", dataset, "--split", split, "--prompts", str(output["prompts"] / "prompts.jsonl"), "--output", str(output["infer"]), "--project", args.vertex_project, "--location", args.vertex_location])
    execute("evaluate", ["evaluate", "--responses", str(output["infer"] / "raw_responses.jsonl"), "--labels", str(output["targets"] / "sealed_labels.jsonl"), "--output", str(output["evaluate"])])

    runtime["artifact_hashes"] = {
        "targets": file_sha256(output["targets"] / "targets.jsonl"),
        "sealed_labels": file_sha256(output["targets"] / "sealed_labels.jsonl"),
        "graphs": file_sha256(output["graphs"] / "graphs.jsonl"),
        "retrievals": file_sha256(output["retrieve"] / "retrievals.jsonl"),
        "prompts": file_sha256(output["prompts"] / "prompts.jsonl"),
        "raw_responses": file_sha256(output["infer"] / "raw_responses.jsonl"),
    }
    write_json(ledger, runtime)
    print(f"COMPLETE: frozen run {run_id}; ledger={ledger}")


if __name__ == "__main__":
    main()
