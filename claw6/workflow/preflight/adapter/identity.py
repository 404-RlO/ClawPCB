"""Bind the source inventory once, before any placements or subset exports."""

def footprint_ids(footprints, cfg):
    footprints = list(footprints)
    rows = []
    logos = []
    aliases = cfg.get('aliases', {})
    hole = 0
    for f in footprints:
        uid = f.m_Uuid.AsString()
        ref = f.GetReference()
        if ref == 'REF**':
            if 'MountingHole' in f.GetValue():
                hole += 1
                ref = 'MH' + str(hole)
            else:
                logos.append(uid)
                ref = 'LOGO'
        rows.append((uid, ref))

    # The old single LOGO entry means the whole unnumbered group. Use
    # source UUID order, never file order, layer, coordinates or artwork.
    group = aliases.get('LOGO', 'LOGO')
    multiple = len(logos) > 1
    if multiple and any(f.GetReference() == 'REF**' and 'MountingHole' not in f.GetValue()
                        and f.GetPadCount() for f in footprints):
        raise ValueError('duplicate REF** with pads requires explicit references')
    names = {uid: (f'{group}_{i}' if multiple else group)
             for i, uid in enumerate(sorted(logos), 1)}
    by_id = {}
    used = set()
    for uid, ref in rows:
        name = names.get(uid, aliases.get(ref, ref))
        if uid in by_id:
            raise ValueError(f'duplicate footprint UUID: {uid}')
        if name in used or (multiple and name == group):
            raise ValueError(f'ambiguous footprint label: {name}')
        by_id[uid] = name
        used.add(name)

    def expand(items):
        return [key for item in items
                for key in (names.values() if multiple and item == group else [item])]
    return by_id, expand(cfg['fixed']), expand(cfg['permanent'])
