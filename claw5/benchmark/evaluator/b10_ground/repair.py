"""Propose straight ground bridges or a stitching via. Report unreachable terminals."""
from itertools import combinations
import math
import sys
import shapely as sh
from experiment import HOME, PCB, read, build, check, save
from ground_cam import features
from space import regions


def straight(a,b):
    dx,dy = (abs(u-v) for u,v in zip(a,b))
    return max(dx,dy)>0 and min(dx,dy,abs(dx-dy))<1e-6


def bridge(left,right,p,q,cell,via_guard):
    def clear(a,b):
        line = sh.LineString([a,b])
        return cell.covers(line) and not via_guard.intersects(line)
    # Prefer a direct pad-centre connection across a small gap.
    for _,a,b in sorted((math.dist(a,b),a,b) for _,*a in left for _,*b in right
                        if math.dist(a,b)<3 and straight(a,b)):
        if clear(a,b):
            return a,b
    # For a narrow break, extend into existing copper on both sides.
    near = sh.clip_by_rect(q,*p.envelope.buffer(2).bounds)
    if near.is_empty:
        return
    line = sh.shortest_line(p,near)
    if line.length>.15:
        return
    x,y = (round(v,2) for v in line.centroid.coords[0])
    opts = []
    for dx,dy in [(1,1),(1,0),(0,1),(1,-1)]:
        for d in range(-5,6):
            u,v = x+.01*d*abs(dy),y+.01*d*(not dy)
            a,b = [(round(u+t*dx,2),round(v+t*dy,2)) for t in (.16,-.16)]
            if q.covers(sh.Point(a)):
                a,b = b,a
            if (p.covers(sh.Point(a).buffer(.06)) and q.covers(sh.Point(b).buffer(.06))
                    and clear(a,b)):
                opts.append((cell.boundary.distance(sh.LineString([a,b])),a,b))
    if opts:
        return max(opts)[1:]


def reachable(cells,via):
    # A common terminal island or legal via site joins free-space regions.
    adj = {}
    for l,layer in enumerate(cells):
        for k,(g,ids) in enumerate(layer):
            adj[l,k] = set(ids)
    for k,(a,_) in enumerate(cells[0]):
        section = a.intersection(via)
        if section.is_empty:
            continue
        for j,(b,_) in enumerate(cells[1]):
            if section.intersects(b):
                adj[0,k].add((1,j))
                adj[1,j].add((0,k))
    seen = {0}
    while True:
        old = len(seen)
        for key,links in adj.items():
            if key in seen or seen.intersection(links):
                seen.update(links)
                seen.add(key)
        if len(seen)==old:
            return sorted(i for i in seen if isinstance(i,int))


def plan(folder):
    info,plane,cells,via,clean = regions(folder)
    check(not info['missing'] and not info['shorts'] and set(info['opens'])=={'GND'},'unexpected baseline')
    vias,_ = features(read(folder/'project'/PCB))
    guard = sh.union_all([sh.Point(x,y).buffer(.637) for _,n,x,y in vias if n!='GND'])
    groups = info['groups']
    seen = {0}
    lines,stitches = [],[]
    # Connect directly to the largest island. Recompute after each native iteration.
    for l,layer in enumerate(cells):
        for g,ids in layer:
            if 0 not in ids:
                continue
            for i in sorted(set(ids)-seen,reverse=True):
                pair = bridge(groups[i]['terms'],groups[0]['terms'],plane[l][i],plane[l][0],g,guard)
                if pair:
                    lines.append([l+1,*pair])
                    seen.add(i)
    for i in sorted(set(range(len(groups)))-seen):
        for l in (0,1):
            small = plane[l][i]
            if small.is_empty:
                continue
            area = small.intersection(plane[1-l][0]).intersection(clean).buffer(-.055)
            if area.is_empty:
                continue
            site = area.representative_point()
            if all(site.distance(sh.Point(p))>.86 for p in stitches):
                stitches.append(list(site.coords[0]))
                seen.add(i)
                break
    return dict(lines=sorted(lines,key=lambda a:-a[1][1]),vias=stitches,
                reachable=reachable(cells,via),connected_by_plan=sorted(seen),
                pending=[g['terms'] for i,g in enumerate(groups) if i not in seen])


if __name__=='__main__':
    dest = HOME/sys.argv[1]
    result = plan(dest/'C0')
    print(result)
    if len(sys.argv)>2:
        folder = build(dest,sys.argv[2],lines=result['lines'],vias=result['vias'])
        save(folder/'plan.json',result)
