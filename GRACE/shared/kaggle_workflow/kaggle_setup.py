"""Install the locked backend and run inference inside a Kaggle notebook."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

from grace_runtime_contract import load_contract
from workflow_io import digest, read_json

KAGGLE_INPUT = Path('/kaggle/input')
KAGGLE_WORK = Path('/kaggle/working')


def mounted_files(filename):
    found, visited = set(), set()
    for base, dirs, files in os.walk(KAGGLE_INPUT, followlinks=True):
        resolved = Path(base).resolve()
        if resolved in visited:
            dirs.clear()
            continue
        visited.add(resolved)
        if filename in files:
            found.add((resolved / filename).resolve())
    return found


def locate(filename):
    found = mounted_files(filename)
    if len(found) != 1:
        raise ValueError(f'Expected exactly one {filename} under /kaggle/input, found {len(found)}')
    return found.pop()


def install(runtime, work, env):
    backend = runtime['backend_source']
    url = f"https://pypi.org/pypi/llama-cpp-python/{backend['version']}/json"
    with urllib.request.urlopen(url, timeout=60) as response:
        metadata = json.load(response)
    sdist, = [item for item in metadata['urls'] if item['filename'] == backend['sdist_filename']]
    archive = work / backend['sdist_filename']
    with urllib.request.urlopen(sdist['url'], timeout=60) as response, archive.open('wb') as stream:
        shutil.copyfileobj(response, stream)
    if digest(archive) != backend['sdist_sha256']:
        raise ValueError('Downloaded llama-cpp-python source archive hash differs from runtime lock')
    pinned = [f'{name}=={version}' for name, version in runtime['packages'].items() if name != backend['name']]
    pip = [sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check']
    subprocess.run([*pip, *pinned], check=True, env=env)
    build_log = work / 'backend_build.log'
    with build_log.open('w', encoding='utf-8') as log:
        result = subprocess.run([*pip, '-v', '--no-deps', '--no-cache-dir', '--force-reinstall',
                                 f'{archive.as_uri()}#sha256={backend["sdist_sha256"]}'],
                                env=env, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        print(build_log.read_text(encoding='utf-8', errors='replace')[-8000:])
        result.check_returncode()
    return build_log


def restore_checkpoint(checkpoint_name, output, manifest_sha):
    found = mounted_files(checkpoint_name)
    if not found:
        return
    path, = found
    if output.exists():
        raise ValueError('Checkpoint restore needs an empty output folder')
    with zipfile.ZipFile(path) as archive:
        identity = json.loads(archive.read('status.json'))
        if identity['bundle_manifest_sha256'] != manifest_sha or identity['state'] != 'timed_out':
            raise ValueError('Checkpoint is not from the same paused bundle')
        for name in archive.namelist():
            member = output / name
            if not member.resolve().is_relative_to(output.resolve()) or '\\' in name:
                raise ValueError(f'Invalid checkpoint member: {name}')
            member.parent.mkdir(parents=True, exist_ok=True)
            member.write_bytes(archive.read(name))


def main(args):
    bundle = Path(__file__).resolve().parent
    runtime = load_contract(bundle / 'inference_runtime_lock.json')
    model = locate(runtime['model']['filename'])
    work = KAGGLE_WORK / 'grace_setup'
    work.mkdir(exist_ok=True)
    env = dict(os.environ, CUDA_DEVICE_ORDER='PCI_BUS_ID', FORCE_CMAKE='1',
               CMAKE_BUILD_PARALLEL_LEVEL=runtime['build']['CMAKE_BUILD_PARALLEL_LEVEL'],
               CMAKE_ARGS='-DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=75 -DCMAKE_LIBRARY_PATH=/usr/local/nvidia/lib64')
    checkpoint_name = f'grace-{args.arm.lower()}-{args.split}-checkpoint.zip'
    output = KAGGLE_WORK / 'output'
    restore_checkpoint(checkpoint_name, output, digest(bundle / 'bundle_manifest.json'))
    build_log = install(runtime, work, env)
    subprocess.run([sys.executable, str(bundle / 'kaggle_run.py'), '--bundle', str(bundle),
                    '--arm', args.arm, '--split', args.split, '--deadline', str(args.deadline),
                    '--model', str(model), '--out', str(output), '--build-log', str(build_log)],
                   check=True, env=env)
    state = read_json(output / 'status.json')['state']
    if state == 'timed_out':
        with zipfile.ZipFile(KAGGLE_WORK / checkpoint_name, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(output.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(output).as_posix())
    # Keep Kaggle outputs focused on the result and the resumable checkpoint.
    archive = work / runtime['backend_source']['sdist_filename']
    archive.unlink(missing_ok=True)
    print(f'GRACE {args.arm}/{args.split}: {state}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', required=True)
    parser.add_argument('--split', required=True)
    parser.add_argument('--deadline', required=True, type=float)
    main(parser.parse_args())
