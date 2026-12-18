"""Search ordered placement domains using pin coordinates and actual component envelopes (mil)."""
import argparse
import json
import math
from pathlib import Path


def crossing_pairs(pins, links):
    """Proper intersections of straight pin-to-pin projections, indexed by input link."""
    def side(a, b, p):
        return (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])

    segments = [(i, pins[a], pins[b]) for i, (a,b,_) in enumerate(links)
                if a in pins and b in pins]
    pairs = []
    for j, (i,a,b) in enumerate(segments):
        for k,c,d in segments[:j]:
            if (side(a,b,c)*side(a,b,d) < 0 and side(c,d,a)*side(c,d,b) < 0):
                pairs.append([k,i])
    return pairs


def _modules(domains, electrical, module_inputs):
    """Resolve one coordinate-free contract, shared by all placement candidates."""
    if __package__:
        from . import pcb_modules
    else:
        import pcb_modules
    inputs = dict(module_inputs or {})
    contract = inputs.pop("contract", None)
    if electrical is not None:
        for key, field in (("pinmap", "pinmap"), ("electrical", "profile")):
            if inputs.setdefault(key, electrical[field]) != electrical[field]:
                raise ValueError("Module and placement electrical inputs differ")
    elif inputs.get("electrical") is not None:
        raise ValueError("Module profile requires electrical placement")
    if contract is None:
        contract = pcb_modules.build(**inputs)
    else:
        pcb_modules.verify(contract, **inputs)
    index = {ref: i for i, domain in enumerate(domains) for ref in domain[0]["parts"]}
    if inputs["pinmap"].keys() != index.keys():
        if module_inputs is not None:
            raise ValueError("Module and placement part inventories differ")
        # Older electrical-only jobs may describe the clock domains alone.
        # They still get zone checks, never a whole-board module contract.
        return {"module_inventory_difference": sorted(inputs["pinmap"].keys() ^ index.keys())}
    mapping = {key: sorted({index[r] for r in mod["members"]})
               for key, mod in contract["modules"].items()}
    return {"module_contract": contract, "module_domains": mapping}


def search(domains,links,bounds,keepouts=(),width=64,spacing=10,crossing_penalty=0,electrical=None,
           module_inputs=None):
    """Search rigid blocks. module_inputs accepts pcb_modules.build arguments
    and an optional saved contract to verify before pruning any candidates.
    """
    if electrical is not None:
        if __package__:
            from .pcb_electrical import placement_domains
        else:
            from pcb_electrical import placement_domains
        domains=placement_domains(domains,electrical)
    if (type(width) is not int or width<1 or not math.isfinite(spacing) or spacing<0 or
            not math.isfinite(crossing_penalty) or crossing_penalty<0 or
            not domains or any(not math.isfinite(w) or w<=0 for _,_,w in links)):
        raise ValueError('Invalid search settings')
    if any(len(r)!=4 or not all(math.isfinite(x) for x in r) or r[0]>=r[2] or r[1]>=r[3]
           for r in [bounds,*keepouts]):
        raise ValueError('Invalid board bounds or keepout')
    if any(len(xy)!=2 or not all(math.isfinite(v) for v in xy)
           for domain in domains for item in domain for xy in item['pins'].values()):
        raise ValueError('Invalid search settings')
    terminals = set()
    for domain in domains:
        if not domain:
            raise ValueError('Empty placement domain')
        for item in domain:
            if (item['parts'].keys() != domain[0]['parts'].keys() or
                    item['pins'].keys() != domain[0]['pins'].keys()):
                raise ValueError('Inconsistent component or terminal inventory')
            if any(len(pose)!=3 or not all(math.isfinite(v) for v in pose)
                   for pose in item['parts'].values()):
                raise ValueError('Invalid placement')
        terminals.update(domain[0]['pins'])
    if any(a not in terminals or b not in terminals for a,b,_ in links):
        raise ValueError('Unresolved terminal')
    modules = (_modules(domains, electrical, module_inputs)
               if electrical is not None or module_inputs is not None else {})

    def rank(candidate):
        # Keep base cost separate so earlier crossings are never charged twice.
        cost, ids, _, _, pts = candidate
        if crossing_penalty:
            cost += crossing_penalty * len(crossing_pairs(pts, links))
        if not math.isfinite(cost):
            raise ValueError('Nonfinite cost')
        return cost, ids

    def overlap(a,b):
        return all(a[i]<b[i+2]+spacing and b[i]<a[i+2]+spacing for i in (0,1))
    beam=[(0,[],{},list(keepouts),{})]
    history=[]
    for domain in domains:
        pool=[]
        tried=0
        for score,ids,parts,blocks,pins in beam:
            for i,item in enumerate(domain):
                tried+=1
                if electrical is not None and item.get('blocked'):
                    continue
                new=item['boxes']
                reserved=item.get('reservations',[]) if electrical is not None else []
                if not new or not item['parts'] or parts.keys() & item['parts'].keys() or pins.keys() & item['pins'].keys():
                    raise ValueError('Invalid or repeated block')
                if any(len(a)!=4 or not all(bounds[k]<=a[k]<a[k+2]<=bounds[k+2] for k in (0,1)) for a in [*new,*reserved]):
                    continue
                if any(not any(l<=x<=r and t<=y<=b for l,t,r,b in new)
                       for x,y in item['pins'].values()):
                    raise ValueError('Terminal outside block envelopes')
                if any(overlap(a,b) for j,a in enumerate(new) for b in blocks+new[:j]):
                    continue
                if any(overlap(a,b) for a in reserved for b in blocks):
                    continue
                pts={**pins,**item['pins']}
                cost=score+item.get('penalty',0)
                for a,b,w in links:
                    if a in pts and b in pts and (a not in pins or b not in pins):
                        x,y=sorted(abs(u-v) for u,v in zip(pts[a],pts[b],strict=True))
                        cost+=w*(y+.41421356*x+min(x,12))
                pool.append((cost,ids+[i],{**parts,**item['parts']},blocks+new+reserved,pts))
        if not pool:
            raise ValueError(f'Empty placement domain at stage {len(history)}')
        beam=sorted(pool,key=rank)[:width]
        history.append(dict(tried=tried,legal=len(pool),kept=len(beam)))
    candidates = []
    for cost, ids, parts, _, pins in beam:
        pairs = crossing_pairs(pins, links)
        spans = [math.dist(pins[a], pins[b]) for a,b,_ in links]
        candidates.append(dict(cost=round(cost+crossing_penalty*len(pairs),5),
                               indices=ids, parts=parts, crossing_pairs=pairs,
                               crossing_count=len(pairs), span_mil=round(sum(spans),5),
                               longest_span_mil=round(max(spans,default=0),5)))
        if electrical is not None:
            candidates[-1]['electrical_zones_mm']=[z for domain,i in zip(domains,ids)
                                                   for z in domain[i].get('zones',[])]
    return dict(stages=history,candidates=candidates,**modules)


def closed_frame(center,half_sizes,overlaps):
    """Return a complete rectangular outline. Never silently drop individual edges."""
    x,y=center
    for w,h in half_sizes:
        if not all(math.isfinite(v) and v>0 for v in (w,h)):
            raise ValueError('Invalid frame')
        pts=[(x-w,y-h),(x+w,y-h),(x+w,y+h),(x-w,y+h)]
        edges=list(zip(pts,pts[1:]+pts[:1]))
        if not any(overlaps(a,b) for a,b in edges):
            return edges
    raise ValueError('No complete frame fits')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('spec',type=Path)
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    result=search(**json.loads(args.spec.read_text(encoding='utf-8-sig')))
    with args.out.open('x',encoding='utf8') as f:
        json.dump(result,f,indent=2)

