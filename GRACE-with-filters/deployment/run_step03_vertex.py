"""Run Step 03 in Vertex AI, moving input/output only through Cloud Storage."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from google.cloud import storage


def parse_gs_uri(uri: str) -> tuple[str, str]:
    if not uri.startswith("gs://"):
        raise ValueError(f"Expected gs:// URI, got {uri!r}")
    bucket_and_prefix = uri[5:].strip("/")
    bucket, separator, prefix = bucket_and_prefix.partition("/")
    if not bucket or not separator or not prefix:
        raise ValueError("URI must include both a bucket and a non-empty prefix.")
    return bucket, prefix.rstrip("/")


def download_prefix(client: storage.Client, uri: str, destination: Path) -> int:
    bucket_name, prefix = parse_gs_uri(uri)
    bucket = client.bucket(bucket_name)
    copied = 0
    for blob in client.list_blobs(bucket, prefix=prefix + "/"):
        relative_name = blob.name[len(prefix) + 1 :]
        if not relative_name or relative_name.endswith("/"):
            continue
        local_path = destination / relative_name
        local_path.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(local_path)
        copied += 1
    if copied == 0:
        raise FileNotFoundError(f"No objects found under {uri}")
    return copied


def upload_tree(client: storage.Client, source: Path, uri: str) -> int:
    bucket_name, prefix = parse_gs_uri(uri)
    bucket = client.bucket(bucket_name)
    copied = 0
    for path in source.rglob("*"):
        if path.is_file():
            remote_name = f"{prefix}/{path.relative_to(source).as_posix()}"
            bucket.blob(remote_name).upload_from_filename(path)
            copied += 1
    return copied


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-uri", required=True, help="GCS prefix ending in step_03/input/devign")
    parser.add_argument("--output-uri", required=True, help="Empty GCS prefix for this immutable run")
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()
    if args.batch_size <= 0:
        raise ValueError("--batch-size must be positive")

    work_dir = Path("/tmp/grace-filter-step03")
    input_dir, output_dir = work_dir / "input", work_dir / "output"
    input_dir.mkdir(parents=True, exist_ok=True)
    client = storage.Client()
    downloaded = download_prefix(client, args.input_uri, input_dir)

    command = [
        sys.executable,
        "/app/step_03_prefilter_features/src/materialize_prefilter_features.py",
        "--input-dir",
        str(input_dir),
        "--output-dir",
        str(output_dir),
        "--execute",
        "--batch-size",
        str(args.batch_size),
    ]
    subprocess.run(command, check=True)
    uploaded = upload_tree(client, output_dir, args.output_uri)
    run_metadata = {
        "step": "step_03_prefilter_features",
        "input_uri": args.input_uri,
        "output_uri": args.output_uri,
        "downloaded_files": downloaded,
        "uploaded_files": uploaded,
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES", ""),
    }
    metadata_path = work_dir / "run_metadata.json"
    metadata_path.write_text(json.dumps(run_metadata, indent=2) + "\n", encoding="utf-8")
    bucket_name, prefix = parse_gs_uri(args.output_uri)
    client.bucket(bucket_name).blob(f"{prefix}/vertex_run_metadata.json").upload_from_filename(metadata_path)
    print(json.dumps(run_metadata, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
