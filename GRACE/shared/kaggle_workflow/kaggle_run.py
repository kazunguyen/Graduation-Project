"""Score prebuilt GRACE prompts with the locked Kaggle Qwen runtime."""
import argparse
import json
import math
import tempfile
import time
from pathlib import Path

import numpy as np
from transformers import AutoTokenizer

from grace_runtime_contract import command, load_contract, load_locked_model, provenance
from workflow_io import COUNTS, digest, groups, index, key, prompt_set, read_json, text_hash, threshold_value, write_json


def binary_scores(logits, labels):
    values = np.asarray(logits, dtype=np.float64).reshape(-1)
    if not np.isfinite(values).all():
        raise ValueError('Nonfinite first-token logits')
    maximum = values.max()
    normalizer = float(maximum + np.log(np.exp(values - maximum).sum()))
    log0 = float(values[labels[0]] - normalizer)
    log1 = float(values[labels[1]] - normalizer)
    score = float(np.exp(log1 - np.logaddexp(log0, log1)))
    top = np.argsort(values)[-5:][::-1]
    return {'logprob_0': log0, 'logprob_1': log1,
            'p0': math.exp(log0), 'p1': math.exp(log1),
            's': score, 'pred_argmax': int(score >= 0.5), 'greedy_token_id': int(values.argmax()),
            'top5': [{'token_id': int(uid), 'logprob': float(values[uid] - normalizer)} for uid in top]}


def check_checkpoint(records, prompts, identity, threshold):
    for uid, row in records.items():
        if (uid not in prompts or row['prompt_sha256'] != prompts[uid]['prompt_sha256']
                or any(row.get(name) != value for name, value in identity.items())
                or row.get('valid') is not True or type(row.get('s')) not in (int, float)
                or not 0 <= row['s'] <= 1 or row.get('tau') != threshold
                or (threshold is not None and row.get('pred_locked') != int(row['s'] >= threshold))):
            raise ValueError(f'Checkpoint record is incompatible: {uid}')


def main(args):
    bundle = args.bundle
    manifest_path = bundle / 'bundle_manifest.json'
    manifest = read_json(manifest_path)
    arm, split = manifest['arm'], manifest['split']
    if (arm, split) != (args.arm, args.split) or manifest['schema'] != 'grace_kaggle_bundle_v1':
        raise ValueError('Bundle arm/split/schema mismatch')
    runtime = load_contract(bundle / 'inference_runtime_lock.json')
    model_sha = digest(args.model)
    if model_sha != runtime['model']['sha256']:
        raise ValueError('GGUF model SHA-256 mismatch')
    token_config = runtime['tokenizer']
    tokenizer = AutoTokenizer.from_pretrained(token_config['repo'], revision=token_config['revision'],
                                              trust_remote_code=False)
    output = args.out
    output.mkdir(parents=True, exist_ok=True)
    result_path = output / 'status.json'
    manifest_sha = digest(manifest_path)
    group_list = list(groups(arm, split))
    if set(manifest['groups']) != {name for _, _, name in group_list}:
        raise ValueError('Incomplete or unexpected bundle groups')
    test_lock = read_json(bundle / 'thresholds.json') if split == 'test' else None
    if test_lock and (test_lock['arm'] != arm or test_lock['runtime_sha256'] != manifest['runtime_sha256']):
        raise ValueError('Test threshold receipt identity mismatch')
    lock_sha = digest(bundle / 'thresholds.json') if test_lock else None
    plans = []
    for dataset, seed, name in group_list:
        group = manifest['groups'][name]
        prompts = index(bundle / group['path'])
        if (len(prompts) != COUNTS[dataset, split] or len(prompts) != group['count']
                or prompt_set(prompts) != group['prompt_set_sha256']
                or any(text_hash(r['prompt']) != r['prompt_sha256'] or 'label' in r for r in prompts.values())):
            raise ValueError(f'Prompt identity failure: {name}')
        root = output / name
        root.mkdir(parents=True, exist_ok=True)
        record_file = root / 'records.jsonl'
        tau = threshold_value(test_lock['thresholds'][key(dataset, arm, seed)]['tau']) if test_lock else None
        identity = {'dataset': dataset, 'seed': seed, 'arm': arm, 'split': split,
                    'bundle_manifest_sha256': manifest_sha, 'model_sha256': model_sha,
                    'runtime_contract_sha256': manifest['runtime_sha256'], 'threshold_lock_sha256': lock_sha,
                    'tokenizer_revision': token_config['revision'], 'scoring_policy': runtime['scoring']['name']}
        if arm == 'B2-rep':
            identity.update(repeat=True, tag='repeat')
        done = index(record_file) if record_file.exists() else {}
        check_checkpoint(done, prompts, identity, tau)
        plans.append((root, prompts, done, identity, tau))
    write_json(result_path, {'state': 'running', 'bundle_manifest_sha256': manifest_sha})
    if any(len(done) < len(prompts) for _, prompts, done, _, _ in plans):
        with tempfile.TemporaryDirectory(dir=output, prefix='session_') as session_dir:
            session = Path(session_dir)
            session_report = session / 'runtime_provenance.json'
            info = provenance(runtime, __file__, session_report)
            offload_log = session / 'offload.log'
            llm = load_locked_model(runtime, args.model, {
                'tokenizer': token_config['repo'], 'tokenizer_revision': token_config['revision'],
                'prompt_budget_tokens': runtime['constructor']['n_ctx'],
            }, runtime['constructor']['n_gpu_layers'], offload_log, model_sha)
            try:
                info.update(model_sha256=model_sha, offload_log_sha256=digest(offload_log),
                            backend_build_log_sha256=digest(args.build_log),
                            gpu_after_load=command(['nvidia-smi', '--query-gpu=index,uuid,memory.free,memory.total',
                                                    '--format=csv,noheader']))
                write_json(session_report, info)
                # Keep the runtime evidence with the output and any later checkpoints.
                evidence = output / 'runtime_provenance' / digest(session_report)
                evidence.mkdir(parents=True, exist_ok=True)
                for path in (session_report, offload_log, args.build_log):
                    (evidence / path.name).write_bytes(path.read_bytes())
                label_ids = []
                for label in ('0', '1'):
                    hf = tokenizer.encode(label, add_special_tokens=False)
                    gguf = llm.tokenize(label.encode(), add_bos=False, special=False)
                    if hf != gguf or len(hf) != 1:
                        raise ValueError('HF and GGUF binary label tokens differ')
                    label_ids.append(hf[0])
                for root, prompts, done, identity, tau in plans:
                    with (root / 'records.jsonl').open('a', encoding='utf-8', newline='\n', buffering=1) as stream:
                        for uid, prompt in prompts.items():
                            if uid in done:
                                continue
                            if time.time() >= args.deadline:
                                write_json(result_path, {'state': 'timed_out', 'bundle_manifest_sha256': manifest_sha})
                                return
                            message = [{'role': 'user', 'content': prompt['prompt']}]
                            chat = tokenizer.apply_chat_template(message, tokenize=False, add_generation_prompt=True)
                            hf = tokenizer.apply_chat_template(message, tokenize=True, add_generation_prompt=True,
                                                               return_dict=False)
                            ids = llm.tokenize(chat.encode(), add_bos=False, special=True)
                            if ids != list(hf) or len(ids) + 64 > runtime['constructor']['n_ctx']:
                                raise ValueError(f'Tokenizer or context mismatch: {uid}')
                            llm.reset()
                            llm.eval(ids)
                            score = binary_scores(llm.scores[llm.n_tokens - 1], label_ids)
                            raw = llm.detokenize([score['greedy_token_id']]).decode('utf-8', errors='replace').strip()
                            row = {field: prompt[field] for field in
                                   ('id', 'prompt_sha256', 'demo_ids', 'tokens', 'graph_missing')}
                            row.update(identity, **score, raw=raw, response_valid=raw in ('0', '1'), valid=True,
                                       tau=tau,
                                       inference_seed=runtime['constructor']['seed'],
                                       runtime_provenance_sha256=evidence.name)
                            if tau is not None:
                                row['pred_locked'] = int(score['s'] >= tau)
                            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
            finally:
                llm.close()
    for root, prompts, _, identity, _ in plans:
        record_file = root / 'records.jsonl'
        wrote = index(record_file)
        if wrote.keys() != prompts.keys():
            raise ValueError(f'Incomplete output: {root}')
        write_json(root / 'run_manifest.json', {**identity, 'count': len(wrote),
                                               'records_sha256': digest(record_file),
                                               'prompt_set_sha256': prompt_set(prompts)})
    write_json(result_path, {'state': 'complete', 'bundle_manifest_sha256': manifest_sha})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('bundle', 'model', 'out', 'build-log'):
        parser.add_argument('--' + flag, type=Path, required=True)
    for flag in ('arm', 'split'):
        parser.add_argument('--' + flag, required=True)
    parser.add_argument('--deadline', type=float, required=True)
    main(parser.parse_args())
