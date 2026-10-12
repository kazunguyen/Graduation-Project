"""GEPA prompt optimization using disjoint contract train and validation splits."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PROJECT = ROOT / "GRACE_V3_EnhancedV1_Contracted"
DELTA_SHARED = ROOT / "Grace-with-filters-v2" / "[src]" / "_shared"
sys.path.insert(0, str(PROJECT / "[src]" / "_shared"))
sys.path.insert(0, str(DELTA_SHARED))
from delta_common import load_targets  # noqa: E402


def sample(rows: list[dict], cap_per_class: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    chosen = []
    for label in (0, 1):
        group = [r for r in rows if int(r["sealed_label"]) == label]
        rng.shuffle(group)
        chosen.extend(group[:cap_per_class])
    return sorted(chosen, key=lambda row: row["record_id"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=("devign", "reveal"), required=True)
    ap.add_argument("--project", default=os.environ.get("VERTEX_PROJECT"), required=not bool(os.environ.get("VERTEX_PROJECT")))
    ap.add_argument("--location", default=os.environ.get("VERTEX_LOCATION"), required=not bool(os.environ.get("VERTEX_LOCATION")))
    ap.add_argument("--train-cap-per-class", type=int, default=64)
    ap.add_argument("--validation-cap-per-class", type=int, default=64)
    args = ap.parse_args()

    import dspy
    from contract_runtime import run_config
    import yaml
    protocol_path = ROOT / "GRACE_V5_V1_GEPA_Contracted" / "[CONTRACT]" / "prompt_optimization_protocol.yaml"
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    if protocol.get("allow_test_during_optimization") is not False:
        raise ValueError("GEPA protocol must forbid test use during optimization")
    if protocol.get("train_split") != "train" or protocol.get("candidate_selection_split") != "validation" or protocol.get("final_evaluation_split") != "test":
        raise ValueError("GEPA split protocol does not preserve train/validation/test separation")
    cfg = run_config(args.dataset, "train")
    model = cfg["backbone_llm"]["model"]
    from google import genai
    from google.genai import types

    class VertexLM(dspy.LM):
        """Minimal DSPy LM adapter over Vertex GenAI; call trace is persisted."""
        def __init__(self):
            super().__init__(model=model)
            self.client = genai.Client(vertexai=True, project=args.project, location=args.location)
            self.history = []
        def __call__(self, prompt=None, messages=None, **kwargs):
            if messages:
                prompt = "\n".join(f"{m['role']}: {m['content']}" for m in messages)
            result = self.client.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=256, seed=42),
            )
            text = result.text or ""
            self.history.append({"prompt_sha256": hashlib.sha256(str(prompt).encode()).hexdigest(), "response": text})
            return [text]

    train_all = load_targets(args.dataset, "train", include_sealed_label=True)
    valid_all = load_targets(args.dataset, "validation", include_sealed_label=True)
    train = sample(train_all, int(protocol["train_cap_per_class"]), int(protocol["train_sampling_seed"]))
    valid = sample(valid_all, int(protocol["validation_cap_per_class"]), int(protocol["validation_sampling_seed"]))
    if {r["record_id"] for r in train} & {r["record_id"] for r in valid}:
        raise RuntimeError("GEPA train/validation record overlap detected")

    lm = VertexLM()
    dspy.settings.configure(lm=lm)

    class VulnSignature(dspy.Signature):
        """Determine whether the C/C++ function contains an exploitable vulnerability."""
        code: str = dspy.InputField()
        prediction: str = dspy.OutputField(desc="exactly 0 (safe) or 1 (vulnerable)")

    class Detector(dspy.Module):
        def __init__(self):
            super().__init__()
            self.classify = dspy.Predict(VulnSignature)
        def forward(self, code):
            return self.classify(code=code)

    def example(row):
        return dspy.Example(code=row["code"][:3000], prediction=str(int(row["sealed_label"]))).with_inputs("code")

    trainset = [example(row) for row in train]
    valset = [example(row) for row in valid]

    def metric(gold, pred, trace=None, pred_name=None, pred_trace=None):
        raw = str(getattr(pred, "prediction", "")).strip()
        observed = raw if raw in {"0", "1"} else None
        expected = str(getattr(gold, "prediction", ""))
        return float(observed == expected)

    optimizer = dspy.GEPA(metric=metric, auto=protocol["auto"], reflection_lm=lm)
    compiled = optimizer.compile(student=Detector(), trainset=trainset, valset=valset)
    out = ROOT / "GRACE_V5_V1_GEPA_Contracted" / "[src]" / "00_gepa_optimization" / "output" / args.dataset
    out.mkdir(parents=True, exist_ok=True)
    compiled.save(str(out / "gepa_program.json"))
    optimized = ""
    for _, parameter in compiled.named_parameters():
        signature = getattr(parameter, "signature", None)
        instructions = getattr(signature, "instructions", "")
        if instructions:
            optimized = str(instructions)
            break
    if not optimized:
        raise RuntimeError("Could not extract GEPA-compiled instruction; refusing to run with an unoptimized prompt")
    (out / "optimized_instruction.txt").write_text(optimized.strip() + "\n", encoding="utf-8")
    manifest = {
        "dataset": args.dataset, "model": model, "optimizer": "DSPy GEPA",
        "protocol_path": str(protocol_path), "protocol_sha256": hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
        "metric": "per-example accuracy; with balanced stratified train and validation subsets, candidate selection is class-balanced",
        "auto": "light", "train_split": "train", "selection_split": "validation", "test_used_for_optimization": False,
        "train_ids": [r["record_id"] for r in train], "validation_ids": [r["record_id"] for r in valid],
        "train_ids_sha256": hashlib.sha256("\n".join(r["record_id"] for r in train).encode()).hexdigest(),
        "validation_ids_sha256": hashlib.sha256("\n".join(r["record_id"] for r in valid).encode()).hexdigest(),
        "compiled_program": str(out / "gepa_program.json"),
        "optimized_instruction_sha256": hashlib.sha256((out / "optimized_instruction.txt").read_bytes()).hexdigest(),
        "call_trace": lm.history,
    }
    (out / "optimization_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"GEPA complete for {args.dataset}; train={len(train)}, validation={len(valid)}; {out}")


if __name__ == "__main__":
    main()
