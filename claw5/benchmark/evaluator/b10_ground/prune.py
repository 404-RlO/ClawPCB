"""Remove whole GND branches covered by same-layer copper after stripping GND traces."""
from collections import defaultdict
import sys
import shapely as sh
from experiment import HOME, PCB, read, save, build, check
from ground_cam import features, pads, topology


def branches(edges, fixed):
    adjacent = defaultdict(set)
    for k,(layer,a,b) in edges.items():
        for p in (a,b):
            if not fixed(layer,p):
                adjacent[layer,p].add(k)
    unseen = set(edges)
    for key in edges:
        if key not in unseen:
            continue
        group, stack = set(), [key]
        while stack:
            k = stack.pop()
            if k not in unseen:
                continue
            unseen.remove(k)
            group.add(k)
            l,a,b = edges[k]
            stack.extend(adjacent[l,a] | adjacent[l,b])
        yield sorted(group)


def prune(dest,tag):
    info,plane,_ = topology(dest/'Vstrip')
    check(not info['shorts'] and not info['missing'] and set(info['opens'])=={'GND'},'unexpected baseline')
    rows = read(dest/'V0/project'/PCB)
    via,tracks = features(rows)
    anchors = [[],[]]
    for r,p,n,x,y,w,h,t,kind,*_ in pads(rows):
        if n=='GND':
            for l in range(1+t):
                anchors[l].append(sh.Point(x,y).buffer(min(w,h)/2-.01))
    for k,n,x,y in via:
        if n=='GND':
            for layer in anchors:
                layer.append(sh.Point(x,y).buffer(.05))
    fixed = [sh.union_all(a) for a in anchors]
    cover = [sh.union_all(layer).buffer(.002) for layer in plane]
    edges = {}
    covered = set()
    for k,n,l,a,b,w in tracks:
        if n=='GND':
            edges[k] = (l,a,b)
            if cover[l-1].covers(sh.LineString([a,b]).buffer(w/2,quad_segs=24)):
                covered.add(k)
    groups = list(branches(edges,lambda l,p:fixed[l-1].covers(sh.Point(p))))
    remove = [k for g in groups if set(g)<=covered for k in g]
    folder = build(dest,tag,remove=remove)
    save(folder/'branches.json',dict(groups=groups,covered=sorted(covered)))
    print(len(covered),len(remove))


if __name__=='__main__':
    prune(HOME/sys.argv[1],sys.argv[2])
