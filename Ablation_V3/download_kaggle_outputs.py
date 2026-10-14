"""Download the four completed Kaggle runs into isolated local directories.

Credentials remain in the user's existing Kaggle configuration. A UTF-16 token
file is decoded into this process's environment without rewriting/printing it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


V3 = Path(__file__).resolve().parent
DESTINATION = V3 / "kaggle_outputs"
RUNS = (
    ("duchuynguyen1802/reveal-semantic-models-all-off-ipynb", "Reveal", "all_off"),
    ("duchuynguyen1802/reveal-semantic-models-all-on-ipynb", "Reveal", "all_on"),
    ("quangdung1111/devign-semantic-models-all-off-ipynb", "Devign", "all_off"),
    ("quangdung1111/devign-semantic-models-all-on-ipynb", "Devign", "all_on"),
)
SAVED_VERSION_LABELS = {
    "duchuynguyen1802/reveal-semantic-models-all-off-ipynb": "v4",
}


def configure_token_encoding():
    if os.environ.get("KAGGLE_API_TOKEN"):
        return
    token_file = Path.home() / ".kaggle" / "access_token"
    if token_file.is_file():
        raw = token_file.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        token = raw.decode(encoding).strip()
        if token:
            os.environ["KAGGLE_API_TOKEN"] = token
            print(f"Using existing Kaggle token ({encoding}); credential file unchanged.", flush=True)


def safe_output_path(root, name):
    relative = PurePosixPath(name)
    if not relative.parts or relative.is_absolute() or ".." in relative.parts or "\\" in name or ":" in name:
        raise ValueError(f"Unsafe Kaggle output filename: {name!r}")
    path = root.joinpath(*relative.parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Output destination escapes its directory: {name!r}")
    return path


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=[run[0] for run in RUNS])
    parser.add_argument("--version", help="Saved version label, for example v4")
    options = parser.parse_args()
    if options.version and not options.only:
        parser.error("--version requires --only")
    configure_token_encoding()
    # Import after fixing only the current process's credential environment.
    import requests
    from kaggle.api.kaggle_api_extended import KaggleApi, ApiListKernelSessionOutputRequest

    api = KaggleApi()
    api.authenticate()
    DESTINATION.mkdir(parents=True, exist_ok=True)
    combined_path = DESTINATION / "download_index.json"
    combined = json.loads(combined_path.read_text(encoding="utf-8")) if combined_path.is_file() else []
    with requests.Session() as downloads:
        for reference, dataset, setting in RUNS:
            if options.only and reference != options.only:
                continue
            selected_version = options.version or SAVED_VERSION_LABELS.get(reference)
            root = DESTINATION / dataset / setting
            root.mkdir(parents=True, exist_ok=True)
            index_path = root / "download_manifest.json"
            previous = {}
            if index_path.is_file():
                previous_manifest = json.loads(index_path.read_text(encoding="utf-8"))
                if previous_manifest.get("version_label") == selected_version:
                    previous = {item["path"]: item for item in previous_manifest.get("files", [])}
            owner, slug = reference.split("/", 1)
            entries, log, token = [], None, None
            print(f"Listing Output: {reference}", flush=True)
            while True:
                with api.build_kaggle_client() as client:
                    request = ApiListKernelSessionOutputRequest()
                    request.user_name, request.kernel_slug = owner, slug
                    request.page_size = 200
                    if selected_version:
                        request.version_label = selected_version
                    if token:
                        request.page_token = token
                    response = client.kernels.kernels_api_client.list_kernel_session_output(request)
                entries.extend(response.files or [])
                log = log or response.log
                token = response.next_page_token
                if not token:
                    break
            print(f"Downloading {len(entries)} files -> {root.relative_to(V3)}", flush=True)
            completed = []
            for number, item in enumerate(entries, 1):
                path = safe_output_path(root, item.file_name)
                old = previous.get(item.file_name)
                if old and path.is_file() and path.stat().st_size == old["bytes"] and file_hash(path) == old["sha256"]:
                    completed.append(old)
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_name(path.name + ".download-partial")
                digest, received = hashlib.sha256(), 0
                with downloads.get(item.url, stream=True, timeout=(30, 180)) as transfer:
                    transfer.raise_for_status()
                    expected = int(transfer.headers.get("Content-Length", 0))
                    if expected and shutil.disk_usage(root).free < expected + 64 * 1024 * 1024:
                        raise OSError(f"Not enough disk space for {item.file_name}: needs {expected} bytes")
                    with temporary.open("wb") as stream:
                        for chunk in transfer.iter_content(chunk_size=1024 * 1024):
                            if chunk:
                                stream.write(chunk)
                                digest.update(chunk)
                                received += len(chunk)
                    if expected and received != expected:
                        raise OSError(f"Incomplete file {item.file_name}: {received}/{expected} bytes")
                temporary.replace(path)
                completed.append({"path": item.file_name, "bytes": received, "sha256": digest.hexdigest()})
                # Save after each file so interrupted downloads can be retried.
                index_path.write_text(json.dumps({"source": reference, "version_label": selected_version, "files": completed}, indent=2) + "\n", encoding="utf-8")
                print(f"  {number}/{len(entries)}: {item.file_name} ({received / 1024**2:.1f} MiB)", flush=True)
            if log:
                log_path = root / (slug + ".log")
                log_path.write_text(log, encoding="utf-8")
            result = {
                "source": reference, "dataset": dataset, "setting": setting,
                "version_label": selected_version,
                "status": "downloaded" if completed else "no_saved_output_files",
                "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
                "file_count": len(completed), "bytes": sum(item["bytes"] for item in completed),
                "destination": str(root), "files": completed,
            }
            index_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            combined = [item for item in combined if item.get("source") != reference]
            combined.append({key: value for key, value in result.items() if key != "files"})
            (DESTINATION / "download_index.json").write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")
            print(f"Completed {reference}: {len(completed)} files, {result['bytes'] / 1024**2:.1f} MiB", flush=True)


if __name__ == "__main__":
    main()
