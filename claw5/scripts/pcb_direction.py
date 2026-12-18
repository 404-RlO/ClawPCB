"""B10 routing style costs and centerline measurements. Coordinates in mm."""
from collections import defaultdict
from itertools import pairwise
from math import dist, sqrt, sin, radians


def merged_runs(tracks):
    """Join collinear 45-degree pieces on one net/layer despite CAD splits."""
    groups = defaultdict(list)
    for t in tracks:
        (x, y), (u, v) = t['a'], t['b']
        dx, dy = u-x, v-y
        if t.get('angle') or min(abs(dx), abs(dy)) < 1e-5 or abs(abs(dx)-abs(dy)) > 2.1e-5:
            continue
        slope = 1 if dx*dy > 0 else -1
        groups[t['net'], t['layer'], slope, round(y-slope*x, 4)].append(sorted((x, u)))
    for (net, layer, *_), spans in groups.items():
        spans.sort()
        left, right = spans[0]
        for x, u in spans[1:]:
            if x > right+2e-5:
                yield net, layer, sqrt(2)*(right-left)
                left = x
            right = max(right, u)
        yield net, layer, sqrt(2)*(right-left)


def direction_cost(route, layer, policy):
    """Mirror b10_direction.h, interpolating for off-grid cleanup candidates."""
    if policy not in ('A','B','C','D') or layer not in (1, 2):
        raise ValueError('invalid routing policy or copper layer')
    if policy == 'A':
        return 0
    cost = 0
    for a, b in pairwise(route):  # caller has merged collinear vertices
        dx, dy = (abs(x-y) for x,y in zip(a,b))
        if min(dx,dy) < 1e-6:
            if (dx > dy) == (layer == 2):
                cost += 10*max(dx,dy)
        else:
            steps = dist(a,b)*10/sqrt(2)
            cost += 7*steps
            if policy in ('C','D'):
                cost += 10*max(0,steps-7) + 8*max(0,steps-21)
    return round(cost, 5)


def metrics(tracks):
    lengths = defaultdict(float)
    for t in tracks:
        a, b = t['a'], t['b']
        length = dist(a,b)
        theta = abs(radians(t.get('angle',0)))
        if theta:
            kind = 'arc'
            length *= theta / (2*sin(theta/2))
        elif abs(a[1]-b[1]) < 1e-5:
            kind = 'h'
        elif abs(a[0]-b[0]) < 1e-5:
            kind = 'v'
        else:
            kind = 'oblique'
        lengths[t['layer'],kind] += length
    runs = sorted(merged_runs(tracks), key=lambda r:-r[2])

    def summary(layers):
        h,v,arc,oblique = [sum(lengths[l,k] for l in layers) for k in ('h','v','arc','oblique')]
        total = h+v+arc+oblique
        selected = [(n,r) for n,l,r in runs if l in layers]
        long = [r for _,r in selected if r >= 3-1e-6]
        net, longest = selected[0] if selected else (None,0)
        return dict(hv_pct=round(100*(h+v)/total,3) if total else None,
                    h_mm=round(h,4),v_mm=round(v,4),arc_mm=round(arc,4),
                    oblique_mm=round(oblique,4),long_count=len(long),
                    long_mm=round(sum(long),4),excess_1mm=round(sum(max(0,r-1) for _,r in selected),4),
                    longest_net=net,longest_mm=round(longest,4))
    return dict(**summary([1,2]),top=summary([1]),bottom=summary([2]))

