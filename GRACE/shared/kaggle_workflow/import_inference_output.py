"""Validate a downloaded Kaggle inference output and import it for Ext20."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


PROJECT_ROOT = Path(__file__).resolve().parents[3]
GRACE_ROOT = PROJECT_ROOT / "GRACE"
DEFAULT_DESTINATION = GRACE_ROOT / "runs" / "final"
DEFAULT_RUNTIME_LOCK = GRACE_ROOT / "shared" / "kaggle_workflow" / "inference_runtime_lock.json"
DEFAULT_METADATA = (PROJECT_ROOT / "ext20-reproduction" / "GRACE-summary" /
                    "grace-notebook-experiments" / "runs" /
                    "grace-research-offline-v2" / "inputs.parquet")
COUNTS = {
    ("devign", "validation"): 2732,
    ("devign", "test"): 2732,
    ("reveal", "validation"): 2273,
    ("reveal", "test"): 2274,
}
MODEL_PATTERN = re.compile(r"^[0-9a-f]{64}$")
ARM_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")
REQUIRED_FIELDS = {
    "id", "dataset", "split", "arm", "seed", "model_sha256",
    "logprob_0", "logprob_1", "s",
}


@dataclass
class SourceGroup:
    dataset: str
    seed: int
    name: str
    record_name: str
    record_bytes: bytes
    run_manifest_name: str | None
    run_manifest_bytes: bytes | None


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _scan_string(text: str, start: int) -> int:
    if text[start] != '"':
        raise ValueError("expected a JSON string")
    i = start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == '"':
            return i + 1
        else:
            i += 1
    raise ValueError("unterminated JSON string")


def _skip_value(text: str, start: int) -> int:
    i = start
    while i < len(text) and text[i].isspace():
        i += 1
    if i >= len(text):
        raise ValueError("missing JSON value")
    if text[i] == '"':
        return _scan_string(text, i)
    if text[i] in "[{":
        stack = ["]" if text[i] == "[" else "}"]
        i += 1
        while i < len(text) and stack:
            char = text[i]
            if char == '"':
                i = _scan_string(text, i)
                continue
            if char == "[":
                stack.append("]")
            elif char == "{":
                stack.append("}")
            elif char in "]}":
                if char != stack[-1]:
                    raise ValueError("unbalanced JSON container")
                stack.pop()
            i += 1
        if stack:
            raise ValueError("unterminated JSON container")
        return i
    while i < len(text) and text[i] not in ",}":
        i += 1
    return i


def selected_fields(line: str, wanted: set[str]) -> dict:
    """Decode only selected top-level JSON fields (notably, never test labels)."""
    i = 0
    while i < len(line) and line[i].isspace():
        i += 1
    if i >= len(line) or line[i] != "{":
        raise ValueError("record line must be a JSON object")
    i += 1
    selected = {}
    while True:
        while i < len(line) and (line[i].isspace() or line[i] == ","):
            i += 1
        if i >= len(line) or line[i] == "}":
            break
        end_key = _scan_string(line, i)
        key = json.loads(line[i:end_key])
        i = end_key
        while i < len(line) and line[i].isspace():
            i += 1
        if i >= len(line) or line[i] != ":":
            raise ValueError("missing colon after record field")
        i += 1
        while i < len(line) and line[i].isspace():
            i += 1
        start_value = i
        end_value = _skip_value(line, start_value)
        if key in wanted:
            selected[key] = json.loads(line[start_value:end_value])
        i = end_value
    return selected


def _relative_group(name: str, split: str) -> tuple[str, int] | None:
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if len(parts) < 5 or parts[-1] != "records.jsonl" or parts[-2] != split:
        return None
    dataset, seed_name = parts[-3], parts[-4]
    if dataset not in {"devign", "reveal"} or not seed_name.startswith("seed_"):
        return None
    try:
        seed = int(seed_name.removeprefix("seed_"))
    except ValueError:
        return None
    return dataset, seed


def discover_directory(source: Path, split: str) -> list[SourceGroup]:
    if source.is_file():
        if source.name != "records.jsonl":
            raise ValueError("a direct file source must be named records.jsonl")
        candidates = [source]
    elif source.is_dir():
        candidates = sorted(source.rglob("records.jsonl"))
    else:
        raise FileNotFoundError(f"source does not exist: {source}")

    groups = []
    for record_path in candidates:
        rel = (record_path.relative_to(source).as_posix()
               if source.is_dir() else record_path.as_posix())
        group = _relative_group(rel, split)
        if group is None:
            # A direct records.jsonl path is allowed when its parent follows the
            # documented seed/dataset/split layout.
            group = _relative_group(record_path.as_posix(), split)
        if group is None:
            continue
        dataset, seed = group
        manifest_path = record_path.with_name("run_manifest.json")
        groups.append(SourceGroup(
            dataset=dataset, seed=seed, name=f"seed_{seed}/{dataset}/{split}",
            record_name=str(record_path), record_bytes=record_path.read_bytes(),
            run_manifest_name=str(manifest_path) if manifest_path.is_file() else None,
            run_manifest_bytes=manifest_path.read_bytes() if manifest_path.is_file() else None,
        ))
    return groups


def discover_zip(source: Path, split: str) -> list[SourceGroup]:
    groups = []
    with zipfile.ZipFile(source) as archive:
        names = set(archive.namelist())
        for name in sorted(names):
            group = _relative_group(name, split)
            if group is None:
                continue
            dataset, seed = group
            parent = str(PurePosixPath(name).parent)
            manifest_name = f"{parent}/run_manifest.json"
            groups.append(SourceGroup(
                dataset=dataset, seed=seed, name=f"seed_{seed}/{dataset}/{split}",
                record_name=f"{source}!{name}", record_bytes=archive.read(name),
                run_manifest_name=(f"{source}!{manifest_name}" if manifest_name in names else None),
                run_manifest_bytes=(archive.read(manifest_name) if manifest_name in names else None),
            ))
    return groups


def load_validation_metadata(path: Path, dataset: str) -> dict[str, tuple[int, str]]:
    try:
        import pyarrow.parquet as parquet
    except ImportError as exc:
        raise RuntimeError("Validation import requires pyarrow; install ext20-reproduction/requirements-lock.txt") from exc
    table = parquet.read_table(
        path, columns=["split", "dataset", "id", "target_label", "group_id"],
        filters=[("split", "==", "validation"), ("dataset", "==", dataset)],
    )
    result = {}
    for row in table.to_pylist():
        uid = str(row["id"])
        label = row["target_label"]
        group = row["group_id"]
        if type(label) is not int or label not in (0, 1) or group is None:
            raise ValueError(f"invalid frozen validation metadata for {dataset}:{uid}")
        if uid in result:
            raise ValueError(f"duplicate frozen validation ID: {dataset}:{uid}")
        result[uid] = (label, str(group))
    expected = COUNTS[dataset, "validation"]
    if len(result) != expected:
        raise ValueError(f"{dataset}: metadata has {len(result)} validation rows; expected {expected}")
    return result


def load_split_ids(path: Path, dataset: str, split: str) -> set[str]:
    """Read IDs only. For test, this function never projects target labels."""
    try:
        import pyarrow.parquet as parquet
    except ImportError as exc:
        raise RuntimeError("Ext20 import requires pyarrow; install ext20-reproduction/requirements-lock.txt") from exc
    table = parquet.read_table(
        path, columns=["split", "dataset", "id"],
        filters=[("split", "==", split), ("dataset", "==", dataset)],
    )
    ids = [str(row["id"]) for row in table.to_pylist()]
    result = set(ids)
    expected = COUNTS[dataset, split]
    if len(ids) != expected or len(result) != expected:
        raise ValueError(f"{dataset}/{split}: metadata IDs do not match expected census {expected}")
    return result


def validate_group(group: SourceGroup, arm: str, split: str, model_sha: str,
                   metadata_path: Path) -> tuple[bytes, dict]:
    if group.dataset not in {"devign", "reveal"}:
        raise ValueError(f"unsupported dataset in output path: {group.dataset}")
    expected_count = COUNTS[group.dataset, split]
    raw_lines = [line for line in group.record_bytes.splitlines() if line.strip()]
    if len(raw_lines) != expected_count:
        raise ValueError(f"{group.name}: found {len(raw_lines)} records; expected {expected_count}")

    source_manifest = None
    manifest_sha = None
    if group.run_manifest_bytes is None:
        raise ValueError(f"{group.name}: run_manifest.json is required")
    source_manifest = json.loads(group.run_manifest_bytes)
    manifest_sha = sha256_bytes(group.run_manifest_bytes)
    expected_identity = {
        "dataset": group.dataset,
        "split": split,
        "arm": arm,
        "seed": group.seed,
        "model_sha256": model_sha,
    }
    mismatched_identity = {
        key: (source_manifest.get(key), expected)
        for key, expected in expected_identity.items()
        if source_manifest.get(key) != expected
    }
    if mismatched_identity:
        raise ValueError(f"{group.name}: run_manifest identity mismatch: {mismatched_identity}")
    count = source_manifest.get("count")
    if count is None or int(count) != expected_count:
        raise ValueError(f"{group.name}: run_manifest count {count} differs from {expected_count}")
    record_hash = source_manifest.get("records_sha256")
    if not isinstance(record_hash, str) or record_hash != sha256_bytes(group.record_bytes):
        raise ValueError(f"{group.name}: run_manifest records_sha256 mismatch")

    validation_meta = (load_validation_metadata(metadata_path, group.dataset)
                       if split == "validation" else None)
    expected_ids = (set(validation_meta) if validation_meta is not None
                    else load_split_ids(metadata_path, group.dataset, split))
    seen = set()
    output_lines = []
    for line_bytes in raw_lines:
        try:
            line = line_bytes.decode("utf-8")
            # Test labels are deliberately excluded from the parsed field set.
            row = (json.loads(line) if split == "validation" else
                   selected_fields(line, REQUIRED_FIELDS | {"valid", "response_valid"}))
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError(f"{group.name}: invalid JSONL record") from exc
        missing = REQUIRED_FIELDS - row.keys()
        if missing:
            raise ValueError(f"{group.name}: missing Ext20 fields {sorted(missing)}")
        uid = str(row["id"])
        if uid in seen:
            raise ValueError(f"{group.name}: duplicate ID {uid}")
        seen.add(uid)
        identity = (row["dataset"], row["split"], row["arm"], int(row["seed"]))
        if identity != (group.dataset, split, arm, group.seed):
            raise ValueError(f"{group.name}: record identity mismatch at {uid}: {identity}")
        if row["model_sha256"] != model_sha:
            raise ValueError(f"{group.name}: model SHA mismatch at {uid}")
        if row.get("valid") is False:
            raise ValueError(f"{group.name}: invalid score at {uid}")
        for field in ("logprob_0", "logprob_1", "s"):
            value = row[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{group.name}: invalid {field} at {uid}")
        if not 0 <= float(row["s"]) <= 1:
            raise ValueError(f"{group.name}: probability s outside [0,1] at {uid}")
        if split == "validation":
            if uid not in validation_meta:
                raise ValueError(f"{group.name}: ID is absent from frozen validation metadata: {uid}")
            label, canonical_group = validation_meta[uid]
            if "label" in row and int(row["label"]) != label:
                raise ValueError(f"{group.name}: source label mismatch at {uid}")
            if row.get("group") is not None and str(row["group"]) != canonical_group:
                raise ValueError(f"{group.name}: source group mismatch at {uid}")
            row["label"] = label
            row["group"] = canonical_group
            output_lines.append(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        else:
            # Preserve the source line byte-for-byte; don't deserialize test labels.
            output_lines.append(line + "\n")
    if seen != expected_ids:
        missing_ids = len(expected_ids - seen)
        unexpected_ids = len(seen - expected_ids)
        raise ValueError(f"{group.name}: ID coverage mismatch (missing={missing_ids}, unexpected={unexpected_ids})")

    canonical_bytes = "".join(output_lines).encode("utf-8")
    normalized_manifest = {
        "schema": "ext20_inference_import_v1",
        "dataset": group.dataset,
        "split": split,
        "arm": arm,
        "seed": group.seed,
        "count": len(seen),
        "records_sha256": sha256_bytes(canonical_bytes),
        "source_records_sha256": sha256_bytes(group.record_bytes),
        "source_run_manifest_sha256": manifest_sha,
        "model_sha256": model_sha,
        "validation_metadata_joined": split == "validation",
        "test_labels_read": False if split == "test" else None,
    }
    import_manifest = {
        **normalized_manifest,
        "source": group.record_name,
        "metadata_parquet": str(metadata_path) if split == "validation" else None,
        "metadata_parquet_sha256": sha256_file(metadata_path) if split == "validation" else None,
        "imported_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return canonical_bytes, {"run_manifest": normalized_manifest,
                             "import_manifest": import_manifest,
                             "source_run_manifest": group.run_manifest_bytes}


def atomic_write(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def import_group(group: SourceGroup, arm: str, split: str, model_sha: str,
                 metadata_path: Path, replace: bool) -> Path:
    canonical, manifests = validate_group(group, arm, split, model_sha, metadata_path)
    destination = DEFAULT_DESTINATION / group.dataset / split / arm / str(group.seed)
    output_path = destination / "records.jsonl"
    import_path = destination / "import_manifest.json"
    source_path = destination / "source_records.jsonl"
    files = {
        output_path: canonical,
        source_path: group.record_bytes,
        destination / "run_manifest.json": json_bytes(manifests["run_manifest"]),
        import_path: json_bytes(manifests["import_manifest"]),
    }
    if manifests["source_run_manifest"] is not None:
        files[destination / "source_run_manifest.json"] = manifests["source_run_manifest"]

    if output_path.exists():
        prior = None
        if import_path.is_file():
            try:
                prior = json.loads(import_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                prior = None
        if prior and prior.get("source_records_sha256") == manifests["import_manifest"]["source_records_sha256"]:
            print(f"unchanged: {output_path}")
            return output_path
        if not replace:
            raise FileExistsError(f"{output_path} already contains a different import; rerun with --replace")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = destination / "superseded_imports" / stamp
        for old_path in files:
            if old_path.is_file():
                relative = old_path.relative_to(destination)
                backup_path = backup / relative
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old_path, backup_path)

    for path, value in files.items():
        atomic_write(path, value)
    print(f"imported {group.dataset}/{split}/{arm}/{group.seed}: {len(canonical.splitlines())} rows -> {output_path}")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", required=True, help="For example B0, B1-shuf, or B3-nodiff")
    parser.add_argument("--split", required=True, choices=("validation", "test"))
    parser.add_argument("--source", required=True, type=Path,
                        help="folder downloaded by kaggle kernels output, a ZIP, or one records.jsonl")
    parser.add_argument("--metadata-parquet", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--runtime-lock", type=Path, default=DEFAULT_RUNTIME_LOCK)
    parser.add_argument("--replace", action="store_true",
                        help="back up the current import before replacing it with different output")
    args = parser.parse_args()

    if not ARM_PATTERN.fullmatch(args.arm):
        raise SystemExit("arm must contain only letters, digits, and hyphens")
    source = args.source.expanduser().resolve()
    metadata_path = args.metadata_parquet.resolve()
    runtime_path = args.runtime_lock.resolve()
    if not metadata_path.is_file():
        raise FileNotFoundError(f"Ext20 metadata parquet is missing: {metadata_path}")
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    model_sha = runtime.get("model", {}).get("sha256")
    if not isinstance(model_sha, str) or not MODEL_PATTERN.fullmatch(model_sha):
        raise ValueError(f"invalid model SHA in runtime lock: {runtime_path}")

    groups = discover_zip(source, args.split) if source.is_file() and zipfile.is_zipfile(source) else discover_directory(source, args.split)
    selected = []
    seen_groups = set()
    for group in groups:
        if not group.name.endswith(f"/{group.dataset}/{args.split}"):
            raise ValueError(f"invalid output group path: {group.record_name}")
        key = (group.dataset, group.seed)
        if key in seen_groups:
            raise ValueError(f"duplicate output group in source: {group.dataset}/{args.split}/seed_{group.seed}")
        seen_groups.add(key)
        selected.append(group)
    if not selected:
        raise FileNotFoundError(f"no seed_*/{{dataset}}/{args.split}/records.jsonl found under {source}")

    # Validate every group before importing any of them, to avoid a partial batch.
    for group in selected:
        validate_group(group, args.arm, args.split, model_sha, metadata_path)
    for group in selected:
        import_group(group, args.arm, args.split, model_sha, metadata_path, args.replace)


if __name__ == "__main__":
    main()
