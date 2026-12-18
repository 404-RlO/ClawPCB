"""Resolve development inputs without opening a reference or a reserved board."""
import csv, re
from learn import ROOT, load, need, sha

ORIGINAL = 'fullpcb-v1'
PACKS = (ORIGINAL, 'fullpcb-v2')

def directory(case):
    name = case.get('pack', ORIGINAL)
    need(name in PACKS and case['split'] == 'dev', 'unknown benchmark or reserved case')
    need(re.fullmatch(r'[A-Z]+[0-9]+', case['id']), 'invalid board id')
    return ROOT / 'benchmarks' / name

def packet(case):
    path = directory(case) / 'blind' / 'dev' / (case['id'] + '.zip')
    need(path.resolve().is_relative_to(directory(case).resolve() / 'blind' / 'dev')
         and sha(path) == case['sha'], 'development packet mismatch')
    return path

def original_inventory():
    return ROOT / 'benchmarks' / ORIGINAL / 'private' / 'inventory.csv'

def select_cases(ids, history):
    # The historical split covers more boards than the packaged v1 manifest.
    with original_inventory().open(encoding='utf-8-sig', newline='') as src:
        rows = csv.reader(src)
        next(rows)
        splits = {key: split for key, split, *_ in rows}

    catalog = {}
    hashes = set()
    for name in PACKS:
        manifest = ROOT / 'benchmarks' / name / 'manifest.json'
        if name != ORIGINAL and not manifest.exists():
            continue
        for row in load(manifest)['cases']:
            key = row['id']
            need(key not in catalog and row['sha256'] not in hashes, 'ambiguous board or duplicate packet')
            hashes.add(row['sha256'])
            catalog[key] = name, row
    seen = set(history)
    result = []
    for key in ids:
        need(key in catalog, 'unknown board')
        name, row = catalog[key]
        need(row.get('reference_air') == 0, 'reference has airwires or lacks a connectivity record')
        if name != ORIGINAL:
            for stage in ('refill', 'reopen'):
                check = row.get(stage)
                need(isinstance(check, list) and len(check) >= 2 and check[1] == 0,
                     'reference connectivity failed at ' + stage)
        need(splits.get(key, 'dev') == row['split'] == 'dev' and key not in seen and row['sha256'] not in seen,
             'repeated or reserved board')
        need(row['file'] == f'blind/dev/{key}.zip' and row['tier'] in ('core','extension','review','repair'),
             'unrecognized board path or tier')
        seen.update((key, row['sha256']))
        case = dict(id=key, pack=name, sha=row['sha256'], mode='F', layers=row['layers'],
                    split='dev', tier=row['tier'], level=row['level'])
        packet(case)
        result.append(case)
    return result
