"""Standard-library loader embedded in the standalone Kaggle notebooks.

Attached datasets supply frozen data. The notebook supplies a verified runtime
overlay so fixes to code/prompts do not require re-uploading unchanged data.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


SUPPORTED_BUNDLE_VERSIONS = {
    f"ablation_v3_kaggle_bundle_v{number}": number for number in (1, 2, 3)
}


def _bundle_relative_path(value):
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or ".." in path.parts or "\\" in value or ":" in value:
        raise ValueError(f"Unsafe bundle path: {value!r}")
    return path


def _normalized_bundle_path(value):
    path = _bundle_relative_path(value)
    aliases = {"[CONTRACT]": "CONTRACT", "[src]": "src"}
    return Path(*(aliases.get(part, part) for part in path.parts))


def _bundle_file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _walk_kaggle_input(root):
    # Path.rglob does not follow directory symlinks by default. Dataset mounts
    # may be below /kaggle/input/datasets/<owner>/<slug>; follow links and avoid
    # revisiting their resolved directory to terminate cycles.
    seen = set()
    for directory, directories, files in os.walk(root, followlinks=True):
        current = Path(directory)
        try:
            identity = current.resolve()
        except (OSError, RuntimeError):
            directories[:] = []
            continue
        if identity in seen:
            directories[:] = []
            continue
        seen.add(identity)
        directories.sort()
        yield current, sorted(files)


def discover_kaggle_bundles(input_root):
    """Return compatible bundles and an accurate, bounded discovery report."""
    input_root = Path(input_root)
    candidates, notes, preview = [], [], []
    for directory, files in _walk_kaggle_input(input_root):
        if len(preview) < 30:
            preview.append(str(directory.relative_to(input_root)))
        for name in files:
            path = directory / name
            if name == "bundle_manifest.json":
                try:
                    manifest = json.loads(path.read_text(encoding="utf-8"))
                    version = manifest.get("bundle_version")
                    if version in SUPPORTED_BUNDLE_VERSIONS and (directory / "workspace").is_dir():
                        candidates.append({"source": path, "manifest": manifest, "kind": "directory"})
                    else:
                        notes.append(f"{path}: version={version!r}; workspace exists={(directory / 'workspace').is_dir()}")
                except (OSError, ValueError, AttributeError) as exc:
                    notes.append(f"{path}: cannot read manifest ({type(exc).__name__})")
            elif name.lower().endswith(".zip"):
                try:
                    with zipfile.ZipFile(path) as archive:
                        manifest = json.loads(archive.read("bundle_manifest.json"))
                    if manifest.get("bundle_version") in SUPPORTED_BUNDLE_VERSIONS:
                        candidates.append({"source": path, "manifest": manifest, "kind": "zip"})
                    else:
                        notes.append(f"{path}: unsupported bundle version {manifest.get('bundle_version')!r}")
                except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                    continue  # Other datasets can contain unrelated archives.
    candidates.sort(
        key=lambda item: (-SUPPORTED_BUNDLE_VERSIONS[item["manifest"]["bundle_version"]], str(item["source"]))
    )
    return candidates, {"searched": str(input_root), "directories": preview, "manifest_notes": notes[:20]}


def _copy_verified_bundle(source_root, bundle_dir, manifest):
    workspace = bundle_dir / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("Bundle manifest has no file entries")
    for item in files:
        relative = _bundle_relative_path(item["path"])
        source = source_root / "workspace" / Path(*relative.parts)
        destination = workspace / _normalized_bundle_path(item["path"])
        if not destination.resolve().is_relative_to(workspace.resolve()):
            raise ValueError(f"Bundle destination escapes workspace: {item['path']}")
        if not source.is_file() or source.stat().st_size != item["bytes"]:
            raise RuntimeError(f"Bundle artifact missing or wrong size: {source}")
        actual_hash = _bundle_file_hash(source)
        if actual_hash != item["sha256"]:
            raise RuntimeError(f"Bundle artifact SHA-256 mismatch: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != destination.resolve():
            shutil.copyfile(source, destination)
    (bundle_dir / "source_bundle_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return workspace


def _install_notebook_runtime(workspace, overlay_b64, overlay_sha256):
    payload = base64.b64decode(overlay_b64, validate=True)
    if hashlib.sha256(payload).hexdigest() != overlay_sha256:
        raise RuntimeError("Embedded notebook runtime SHA-256 mismatch")
    installed = []
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            path = workspace / _normalized_bundle_path(member.filename)
            if not path.resolve().is_relative_to(workspace.resolve()):
                raise ValueError(f"Runtime overlay path escapes workspace: {member.filename}")
            path.parent.mkdir(parents=True, exist_ok=True)
            content = archive.read(member)
            path.write_bytes(content)
            installed.append({"path": member.filename, "sha256": hashlib.sha256(content).hexdigest()})
    return installed


def prepare_kaggle_workspace(input_root, bundle_dir, overlay_b64, overlay_sha256,
                             required_files, download_bundle=None):
    """Verify attached frozen data, preserve caches, and install current code."""
    input_root, bundle_dir = Path(input_root), Path(bundle_dir)
    candidates, report = discover_kaggle_bundles(input_root)
    if not candidates and download_bundle is not None:
        downloaded = download_bundle()
        if downloaded is not None:
            with zipfile.ZipFile(downloaded) as archive:
                manifest = json.loads(archive.read("bundle_manifest.json"))
            if manifest.get("bundle_version") not in SUPPORTED_BUNDLE_VERSIONS:
                raise ValueError(f"Unsupported downloaded bundle: {manifest.get('bundle_version')!r}")
            candidates = [{"source": Path(downloaded), "manifest": manifest, "kind": "zip"}]
    if not candidates:
        raise FileNotFoundError(
            "No readable V3 artifact bundle found in attached Kaggle inputs. "
            "Supported data bundles: v1/v2/v3, ZIP or extracted bundle_manifest.json + workspace/. "
            "Attach the artifact Dataset with Input > Add Input, or set ABLATION_V3_ARTIFACTS_REPO_ID. "
            "Discovery report: " + json.dumps(report, ensure_ascii=False)
        )
    selected = candidates[0]
    manifest = selected["manifest"]
    bundle_dir.mkdir(parents=True, exist_ok=True)
    if selected["kind"] == "directory":
        workspace = _copy_verified_bundle(selected["source"].parent, bundle_dir, manifest)
    else:
        with tempfile.TemporaryDirectory(prefix="v3_bundle_unpack_", dir=bundle_dir.parent) as temporary:
            unpacked = Path(temporary)
            with zipfile.ZipFile(selected["source"]) as archive:
                for member in archive.infolist():
                    _bundle_relative_path(member.filename)
                archive.extractall(unpacked)
            workspace = _copy_verified_bundle(unpacked, bundle_dir, manifest)
    installed = _install_notebook_runtime(workspace, overlay_b64, overlay_sha256)
    missing = [name for name in required_files if not (workspace / _normalized_bundle_path(name)).is_file()]
    if missing:
        raise FileNotFoundError("Attached bundle is incomplete for preparation: " + ", ".join(missing))
    result = {
        "source": str(selected["source"]), "bundle_version": manifest["bundle_version"],
        "runtime_overlay_sha256": overlay_sha256, "runtime_files": installed,
    }
    (bundle_dir / "installed_runtime_manifest.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return workspace, result
