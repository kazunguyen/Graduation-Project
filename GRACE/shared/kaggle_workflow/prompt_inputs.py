"""Use the historical arm preparer when available, or the common prompt renderer."""
import io
import json
import re
import sys
import zipfile
from functools import lru_cache
from pathlib import Path

from workflow_io import DATASETS, digest, frozen_labels, groups, index, read_json, rows, text_hash

HERE = Path(__file__).resolve().parent
GRACE = HERE.parents[1]
SHARED = HERE.parent


def read_prompt_source(source):
    """Read a JSONL or an explicit ZIP member, e.g. outer.zip!inner.zip!prompts.jsonl."""
    filename, *members = str(source).split('!')
    path = Path(filename)
    raw = path.read_bytes()
    if not members and zipfile.is_zipfile(path):
        members = ['prompts.jsonl']
    for member in members:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            raw = archive.read(member)
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def unswap_b3(rows):
    """Recover the B3 prompt when the published B3-swap archive is the available source."""
    blocks = re.compile(r'(?s)(\n\nThe following example is Non-vulnerable\.\n.*?)'
                        r'(\n\nThe following example is Vulnerable\.\n.*?)(?=\n\nKey difference:)')
    for row in rows:
        prompt, count = blocks.subn(lambda m: m[2] + m[1], row['prompt'])
        if count != 1:
            raise ValueError(f"Cannot locate the two demonstration blocks for {row['id']}")
        yield {**row, 'arm': 'B3', 'prompt': prompt, 'prompt_sha256': text_hash(prompt)}


def b2_rows(settings, dataset, split, *, need_specs):
    from prepare_cached import assert_frozen_donor_cache, cache_paths
    files, manifest = cache_paths(dataset, split, settings['b2_root'])
    assert_frozen_donor_cache(files, manifest, settings['freeze'], dataset)
    return files, index(files['prompts'])


def paired_prompt(arm, original, spec, counter, split):
    from grace_diag.probes import ANSWER, EDGE_HEAD, NODE_HEAD, closed_prefix, render_graph, split_blocks
    from prepare_cached import DEMO_EMPTY, convert_graph

    prompt = original['prompt']
    if arm in ('B2', 'B2-rep'):
        return {**original, 'arm': arm}
    if arm == 'B2-flip':
        header = re.compile(r'(\n\nThe following is an example, and it is )(Vulnerable|Non-vulnerable)(\.\n)')
        prompt, count = header.subn(lambda m: m[1] + ('Non-vulnerable' if m[2] == 'Vulnerable' else 'Vulnerable') + m[3],
                                    prompt)
        if count != 1:
            raise ValueError(f"Expected one B2 demo header: {original['id']}")
    else:
        blocks = split_blocks(prompt)
        if arm == 'B2-nocpg':
            # Same target, same retrieved donor and demo text as B2; only the node/edge block of the target goes.
            parts = [blocks['role'], blocks['code'], blocks['question']] + ([blocks['demo']] if blocks['demo'] else [])
            prompt = '\n\n'.join([*parts, ANSWER])
            return {**original, 'arm': arm, 'prompt': prompt, 'prompt_sha256': text_hash(prompt)}
        if arm == 'B1-full':
            converted = convert_graph(spec)
            nodes, edges = closed_prefix(converted['nodes'], converted['edges'], 40, 80)
            graph, _ = render_graph('fill', {'id': original['id'], 'nodes': nodes, 'edges': edges},
                                    counter, 1500, {'nodes': 40, 'edges': 80}, 42, None)
            blocks['graph'] = graph or f'{NODE_HEAD}\n\n{EDGE_HEAD}\n'
            demo = DEMO_EMPTY
        else:
            label = re.fullmatch(r'The following is an example, and it is (Vulnerable|Non-vulnerable)\.',
                                 blocks['demo'].split('\n', 1)[0].strip())
            if not label:
                raise ValueError(f"Unrecognized B2 demo header: {original['id']}")
            if arm == 'B2-nolabel':
                demo = 'The following is a related example.' + blocks['demo'].strip()[label.end():]
            elif arm == 'B2-labelonly':
                demo = f'A function similar to the one above was labelled {label[1]}.'
            else:
                raise ValueError(f'Unknown paired arm: {arm}')
        parts = [blocks['role'], blocks['code'], blocks['question']]
        # The validation release omitted the graph block entirely when it was empty.
        if blocks['graph'] or split == 'test' or arm == 'B1-full':
            parts.append(blocks['graph'])
        prompt = '\n\n'.join([*parts, demo, ANSWER])
    return {**original, 'arm': arm, 'prompt': prompt, 'prompt_sha256': text_hash(prompt),
            'demo_ids': [] if arm == 'B1-full' else original.get('demo_ids', [])}


def render_b3(arm, dataset, split, specs, settings, counter):
    from grace_diag.amended_b3 import VerifiedPairSelector
    from grace_diag.probes import render_arm

    train = settings['freeze'] / dataset
    metadata = read_json(settings['freeze'] / 'freeze_manifest.json')['datasets'][dataset]['files_sha256']
    for name in ('train_raw.jsonl', 'train_manifest.jsonl'):
        if digest(train / name) != metadata[name]:
            raise ValueError(f'Frozen train hash mismatch: {train / name}')
    kept = {r['id'] for r in rows(train / 'train_manifest.jsonl') if r['keep_in_bank']}
    bank = {r['id']: {**r, 'function_uid': r['id']} for r in rows(train / 'train_raw.jsonl') if r['id'] in kept}
    pool = settings['pair_root'] / f'eligible_pairs.{dataset}.jsonl'
    selector = VerifiedPairSelector(list(rows(pool)), bank, dataset)
    if arm == 'B3-nodiff' and len(selector.pairs) != 1:
        raise ValueError('B3-nodiff requires the single reviewed pair used for the dataset validation and test releases')
    # Use the release's comparison of stripped source, with the raw file itself pinned.
    targets = frozen_labels(settings['freeze'], dataset, split)
    raw_file = train / f'{split}_raw.jsonl'
    if digest(raw_file) != metadata[raw_file.name]:
        raise ValueError(f'Frozen raw hash mismatch: {raw_file}')
    raw = index(raw_file)
    if raw.keys() != targets.keys():
        raise ValueError(f'Frozen raw target census mismatch: {raw_file}')
    for spec in rows(specs):
        uid = str(spec['id'])
        if spec['query_code'].strip() != raw[uid]['func'].strip():
            raise ValueError(f'B3 target code differs from the frozen split: {uid}')
        target = {k: spec[k] for k in ('id', 'query_code', 'nodes', 'edges')}
        if arm == 'B3-nodiff':
            pair, demos, _ = selector.select(target['query_code'])
            rendered = render_arm({**target, 'demonstrations_pair': demos}, arm, counter=counter)
            if rendered.evidence['truncated']['demo']:
                raise ValueError(f'B3-nodiff demo exceeds the locked budget: {uid}')
            yield {'id': uid, 'prompt': rendered.prompt, 'prompt_sha256': text_hash(rendered.prompt),
                   'demo_ids': [d['function_uid'] for d in demos]}
        else:
            yield selector.render_family(target, counter, arms=(arm,))[arm]


def prepare_inputs(arm, split, settings, generated, counter):
    """Return prompt groups and use the shared renderer only on the appropriate inputs."""
    sys.path[:0] = [str(SHARED / 'diagnostic_kit/src'), str(SHARED / 'tier1_prompt_tools')]
    overrides = settings['prompt_files']
    required = list(groups(arm, split))
    archive_root = settings.get('archive_root')
    if arm == 'B2' and (overrides or archive_root):
        raise ValueError('B2 reproduction must generate prompts directly from the frozen donor bank; prompt/archive overrides are disabled.')
    if archive_root and not overrides:
        sources = read_json(HERE / 'historical_prompt_sources.json')
        archived = {}
        for dataset, seed, _ in required:
            group_key = f'{split}|{dataset}|{arm}|{seed}'
            if group_key in sources:
                archived[seed, dataset] = str(archive_root / sources[group_key])
            elif arm == 'B3' and split == 'test':
                archived[seed, dataset] = str(archive_root / sources[f'test|{dataset}|B3-swap|{seed}'])
            else:
                raise ValueError(f'No archived prompt path for {group_key}. Clear ARCHIVE_ROOT to render the split.')
        if arm == 'B3' and split == 'test':
            return {name: list(unswap_b3(read_prompt_source(archived[seed, ds])))
                    if f'test|{ds}|B3|{seed}' not in sources else read_prompt_source(archived[seed, ds])
                    for ds, seed, name in required}
        overrides = archived
    if overrides:
        if set(overrides) != {(seed, dataset) for dataset, seed, _ in required}:
            raise ValueError('PROMPT_FILES must enumerate every (seed, dataset) for the selected split')
        return {name: read_prompt_source(overrides[seed, dataset]) for dataset, seed, name in required}

    runs = [(dataset, split) for dataset in DATASETS]
    specialized = {
        'B0': ('B0', 'prepare_b0'),
        'B1': (None, 'prepare_cached'),
        'B1-shuf': ('B1s/B1-shuf', 'prepare_shuf'),
        'B2-rand': ('B2s/B2-rand', 'prepare_rand'),
    }
    if arm in specialized:
        arm_dir, name = specialized[arm]
        if arm_dir:
            sys.path.insert(0, str(GRACE / arm_dir))
        module = __import__(name)
        output = generated / arm
        tok = counter.tok
        if arm == 'B0':
            module.prepare(settings['freeze'], output, runs, tok)
        elif arm == 'B1':
            module.prepare(arm, settings['b2_root'], output, runs, tok, frozen_root=settings['freeze'])
        elif arm == 'B1-shuf':
            b1 = generated / 'b1_reference'
            from prepare_cached import prepare
            prepare('B1', settings['b2_root'], b1, runs, tok, frozen_root=settings['freeze'])
            module.prepare(b1, settings['b2_root'], settings['freeze'], output, tok, runs=runs)
        else:
            module.prepare(settings['b2_root'], settings['freeze'], output, tok, runs=runs)
        return {name: list(rows(output / (name if arm in ('B1-shuf', 'B2-rand') else f'{dataset}/{split}')
                                / 'prompts.jsonl')) for dataset, _, name in required}

    results = {}
    if arm.startswith('B3'):
        counter.count = lru_cache(maxsize=50000)(counter.count)
    for dataset, _, name in required:
        if arm.startswith('B3'):
            specs = settings['specs_root'] / f'{dataset}_{split}_15arms.jsonl'
            results[name] = list(render_b3(arm, dataset, split, specs, settings, counter))
        else:
            files, base = b2_rows(settings, dataset, split, need_specs=arm == 'B1-full')
            if arm == 'B1-full':
                results[name] = [paired_prompt(arm, base[str(spec['id'])], spec, counter, split)
                                 for spec in rows(files['specs'])]
            else:
                results[name] = [paired_prompt(arm, row, None, counter, split) for row in base.values()]
    return results
