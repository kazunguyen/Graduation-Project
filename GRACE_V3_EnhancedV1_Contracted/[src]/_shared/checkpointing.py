"""Durable per-record JSONL checkpoints for long-running GRACE stages."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stage_fingerprint(stage: str, settings: dict[str, Any], inputs: Iterable[Path], source: Path) -> tuple[str, dict[str, Any]]:
    material = {
        "stage": stage,
        "settings": settings,
        "inputs": {str(path.resolve()): file_sha256(path) for path in inputs},
        "stage_code_sha256": file_sha256(source),
    }
    encoded = json.dumps(material, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), material


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, newline="\n") as stream:
        temp = Path(stream.name)
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def atomic_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, newline="\n") as stream:
        temp = Path(stream.name)
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            count += 1
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)
    return count


class JsonlCheckpoint:
    """Append and fsync each completed record; safely resume after a partial tail."""

    def __init__(self, directory: Path, stage: str, fingerprint: str, material: dict[str, Any]):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        stem = f"{stage}.checkpoint.{fingerprint[:16]}"
        self.path = directory / f"{stem}.jsonl"
        self.progress_path = directory / f"{stem}.progress.json"
        self.stage = stage
        self.fingerprint = fingerprint
        self.material = material
        self.rows: dict[str, dict[str, Any]] = {}
        self._load_and_repair_tail()
        self._write_progress("running")

    def _load_and_repair_tail(self) -> None:
        if not self.path.exists():
            return
        with self.path.open("r+b") as stream:
            data = stream.read()
            if data and not data.endswith(b"\n"):
                last_newline = data.rfind(b"\n")
                stream.truncate(last_newline + 1 if last_newline >= 0 else 0)
                data = data[: last_newline + 1] if last_newline >= 0 else b""
        for line_number, raw_line in enumerate(data.splitlines(), start=1):
            try:
                row = json.loads(raw_line)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"Corrupt checkpoint row {self.path}:{line_number}") from exc
            record_id = row.get("record_id")
            if not record_id:
                raise ValueError(f"Checkpoint row has no record_id: {self.path}:{line_number}")
            self.rows[record_id] = row

    def _write_progress(self, status: str) -> None:
        _atomic_json(self.progress_path, {
            "stage": self.stage,
            "status": status,
            "fingerprint": self.fingerprint,
            "record_count": len(self.rows),
            "checkpoint_file": str(self.path),
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "fingerprint_material": self.material,
        })

    def append(self, row: dict[str, Any]) -> None:
        record_id = row.get("record_id")
        if not record_id:
            raise ValueError(f"{self.stage} checkpoint row requires record_id")
        payload = (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        with self.path.open("ab") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        self.rows[record_id] = row
        self._write_progress("running")

    def ordered(self, record_ids: Iterable[str]) -> list[dict[str, Any]]:
        return [self.rows[record_id] for record_id in record_ids if record_id in self.rows]

    def finalize(self, output_path: Path, record_ids: Iterable[str]) -> int:
        ordered_ids = list(record_ids)
        count = atomic_jsonl(output_path, self.ordered(ordered_ids))
        self._write_progress("complete")
        return count
