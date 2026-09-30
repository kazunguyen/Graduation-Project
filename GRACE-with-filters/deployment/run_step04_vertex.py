"""Run Step 04 in Vertex AI, reading Step 03 and its immutable inputs from GCS."""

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
        raise ValueError("URI must include a bucket and non-empty prefix.")
    return bucket, prefix.rstrip("/")


def download_prefix(client: storage.Client, uri: str, destination: Path) -> int:
    bucket_name, prefix = parse_gs_uri(uri)
    copied = 0
    for blob in client.list_blobs(client.bucket(bucket_name), prefix=prefix + "/"):
        relative_name = blob.name[len(prefix) + 1 :]
        if not relative_name or relative_name.endswith("/"):
            continue
        path = destination / relative_name
        path.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(path)
        copied += 1
    if copied == 0:
        raise FileNotFoundError(f"No objects found under {uri}")
    return copied


def upload_tree(client: storage.Client, source: Path, uri: str) -> int:
    bucket_name, prefix = parse_gs_uri(uri)
    bucket, copied = client.bucket(bucket_name), 0
    for path in source.rglob("*"):
        if path.is_file():
            bucket.blob(f"{prefix}/{path.relative_to(source).as_posix()}").upload_from_filename(path)
            copied += 1
    return copied


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step03-input-uri", required=True)
    parser.add_argument("--step03-output-uri", required=True)
    parser.add_argument("--output-uri", required=True)
    parser.add_argument("--max-skipped-vulnerabilities", type=int, default=0)
    args = parser.parse_args()
    work_dir = Path("/tmp/grace-filter-step04")
    step03_input, step03_output, output = work_dir / "step03_input", work_dir / "step03_output", work_dir / "output"
    client = storage.Client()
    print(f"Downloading Step 03 input from {args.step03_input_uri}", flush=True)
    downloaded_input = download_prefix(client, args.step03_input_uri, step03_input)
    print(f"Downloading Step 03 artifacts from {args.step03_output_uri}", flush=True)
    downloaded_output = download_prefix(client, args.step03_output_uri, step03_output)
    print("Starting Step 04 prefilter training...", flush=True)
    subprocess.run([
        sys.executable, "/app/step_04_prefilter_training/src/train_prefilter.py",
        "--feature-index", str(step03_input / "feature_index.jsonl"),
        "--artifacts-dir", str(step03_output / "artifacts"),
        "--output-dir", str(output),
        "--max-skipped-vulnerabilities", str(args.max_skipped_vulnerabilities),
    ], check=True)
    print(f"Uploading Step 04 artifacts to {args.output_uri}", flush=True)
    uploaded = upload_tree(client, output, args.output_uri)
    metadata = {
        "step": "step_04_prefilter_training", "step03_input_uri": args.step03_input_uri,
        "step03_output_uri": args.step03_output_uri, "output_uri": args.output_uri,
        "downloaded_input_files": downloaded_input, "downloaded_step03_artifacts": downloaded_output,
        "uploaded_files": uploaded, "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES", ""),
    }
    path = work_dir / "run_metadata.json"
    path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    bucket_name, prefix = parse_gs_uri(args.output_uri)
    client.bucket(bucket_name).blob(f"{prefix}/vertex_run_metadata.json").upload_from_filename(path)
    print(json.dumps(metadata, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
