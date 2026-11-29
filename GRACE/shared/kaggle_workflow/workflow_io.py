import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

DATASETS = ('devign', 'reveal')
SPLITS = ('validation', 'test')
COUNTS = {('devign', 'validation'): 2732, ('devign', 'test'): 2732,
          ('reveal', 'validation'): 2273, ('reveal', 'test'): 2274}
PARENTS = {'B2-flip': 'B2', 'B2-rep': 'B2', 'B3-swap': 'B3', 'B3-flip': 'B3'}
ARMS = ('B0', 'B1', 'B1-full', 'B1-shuf', 'B2', 'B2-flip', 'B2-rep', 'B2-rand',
        'B2-nolabel', 'B2-labelonly', 'B3', 'B3-nodiff', 'B3-swap', 'B3-flip')


def seeds(arm):
    return (42, 43, 44) if arm in ('B1-shuf', 'B2-rand') else (42,)


def groups(arm, split):
    for seed in seeds(arm):
        for dataset in DATASETS:
            yield dataset, seed, f'seed_{seed}/{dataset}/{split}'


def key(dataset, arm, seed):
    return f'{dataset}|{arm}|{seed}'


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def text_hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_bytes())


def rows(path):
    with Path(path).open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def index(path):
    result = {}
    for row in rows(path):
        uid = str(row['id'])
        if uid in result:
            raise ValueError(f'Duplicate ID {uid} in {path}')
        result[uid] = row
    return result


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + '\n'
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        tmp.write(data.encode('utf-8'))
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def threshold_value(value):
    if type(value) not in (int, float) or value not in [n / 100 for n in range(1, 100)]:
        raise ValueError(f'Invalid threshold on grid 0.01..0.99: {value!r}')
    return value


def prompt_set(rows_by_id):
    payload = [[uid, row['prompt_sha256']] for uid, row in sorted(rows_by_id.items())]
    return text_hash(json.dumps(payload, ensure_ascii=False, separators=(',', ':')))


def frozen_labels(freeze, dataset, split):
    data = Path(freeze) / dataset / f'{split}_manifest.jsonl'
    expected = read_json(Path(freeze) / 'freeze_manifest.json')['datasets'][dataset]['files_sha256']
    if digest(data) != expected[data.name]:
        raise ValueError(f'Frozen manifest hash mismatch: {data}')
    result = index(data)
    if len(result) != COUNTS[dataset, split] or any(type(r['label']) is not int or r['label'] not in (0, 1)
                                                   for r in result.values()):
        raise ValueError(f'Invalid frozen census: {data}')
    return result
