"""Build a leakage-aware feature index for the new Devign manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

import numpy as np


NORMALIZER_VERSION = "c_cpp_comment_preserving_v1"
DANGEROUS_APIS = (
    "strcpy",
    "strcat",
    "sprintf",
    "gets",
    "memcpy",
    "memmove",
    "scanf",
    "fscanf",
    "realloc",
    "malloc",
    "calloc",
    "free",
)
CONTROL_KEYWORDS = ("if", "else", "for", "while", "switch", "case", "goto", "return")
TOKEN_PATTERN = re.compile(r"[A-Za-z_]\w*|\d+|[^\s]")


def normalize_code(code: str) -> str:
    out: list[str] = []
    index = 0
    state = "normal"
    while index < len(code):
        char = code[index]
        next_char = code[index + 1] if index + 1 < len(code) else ""
        if state == "normal":
            if char == "/" and next_char == "/":
                state = "line_comment"
                index += 2
                continue
            if char == "/" and next_char == "*":
                state = "block_comment"
                index += 2
                continue
            out.append(char)
            if char == '"':
                state = "string"
            elif char == "'":
                state = "character"
        elif state == "line_comment":
            if char in "\r\n":
                out.append(" ")
                state = "normal"
        elif state == "block_comment":
            if char == "*" and next_char == "/":
                out.append(" ")
                index += 1
                state = "normal"
        else:
            out.append(char)
            if char == "\\" and index + 1 < len(code):
                index += 1
                out.append(code[index])
            elif (state == "string" and char == '"') or (state == "character" and char == "'"):
                state = "normal"
        index += 1
    return re.sub(r"\s+", " ", "".join(out)).strip()


def code_hash(code: str) -> str:
    return hashlib.sha256(normalize_code(code).encode("utf-8")).hexdigest()


def static_features(code: str) -> dict[str, int]:
    normalized = normalize_code(code)
    tokens = TOKEN_PATTERN.findall(normalized)
    identifiers = [token for token in tokens if token[0].isalpha() or token[0] == "_"]
    lower_code = normalized.lower()
    return {
        "raw_char_count": len(code),
        "normalized_char_count": len(normalized),
        "line_count": code.count("\n") + 1,
        "token_count": len(tokens),
        "unique_token_count": len(set(tokens)),
        "identifier_count": len(identifiers),
        "call_site_count": len(re.findall(r"\b[A-Za-z_]\w*\s*\(", normalized)),
        "asterisk_count": normalized.count("*"),
        "array_access_count": normalized.count("["),
        "pointer_arrow_count": normalized.count("->"),
        "control_keyword_count": sum(len(re.findall(rf"\b{keyword}\b", lower_code)) for keyword in CONTROL_KEYWORDS),
        "dangerous_api_count": sum(len(re.findall(rf"\b{api}\s*\(", lower_code)) for api in DANGEROUS_APIS),
    }


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temporary, path)


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def parse_args() -> argparse.Namespace:
    step_root = Path(__file__).resolve().parents[1]
    input_dir = step_root / "input" / "devign"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=input_dir)
    parser.add_argument("--output-dir", type=Path, default=step_root / "output")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_dir = args.input_dir.resolve()
    output_dir = args.output_dir.resolve()
    expected_outputs = [
        output_dir / "feature_index.jsonl",
        output_dir / "missing_artifacts.jsonl",
        output_dir / "cache_reuse_summary.json",
        output_dir / "cache_provenance.json",
    ]
    if any(path.exists() for path in expected_outputs) and not args.overwrite:
        raise FileExistsError("Output already exists. Pass --overwrite to regenerate Step 02 outputs.")

    paths = {
        "raw": input_dir / "function.json",
        "manifest": input_dir / "manifest.jsonl",
        "step2": input_dir / "v2_step2_data.pkl",
        "bge": input_dir / "v2_step5_bge.npz",
        "train_sbt": input_dir / "v1_train_sbt.pkl",
        "test_sbt": input_dir / "v1_test_sbt.pkl",
        "cpg": input_dir / "v2_step3_cpg.pkl",
        "retrieval": input_dir / "v2_step7_retrieval.pkl",
    }
    missing_files = [name for name, path in paths.items() if not path.is_file()]
    if missing_files:
        raise FileNotFoundError(f"Missing Step 02 input files: {missing_files}")

    raw_records = json.loads(paths["raw"].read_text(encoding="utf-8"))
    manifest = load_jsonl(paths["manifest"])
    old_split = pickle.load(paths["step2"].open("rb"))
    required_old_keys = {"train_code_list", "train_target_list", "test_code_list", "test_target_list"}
    if not required_old_keys.issubset(old_split):
        raise ValueError(f"Historical V2 split missing keys: {sorted(required_old_keys.difference(old_split))}")

    bge = np.load(paths["bge"], mmap_mode="r")
    train_vectors, test_vectors = bge["train_vecs"], bge["test_vecs"]
    train_codes, test_codes = old_split["train_code_list"], old_split["test_code_list"]
    if len(train_vectors) != len(train_codes) or len(test_vectors) != len(test_codes):
        raise ValueError("BGE vectors do not align with historical V2 code lists.")

    train_sbt = pickle.load(paths["train_sbt"].open("rb"))
    test_sbt = pickle.load(paths["test_sbt"].open("rb"))
    cpg = pickle.load(paths["cpg"].open("rb"))
    if len(train_sbt) != len(train_codes) or len(test_sbt) != len(test_codes):
        raise ValueError("SimSBT cache length does not match the historical V2 code lists.")
    if len(cpg["test_graph_verbal_list"]) != len(test_codes):
        raise ValueError("CPG cache does not align with historical V2 test code list.")

    references: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for row, code in enumerate(train_codes):
        references[code_hash(code)]["bge_train_rows"].append(row)
    for row, code in enumerate(test_codes):
        references[code_hash(code)]["bge_test_rows"].append(row)
        references[code_hash(code)]["cpg_test_rows"].append(row)

    index_rows: list[dict[str, Any]] = []
    missing_rows: list[dict[str, Any]] = []
    reuse = Counter()
    for manifest_row in manifest:
        original_index = manifest_row["original_index"]
        raw = raw_records[original_index]
        observed_hash = code_hash(raw["func"])
        if observed_hash != manifest_row["code_hash"]:
            raise AssertionError(f"Manifest hash mismatch for {manifest_row['record_id']}")
        source_refs = references.get(observed_hash, {})

        def choose(name: str) -> int | None:
            candidates = source_refs.get(name, [])
            return candidates[0] if candidates else None

        bge_train_row = choose("bge_train_rows")
        bge_test_row = choose("bge_test_rows")
        cpg_test_row = choose("cpg_test_rows")
        bge_source = "v2_train" if bge_train_row is not None else "v2_test" if bge_test_row is not None else None

        row = {
            **manifest_row,
            "static_features": static_features(raw["func"]),
            "bge_cache_source": bge_source,
            "bge_cache_row": bge_train_row if bge_train_row is not None else bge_test_row,
            "sbt_cache_source": None,
            "sbt_cache_row": None,
            "sbt_cache_status": "requires_regeneration_unverified_historical_order",
            "cpg_cache_source": "v2_test" if cpg_test_row is not None else None,
            "cpg_cache_row": cpg_test_row,
            "historical_retrieval": "prohibited_recompute_per_new_fold",
        }
        index_rows.append(row)

        for artifact, available in (
            ("bge", bge_source is not None),
            ("sbt", False),
            ("cpg", cpg_test_row is not None),
        ):
            reuse[f"{artifact}_{'reused' if available else 'missing'}"] += 1
        # All rows require a new SimSBT artifact; see the provenance rule above.
        missing_rows.append(
            {
                "record_id": manifest_row["record_id"],
                "code_hash": observed_hash,
                "split": manifest_row["split"],
                "needs_bge": bge_source is None,
                "needs_sbt": True,
                "needs_cpg": cpg_test_row is None,
                "retrieval_action": "recompute_per_fold",
            }
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(output_dir / "feature_index.jsonl", index_rows)
    write_jsonl(output_dir / "missing_artifacts.jsonl", missing_rows)
    provenance = {
        "bge": "Reusable after code_hash alignment; it is code-derived and label-free.",
        "sbt": "Not automatically reused. The V1 cache lacks a code-order manifest for its old training partition; regenerate it from the current manifest.",
        "cpg": "Reusable after code_hash alignment; it is code-derived and label-free.",
        "retrieval": "Not reusable. Historical demonstrations were selected from an old train pool and must be recomputed per new fold.",
    }
    atomic_write_json(output_dir / "cache_provenance.json", provenance)
    summary = {
        "dataset": "devign",
        "normalizer_version": NORMALIZER_VERSION,
        "manifest_records": len(manifest),
        "historical_v2_train_records": len(train_codes),
        "historical_v2_test_records": len(test_codes),
        "bge_dimension": int(train_vectors.shape[1]),
        "historical_retrieval_records": len(pickle.load(paths["retrieval"].open("rb"))),
        "reuse": dict(sorted(reuse.items())),
        "missing_any_artifact_records": len(missing_rows),
        "by_split": {
            split: {
                "records": sum(row["split"] == split for row in index_rows),
                "bge_reused": sum(row["split"] == split and row["bge_cache_source"] is not None for row in index_rows),
                "sbt_reused": 0,
                "cpg_reused": sum(row["split"] == split and row["cpg_cache_source"] is not None for row in index_rows),
            }
            for split in ("train", "validation", "test")
        },
    }
    atomic_write_json(output_dir / "cache_reuse_summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Step 02 failed: {error}", file=sys.stderr)
        raise
