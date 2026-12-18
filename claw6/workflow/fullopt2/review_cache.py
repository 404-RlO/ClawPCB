"""Controller-only reuse of per-board assessments. Never copy reference details into a design input."""
from learn import ROOT, load, sha
from packs import directory

AUDIT = ROOT / 'benchmarks' / 'audit-171'

def lookup(cases):
    index = AUDIT / 'card-hashes.json'
    hashes = load(index) if index.is_file() else {}
    manifests = {}
    result = {}
    locks = {}
    for case in cases:
        base = directory(case)
        if base not in manifests:
            manifests[base] = load(base / 'manifest.json')['files']
        key = case['id']
        card = AUDIT / 'pair' / 'cases' / key / '评价.json'
        def stale(reason):
            result[key] = dict(status='需复核', reason=reason)
        if not card.is_file() or key not in hashes:
            stale('没有已核验的逐板评价')
            continue
        digest = sha(card)
        if digest != hashes[key]:
            stale('评价版本已改变')
            continue
        data = load(card)
        ref = 'private/dev/' + key + '.zip'
        if (data['id'] != key or data['pack'] != base.name or data['sha256'] != case['sha']
                or data['referenceSha256'] != manifests[base].get(ref)
                or not (base / ref).is_file() or sha(base / ref) != data['referenceSha256']):
            stale('图板或题包版本已改变')
            continue
        locks[str(card.relative_to(ROOT))] = digest
        result[key] = dict(status='已核验', **{k:data[k] for k in
            ('grade','schematicStatus','pcbStatus','parityStatus','conclusion','extraAir')})
    return result, locks


def check_reference_air(reviews):
    # A project waiver can hide an unconnected item from both standard checks.
    blocked = [key for key, r in reviews.items() if r.get('extraAir', 0)]
    if blocked:
        raise ValueError('参考板存在被豁免的飞线，已从新训练排除 ' + ', '.join(blocked))
