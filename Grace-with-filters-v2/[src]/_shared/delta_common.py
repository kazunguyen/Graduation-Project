"""Small, dependency-light helpers shared by Delta-GRACE stages.

The helpers intentionally keep labels out of retrieval features.  Labels are
carried only as sealed evaluation metadata after a candidate has been chosen.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_ROOT = PROJECT_ROOT / "[CONTRACT]"
EVALUATION_CONTRACT = PROJECT_ROOT.parent / "STANDARD_FOR_ALL_INFERENCES" / "evaluation_contract.yaml"


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_evaluation_contract() -> dict[str, Any]:
    """Load the single authoritative contract, not a hand-copied config."""
    try:
        import yaml
    except ImportError as exc:
        raise SystemExit("PyYAML is required; install requirements-cpu.txt") from exc
    if not EVALUATION_CONTRACT.is_file():
        raise FileNotFoundError(f"Missing evaluation contract: {EVALUATION_CONTRACT}")
    payload = yaml.safe_load(EVALUATION_CONTRACT.read_text(encoding="utf-8"))
    if payload.get("contract_version") != "evaluation_contract_v2":
        raise ValueError("Unsupported evaluation contract version")
    return payload


def contract_path(relative_path: str) -> Path:
    return (EVALUATION_CONTRACT.parent / relative_path).resolve()


def load_canonical_schema(dataset: str) -> dict[str, Any]:
    contract = load_evaluation_contract()
    path = contract_path(contract["dataset_split"][dataset]["canonical_schema"])
    try:
        import yaml
    except ImportError as exc:
        raise SystemExit("PyYAML is required; install requirements-cpu.txt") from exc
    schema = yaml.safe_load(path.read_text(encoding="utf-8"))
    if schema.get("schema_version") != "canonical_dataset_v1":
        raise ValueError("Unsupported canonical schema version")
    return schema


def git_commit_sha() -> str | None:
    try:
        return subprocess.check_output(["git", "-C", str(PROJECT_ROOT.parent), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


def contract_provenance() -> dict[str, Any]:
    contract = load_evaluation_contract()
    dataset_manifest = contract_path(contract["run_tracking"]["dataset_manifest"])
    return {
        "contract_path": str(EVALUATION_CONTRACT),
        "contract_sha256": sha256_file(EVALUATION_CONTRACT),
        "contract_version": contract["contract_version"],
        "git_commit_sha": git_commit_sha(),
        "dataset_manifest_path": str(dataset_manifest),
        "dataset_manifest_sha256": sha256_file(dataset_manifest),
    }


def stable_id(prefix: str, *parts: object) -> str:
    joined = "\x1f".join("" if value is None else str(value) for value in parts)
    return f"{prefix}:{sha256_text(joined)[:24]}"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            count += 1
    return count


def read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at {path}:{line_number}") from exc


TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
GUARD_RE = re.compile(r"\b(?:if|while|for)\s*\(([^\n{}]+)\)")


def tokens(code: str) -> list[str]:
    return [item.lower() for item in TOKEN_RE.findall(code)]


def identifiers(code: str) -> set[str]:
    return set(tokens(code))


def calls(code: str) -> set[str]:
    return {item.lower() for item in CALL_RE.findall(code)}


def guards(code: str) -> list[str]:
    return [" ".join(item.split()) for item in GUARD_RE.findall(code)]


def jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 0.0
    return len(left & right) / len(left | right)


def binary_metrics(rows: Iterable[dict[str, Any]], *, prediction_key: str = "prediction", label_key: str = "sealed_label") -> dict[str, Any]:
    """Compute the shared binary metrics; invalid responses remain coverage data."""
    materialized = list(rows)
    tp = sum(row[prediction_key] == 1 and row[label_key] == 1 for row in materialized)
    tn = sum(row[prediction_key] == 0 and row[label_key] == 0 for row in materialized)
    fp = sum(row[prediction_key] == 1 and row[label_key] == 0 for row in materialized)
    fn = sum(row[prediction_key] == 0 and row[label_key] == 1 for row in materialized)

    def ratio(numerator: int, denominator: int) -> float | None:
        return None if denominator == 0 else numerator / denominator

    precision = ratio(tp, tp + fp)
    recall = ratio(tp, tp + fn)
    f1 = None if precision is None or recall is None or precision + recall == 0 else 2 * precision * recall / (precision + recall)
    specificity = ratio(tn, tn + fp)
    denominator = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return {
        "n": len(materialized),
        "confusion_matrix": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        "accuracy": ratio(tp + tn, len(materialized)),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "specificity": specificity,
        "balanced_accuracy": None if recall is None or specificity is None else (recall + specificity) / 2,
        "mcc": None if denominator == 0 else (tp * tn - fp * fn) / denominator,
        "predicted_vulnerable_rate": ratio(tp + fp, len(materialized)),
    }


def parquet_columns(path: Path) -> list[str]:
    """Read Parquet schema metadata without loading any row data into memory."""
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise SystemExit("pyarrow is required; install requirements-cpu.txt") from exc
    return list(pq.ParquetFile(path).schema_arrow.names)


def parquet_rows(path: Path, batch_size: int = 1_024) -> Iterable[dict[str, Any]]:
    """Yield Parquet rows in bounded batches instead of materialising the table."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise SystemExit("pyarrow is required; install requirements-cpu.txt") from exc
    parquet = pq.ParquetFile(path)
    for batch in parquet.iter_batches(batch_size=batch_size):
        yield from batch.to_pylist()


def dataset_parquet(dataset: str, split: str) -> Path:
    contract = load_evaluation_contract()
    if dataset not in contract["dataset_split"]:
        raise ValueError(f"Unknown dataset: {dataset}")
    manifest_path = contract_path(contract["run_tracking"]["dataset_manifest"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matches = [item for item in manifest["files"] if item["dataset"] == dataset and item["split"] == split]
    if len(matches) != 1:
        raise FileNotFoundError(f"Expected one manifest entry for {dataset}/{split}, got {matches}")
    path = manifest_path.parent / matches[0]["path"]
    snapshot_root = contract_path(contract["dataset_split"][dataset]["local_snapshot"])
    if not path.is_relative_to(snapshot_root):
        raise ValueError(f"Manifest path escapes contract snapshot root: {path}")
    if not path.is_file():
        raise FileNotFoundError(f"Contract-pinned parquet is missing: {path}")
    return path


def load_targets(dataset: str, split: str, limit: int | None = None, *, include_sealed_label: bool = False) -> list[dict[str, Any]]:
    """Adapt contract-pinned datasets; labels are opt-in for the sealing stage only."""
    canonical = load_canonical_schema(dataset)
    adapter = canonical["adapters"][dataset]
    rows: list[dict[str, Any]] = []
    for row_index, raw in enumerate(parquet_rows(dataset_parquet(dataset, split))):
        code, label = raw[adapter["code"]], raw[adapter["label"]]
        if label not in (0, 1, False, True):
            raise ValueError(f"Non-binary label in {dataset}/{split} at row {row_index}")
        if dataset == "bigvul":
            source_id = f"{raw['codeLink']}#{row_index}"
        elif dataset == "reveal":
            # ReVeal's `hash` identifies a source group, not a unique function
            # row. The contract-pinned parquet row index disambiguates records
            # deterministically while preserving the original hash as a prefix.
            source_id = f"{raw[adapter['source_id']]}#{row_index}"
        else:
            source_id = str(raw[adapter["source_id"]])
        project = raw.get(adapter["project"]) if adapter.get("project") else None
        commit = raw.get(adapter["commit_id"]) if adapter.get("commit_id") else None
        code = str(code)
        record_id = f"{dataset}:{split}:{source_id}"
        target = {
            "record_id": record_id,
            "dataset": dataset,
            "split": split,
            "source_id": source_id,
            "canonical_split_id": stable_id("canonical_split", dataset, split, source_id),
            "project": project or "unknown",
            "commit_id": commit,
            "code": code,
            "code_hash": sha256_text(code),
            "code_sha256": sha256_text(code),
        }
        if include_sealed_label:
            target["sealed_label"] = int(label)
        rows.append(target)
        if limit is not None and len(rows) >= limit:
            break
    return rows
