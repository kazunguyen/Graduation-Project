"""Compare new Kaggle records with archived records for the same arm and split."""
import argparse
import math
from pathlib import Path

from workflow_io import ARMS, SPLITS, digest, groups, index, key, prompt_set, read_json

HERE = Path(__file__).resolve().parent
GRACE = HERE.parents[1]


def compare(arm, split, output, reference_root, tolerance):
    references = read_json(HERE / 'historical_prompt_sets.json')
    status = read_json(output / 'status.json')
    if status['state'] != 'complete':
        raise ValueError(f'Incomplete Kaggle output: {output}')
    different = False
    for dataset, seed, group in groups(arm, split):
        group_key = f'{split}|{key(dataset, arm, seed)}'
        reference = references.get(group_key)
        if reference is None:
            print(f'{group_key}: no historical result')
            continue
        source = reference_root / reference['source']
        if digest(source) != reference['records_sha256']:
            raise ValueError(f'Archived records SHA-256 differs from the reference: {source}')
        expected = index(source)
        target = output / group / 'records.jsonl'
        manifest = read_json(target.with_name('run_manifest.json'))
        if (manifest['records_sha256'] != digest(target)
                or manifest['bundle_manifest_sha256'] != status['bundle_manifest_sha256']):
            raise ValueError(f'Kaggle output hash mismatch: {group_key}')
        actual = index(target)
        if set(expected) != set(actual) or prompt_set(actual) != reference['prompt_set_sha256']:
            raise ValueError(f'Census or raw prompt differs: {group_key}')
        mismatch = 0
        max_diff = 0.0
        for uid, old in expected.items():
            new = actual[uid]
            old_valid, new_valid = bool(old['valid']), bool(new['valid'])
            if not old_valid or not new_valid:
                mismatch += ((old_valid, old.get('s')) != (new_valid, new.get('s')))
                continue
            errors = [abs(old[field] - new[field]) for field in ('s', 'logprob_0', 'logprob_1')]
            max_diff = max(max_diff, *errors)
            mismatch += (any(not math.isfinite(error) or error > tolerance for error in errors)
                         or new['raw'] != old['raw']
                         or new['pred_argmax'] != old['pred_argmax']
                         or (split == 'test' and new['pred_locked'] != int(old['s'] >= new['tau'])))
        different |= mismatch > 0
        print(f'{group_key}: {len(actual)} prompt hashes match, {mismatch} records differ, max numeric delta {max_diff:.9g}')
    return not different


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', required=True, choices=ARMS)
    parser.add_argument('--split', required=True, choices=SPLITS)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--reference-root', required=True, type=Path)
    parser.add_argument('--atol', default=1e-9, type=float)
    args = parser.parse_args()
    if not math.isfinite(args.atol) or args.atol < 0:
        parser.error('--atol must be a finite nonnegative number')
    output = args.output or GRACE / 'output/kaggle' / args.arm / args.split / 'output'
    try:
        match = compare(args.arm, args.split, output, args.reference_root, args.atol)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f'{exc}\n')
    if not match:
        parser.exit(1, 'Kaggle output differs from historical records.\n')


if __name__ == '__main__':
    main()
