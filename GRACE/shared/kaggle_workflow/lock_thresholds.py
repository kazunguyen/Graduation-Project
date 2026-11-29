"""Validate the full Kaggle validation output and lock decision thresholds."""
import argparse
import math
from pathlib import Path

from workflow_io import digest, frozen_labels, groups, index, key, PARENTS, prompt_set, read_json, threshold_value, write_json

GRACE = Path(__file__).resolve().parents[2]


def select_threshold(labels_scores):
    positives = sum(label for label, _ in labels_scores)
    negatives = len(labels_scores) - positives
    candidates = []
    for n in range(1, 100):
        tau = n / 100
        tp = fp = 0
        for label, score in labels_scores:
            if score >= tau:
                tp += label
                fp += 1 - label
        tn, fn = negatives - fp, positives - tp
        denominator = (tp + fp) * (tn + fn) * positives * negatives
        if denominator:
            candidates.append((n, (tp * tn - fp * fn) / math.sqrt(denominator)))
    if not candidates:
        return 0.5, None
    best = max(score for _, score in candidates)
    n, score = min((r for r in candidates if best - r[1] <= 1e-9), key=lambda r: (abs(r[0] - 50), r[0]))
    return n / 100, score


def compute(arm, freeze, output, manifest_path):
    manifest_sha = digest(manifest_path)
    basis = read_json(manifest_path)
    status = read_json(output / 'status.json')
    if (basis['arm'], basis['split']) != (arm, 'validation') or status != {
            'state': 'complete', 'bundle_manifest_sha256': manifest_sha}:
        raise ValueError('Validation output must be complete and from the staged bundle')
    contract = Path(__file__).with_name('inference_runtime_lock.json')
    runtime_sha = digest(contract)
    if basis['runtime_sha256'] != runtime_sha:
        raise ValueError('Validation runtime mismatch')
    runtime = read_json(contract)
    candidates = {}
    for dataset, seed, group in groups(arm, 'validation'):
        path = output / group / 'records.jsonl'
        archived = read_json(path.with_name('run_manifest.json'))
        records = index(path)
        targets = frozen_labels(freeze, dataset, 'validation')
        records_sha = digest(path)
        if (records.keys() != targets.keys() or archived['count'] != len(targets)
                or archived['records_sha256'] != records_sha
                or prompt_set(records) != basis['groups'][group]['prompt_set_sha256']):
            raise ValueError(f'Validation census or hash mismatch: {group}')
        values = []
        for uid, r in records.items():
            expected = {'arm': arm, 'split': 'validation', 'seed': seed, 'dataset': dataset,
                        'bundle_manifest_sha256': manifest_sha, 'model_sha256': runtime['model']['sha256'],
                        'runtime_contract_sha256': runtime_sha, 'threshold_lock_sha256': None}
            if any(r[field] != value for field, value in expected.items()):
                raise ValueError(f'Wrong validation record identity: {uid}')
            if r.get('valid') is True:
                score = r['s']
                if type(score) not in (float, int) or not 0 <= score <= 1:
                    raise ValueError(f'Invalid validation score: {uid}')
                values.append((targets[uid]['label'], score))
        if not values:
            raise ValueError(f'No valid scores: {group}')
        tau, mcc = (None, None) if arm in PARENTS else select_threshold(values)
        candidates[key(dataset, arm, seed)] = {
            'tau': tau, 'mcc_validation': mcc, 'n_total': len(records),
            'n_valid': len(values), 'records_sha256': records_sha,
            'policy': 'argmax_mcc_validation' if arm not in PARENTS else f'inherit_from:{PARENTS[arm]}',
        }
    return candidates


def lock(arm, candidates, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    mutex = path.with_suffix('.json.lock')
    try:
        handle = mutex.open('x', encoding='utf-8')
    except FileExistsError as exc:
        raise ValueError(f'Another threshold update owns {mutex}') from exc
    try:
        with handle:
            registry = read_json(path) if path.exists() else {'thresholds': {}, 'sources': {}}
            locked = registry['thresholds']
            conflicts = []
            for name, result in candidates.items():
                if arm in PARENTS:
                    dataset, _, seed = name.split('|')
                    base = key(dataset, PARENTS[arm], seed)
                    if base not in locked:
                        raise ValueError(f'Missing parent threshold {base}. Run step 3 for {PARENTS[arm]} first.')
                    result['tau'] = threshold_value(locked[base])
                    result['inherited_from'] = base
                if name in locked and threshold_value(locked[name]) != result['tau']:
                    conflicts.append(f'{name}: locked={locked[name]:.2f}, validation={result["tau"]:.2f}')
            if conflicts:
                raise ValueError('Threshold mismatch. thresholds.json unchanged.\n' + '\n'.join(conflicts))
            new = {name: r for name, r in candidates.items() if name not in locked}
            if new:
                locked.update({name: r['tau'] for name, r in new.items()})
                registry.setdefault('sources', {}).update(new)
                write_json(path, registry)
    finally:
        mutex.unlink()


def main(arm):
    parser = argparse.ArgumentParser(description=__doc__)
    work = GRACE / 'output/kaggle' / arm
    parser.add_argument('--output', type=Path, default=work / 'validation/output')
    parser.add_argument('--bundle-manifest', type=Path, default=work / 'validation/bundle_manifest.json')
    parser.add_argument('--freeze', type=Path, default=GRACE / 'output/research_freeze_20261101')
    parser.add_argument('--thresholds', type=Path, default=GRACE / 'thresholds.json')
    parser.add_argument('--receipt', type=Path, default=work / 'validation_threshold_receipt.json')
    args = parser.parse_args()
    if args.receipt.resolve() == args.thresholds.resolve():
        parser.error('--receipt must be separate from thresholds.json')
    # A failed recheck invalidates an older receipt for this workflow.
    write_json(args.receipt, {'arm': arm, 'state': 'pending'})
    try:
        candidates = compute(arm, args.freeze, args.output, args.bundle_manifest)
        lock(arm, candidates, args.thresholds)
        write_json(args.receipt, {'arm': arm, 'state': 'locked', 'thresholds': candidates,
                                  'runtime_sha256': digest(Path(__file__).with_name('inference_runtime_lock.json')),
                                  'validation_bundle_manifest_sha256': digest(args.bundle_manifest)})
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f'{exc}\n')
    for name, result in candidates.items():
        print(f'{name}: tau={result["tau"]:.2f} ({result["policy"]})')
