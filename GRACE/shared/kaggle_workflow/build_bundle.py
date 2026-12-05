"""Stage a split-specific Kaggle Dataset and a notebook ready for kernels push."""
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from prompt_inputs import prepare_inputs
from workflow_io import ARMS, COUNTS, SPLITS, digest, frozen_labels, groups, key, prompt_set, read_json, text_hash, threshold_value, write_json

HERE = Path(__file__).resolve().parent
RUNTIME_FILES = ('kaggle_setup.py', 'kaggle_run.py', 'workflow_io.py', 'grace_runtime_contract.py',
                 'b3_native_runtime.py', 'inference_runtime_lock.json')
# Arms staged here but kept out of workflow_io.ARMS: workflow_io.py ships inside every bundle, so editing it would
# change the bundle hashes of the historical arms. B2-nocpg is the B2 prompt without the target CPG (RQ1).
EXTRA_ARMS = ('B2-nocpg',)


def build(arm, split, arm_dir, output, owner, model_dataset, settings):
    if arm not in ARMS + EXTRA_ARMS or split not in SPLITS:
        raise ValueError(f'Unknown arm or split: {arm}/{split}')
    model_kernel = settings.get('model_kernel')
    if not re.fullmatch(r'[a-z0-9-]+', owner) or bool(model_dataset) == bool(model_kernel):
        raise ValueError('Set KAGGLE_OWNER and exactly one model source (MODEL_DATASET or MODEL_KERNEL)')
    if not re.fullmatch(r'[a-z0-9-]+/[a-z0-9-]+', model_dataset or model_kernel):
        raise ValueError('Model source must be a Kaggle owner/slug')
    runtime = read_json(HERE / 'inference_runtime_lock.json')
    slug = f'grace-{arm.lower()}-{split}'
    plan = list(groups(arm, split))
    test_lock = None
    if split == 'test':
        registry = read_json(settings['thresholds'])['thresholds']
        receipt = read_json(output / 'validation_threshold_receipt.json')
        if (receipt.get('state') != 'locked' or receipt.get('arm') != arm
                or receipt.get('runtime_sha256') != digest(HERE / 'inference_runtime_lock.json')
                or receipt.get('validation_bundle_manifest_sha256') != digest(output / 'validation/bundle_manifest.json')):
            raise ValueError('Run step 3 for this arm and runtime before staging test')
        test_lock = receipt['thresholds']
        for dataset, seed, _ in plan:
            threshold_key = key(dataset, arm, seed)
            if threshold_value(test_lock[threshold_key]['tau']) != threshold_value(registry[threshold_key]):
                raise ValueError(f'Test staging blocked: validation receipt differs from thresholds.json for {threshold_key}')
    destination = output / split
    destination.mkdir(parents=True, exist_ok=True)
    # Build in a temp directory so a failed parity check never creates a new upload.
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        staging = Path(tmp)
        sys.path.insert(0, str(HERE.parent / 'diagnostic_kit/src'))
        from grace_diag.token_budget import TokenCounter
        tok = runtime['tokenizer']
        snapshot = settings.get('tokenizer_snapshot')
        if snapshot is not None and (snapshot.name != tok['revision'] or not snapshot.is_dir()):
            raise ValueError(f'TOKENIZER_SNAPSHOT must be the local snapshot for {tok["revision"]}')
        counter = TokenCounter(str(snapshot) if snapshot else tok['repo'], revision=tok['revision'])
        if counter.approx or not counter.tok.chat_template:
            raise RuntimeError('Exact pinned tokenizer and chat template required')
        prompts = prepare_inputs(arm, split, settings, staging, counter)
        reference = read_json(HERE / 'historical_prompt_sets.json')
        manifest = {'arm': arm, 'split': split, 'groups': {}, 'files': {},
                    'schema': 'grace_kaggle_bundle_v1', 'runtime_sha256': digest(HERE / 'inference_runtime_lock.json')}
        members = {filename: HERE / filename for filename in RUNTIME_FILES}
        for dataset, seed, group in plan:
            targets = frozen_labels(settings['freeze'], dataset, split)
            by_id = {}
            for row in prompts[group]:
                uid = str(row['id'])
                if uid in by_id or uid not in targets:
                    raise ValueError(f'Duplicate or unexpected target: {group}/{uid}')
                if any(field in row and row[field] != wanted for field, wanted in
                       [('arm', arm), ('dataset', dataset), ('split', split), ('seed', seed),
                        ('label', targets[uid]['label'])]):
                    raise ValueError(f'Incorrect source prompt identity: {group}/{uid}')
                prompt = row['prompt']
                if not isinstance(prompt, str) or not prompt or text_hash(prompt) != row['prompt_sha256']:
                    raise ValueError(f'Invalid prompt hash at {group}/{uid}')
                if counter.count_chat(prompt) + 64 > runtime['constructor']['n_ctx']:
                    raise ValueError(f'Prompt exceeds the context with reserve: {group}/{uid}')
                by_id[uid] = {'id': uid, 'prompt': prompt, 'prompt_sha256': row['prompt_sha256'],
                              'demo_ids': row.get('demo_ids', []), 'tokens': row.get('tokens'),
                              'graph_missing': row.get('graph_missing')}
            if by_id.keys() != targets.keys() or len(by_id) != COUNTS[dataset, split]:
                raise ValueError(f'Incomplete frozen prompt census: {group}')
            set_sha = prompt_set(by_id)
            history = reference.get(f'{split}|{key(dataset, arm, seed)}')
            if history and set_sha != history['prompt_set_sha256']:
                raise ValueError(f'Historical prompt mismatch: {arm}/{group}; expected {history["prompt_set_sha256"]}, '
                                 f'got {set_sha}. Supply the matching frozen prompt file via PROMPT_FILES.')
            name = group + '/prompts.jsonl'
            path = staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('w', encoding='utf-8', newline='\n') as stream:
                for row in by_id.values():
                    stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
            members[name] = path
            manifest['groups'][group] = {'dataset': dataset, 'seed': seed, 'count': len(by_id), 'path': name,
                                         'prompt_set_sha256': set_sha, 'historical_match': bool(history)}
            print(f'{arm}/{group}: {len(by_id)} prompts, historical reference match = {bool(history)}')
        if test_lock is not None:
            members['thresholds.json'] = staging / 'thresholds.json'
            write_json(members['thresholds.json'], receipt)
        manifest['files'] = {name: digest(path) for name, path in members.items()}
        manifest_path = staging / 'bundle_manifest.json'
        write_json(manifest_path, manifest)
        dataset_dir = destination / 'dataset'
        dataset_dir.mkdir(exist_ok=True)
        bundle_name = slug + '.zip'
        with zipfile.ZipFile(staging / bundle_name, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.write(manifest_path, 'bundle_manifest.json')
            for name, path in members.items():
                archive.write(path, name)
        (staging / bundle_name).replace(dataset_dir / bundle_name)
        write_json(destination / 'bundle_manifest.json', manifest)
        write_json(dataset_dir / 'dataset-metadata.json',
                   {'id': f'{owner}/{slug}-inputs', 'title': f'{slug} inputs', 'licenses': [{'name': 'other'}]})
        notebook_name = '02_validation.ipynb' if split == 'validation' else '04_test.ipynb'
        notebook = read_json(arm_dir / 'notebooks' / notebook_name)
        cell, = [c for c in notebook['cells'] if c.get('metadata', {}).get('bundle_config')]
        cell['source'] = (f'ARM = {arm!r}\nSPLIT = {split!r}\nBUNDLE_NAME = {bundle_name!r}\n'
                          f'EXPECTED_MANIFEST_SHA256 = {digest(manifest_path)!r}\n').splitlines(keepends=True)
        kernel = destination / 'kernel'
        write_json(kernel / notebook_name, notebook)
        write_json(kernel / 'kernel-metadata.json', {
            'id': f'{owner}/{slug}', 'title': slug, 'code_file': notebook_name,
            'language': 'python', 'kernel_type': 'notebook', 'is_private': 'true',
            'enable_gpu': 'true', 'enable_internet': 'true',
            'kernel_sources': [model_kernel] if model_kernel else [],
            'dataset_sources': [f'{owner}/{slug}-inputs'] + ([model_dataset] if model_dataset else []),
            'competition_sources': [], 'model_sources': [],
        })
    print(f'Dataset: {dataset_dir}\nKernel: {kernel}')
