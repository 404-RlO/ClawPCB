"""Adapted from benchmark/evaluator/score.py. Probe actual SMD side, join by PTH only."""
import collections
def connectivity(layers, holes, probes):
    from shapely.geometry import Point

    parent = {
        (i, j): (i, j) for i, polys in enumerate(layers) for j in range(len(polys))
    }

    def find(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    def hits(i, xy):
        pt = Point(*xy)
        return [(i, j) for j, poly in enumerate(layers[i]) if poly.covers(pt)]

    for xy in holes:
        touched = [v for i in range(len(layers)) for v in hits(i, xy)]
        if touched:
            for v in touched[1:]:
                parent[find(v)] = find(touched[0])
    groups = collections.defaultdict(set)
    islands = collections.defaultdict(set)
    missing = []
    for pin, net, point, layer in probes:
        assert layer in (0, 1)
        found = hits(layer, point)
        if len(found) != 1:
            missing.append(pin)
            continue
        node = find(found[0])
        groups[net].add(node)
        islands[node].add(net)
    return dict(
        missing=missing,
        opens=sorted(n for n, s in groups.items() if len(s) > 1),
        shorts=[sorted(s) for s in islands.values() if len(s) > 1],
    )
