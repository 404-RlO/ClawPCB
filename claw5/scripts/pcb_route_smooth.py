"""Local octilinear cleanup of a single free run, coordinates in mm.
Caller splits at all anchors (branches, vias and pins) and supplies a collision test.
"""
from math import atan2, degrees, dist
from itertools import pairwise
if __package__:
    from .pcb_refine import paths
    from .pcb_direction import direction_cost
else:
    from pcb_refine import paths
    from pcb_direction import direction_cost


def simplify(points, clear, short_mm=.4, *, policy="A", layer=1):
    """A preserves the old rank. Only explicit D runs may grow by min(5%, .8 mm)."""
    def alternatives(a,b):
        yield from paths(a,b,step=1000)
        if policy != "D":
            return
        x,y = a
        u,v = b
        for cut in (.5, .7, 1.0):
            if min(abs(u-x),abs(v-y)) < cut+short_mm:
                continue
            dx = cut if u>x else -cut
            dy = cut if v>y else -cut
            yield [a,(round(u-dx,5),y),(u,round(y+dy,5)),b]
            yield [a,(x,round(v-dy,5)),(round(x+dx,5),v),b]

    def rank(route):
        lengths = [dist(a, b) for a, b in pairwise(route)]
        return (sum(v < short_mm - 1e-6 for v in lengths[1:-1]),
                len(route) + direction_cost(route,layer,policy)/50,
                sum(v < short_mm - 1e-6 for v in lengths), round(sum(lengths), 6))

    def heading(a, b):
        return degrees(atan2(b[1] - a[1], b[0] - a[0]))

    def tidy(route):
        out = []
        for p in route:
            if out and p == out[-1]:
                continue
            if len(out) >= 2:
                angle = abs((heading(out[-2],out[-1])-heading(out[-1],p)+180) % 360 - 180)
                if angle > 45.001:
                    return None
                if angle < .001:
                    out.pop()
            out.append(p)
        return out

    route = list(points)
    if len(route) < 2 or len(set(route)) != len(route):
        raise ValueError("Expected a simple run")
    limit = rank(route)[-1]
    if policy == "D":
        limit += min(.8, .05*limit)
    # Bound the search to local edits. Each accepted replacement strictly improves rank.
    while True:
        initial = best = rank(route)
        chosen = None
        for i in range(len(route)-(1 if policy == "D" else 2)):
            for j in range(i+(1 if policy == "D" else 2), min(len(route),i+10)):
                for alt in alternatives(route[i],route[j]):
                    candidate = tidy(route[:i]+alt+route[j+1:])
                    if not candidate:
                        continue
                    cost = rank(candidate)
                    if (cost < best and cost[-1] <= (limit if policy == "D" else initial[-1])
                            and direction_cost(candidate,layer,policy) <= direction_cost(route,layer,policy)
                            and clear(alt)):
                        chosen, best = candidate, cost
        if chosen is None:
            return route
        route = chosen

