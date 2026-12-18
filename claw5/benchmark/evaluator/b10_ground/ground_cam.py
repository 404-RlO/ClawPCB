"""Rebuild B10 copper connectivity from resolved Gerbers and plated drill locations."""
from collections import defaultdict
import json
import math
import tempfile
import shapely as sh
from shapely.geometry import Polygon, LineString
from gerbonara import ExcellonFile
from gerbonara.utils import approximate_arc, MM as UNIT
from experiment import HOME, PCB, MM, check, load, save, sha, read, table, Path, zipfile
from lq14_board import designators, pinmap
import pcb_ink


def pads(rows, *, with_ids=False):
    """World-space B10 lands and mechanical openings from this board, in mm."""
    check(hasattr(rows, 'footprints'), 'read the PCB with its footprint library')
    refs = designators(rows)
    pins = pinmap(rows)
    assigned = table(rows,'PAD_NET')
    remaining = {tuple(json.loads(key)[1:]) for key,_ in assigned}
    check(len(remaining)==len(assigned), 'repeated physical pad assignment')
    links = {b['parentId']: b['value'] for _,b in table(rows,'ATTR') if b['key']=='Footprint'}
    canvas = table(rows,'CANVAS')[0][1]
    parts = table(rows,'COMPONENT')
    check(len(parts)==len(refs) and {k for k,_ in parts}==set(refs)==set(links), 'component mismatch')

    def rotate(x, y, angle):
        check(angle%90==0, 'non-orthogonal B10 geometry')
        return ((x,y),(-y,x),(-x,-y),(y,-x))[int(angle%360)//90]

    def dimensions(shape, angle):
        return [round(abs(v)*MM,6) for v in rotate(shape['width'],shape['height'],angle)]

    lands = []
    for uid, part in parts:
        check(part['layerId']==1, 'B10 top-side placement only')
        ref = refs[uid]
        fp = rows.footprints[links[uid]]
        origin = table(fp,'CANVAS')[0][1]

        def world(x,y):
            u,v = rotate(x-origin['originX'],y-origin['originY'],part['angle'])
            return [round((part['x']+u-canvas['originX'])*MM,5),
                    round((part['y']+v-canvas['originY'])*MM,5)]

        for local,p in table(fp,'PAD'):
            key = uid,p['num'],local
            check(key in remaining, 'unmapped physical pad '+ref+'.'+p['num'])
            remaining.remove(key)
            check(p['layerId'] in (1,12), 'unsupported B10 pad layer')
            through = int(p['layerId']==12)
            angle = part['angle']+p['padAngle']
            shape = p['defaultPad']
            check(shape['padType'] in ('RECT','OVAL','ELLIPSE'), 'unsupported B10 pad')
            drill = [0.,0.]
            if through:
                check(p['plated'] and p['hole'], 'expected a plated B10 hole')
                drill = dimensions(p['hole'], angle+(p.get('relativeAngle') or 0))
            lands.append([ref,p['num'],pins[ref][p['num']],
                          *world(p['centerX'],p['centerY']),*dimensions(shape,angle),
                          through,shape['padType'],*drill])
            if with_ids:
                lands[-1].append(uid+local)
        for _,fill in table(fp,'FILL'):
            if fill['layerId']!=12:
                continue
            (circle,) = fill['path']
            kind,x,y,r = circle
            check(kind=='CIRCLE', 'unsupported mechanical opening')
            d = 2*r*MM
            lands.append([ref,'','',*world(x,y),d,d,1,'ELLIPSE',d,d])
            if with_ids:
                lands[-1].append(None)
    check(not remaining, 'pad missing from linked footprint')
    return lands


def features(rows):
    canvas = table(rows,'CANVAS')[0][1]
    def xy(b, prefix):
        return tuple(round((b[prefix+d]-canvas['origin'+d])*MM,6) for d in 'XY')
    via = [(k,b['netName'],*xy(b,'center')) for k,b in table(rows,'VIA')]
    tracks = [(k,b['netName'],b['layerId'],xy(b,'start'),xy(b,'end'),b['width']*MM)
              for k,b in table(rows,'LINE') if b['layerId'] in (1,2)]
    return via,tracks


def arc_features(rows):
    """Preserve the signed sweep. Use analytic endpoints for EDA coordinates."""
    canvas=table(rows,'CANVAS')[0][1]
    def xy(b,prefix):
        return tuple(round((b[prefix+d]-canvas['origin'+d])*MM,6) for d in 'XY')
    for key,obj in table(rows,'ARC'):
        if obj['layerId'] not in (1,2):continue
        check(obj.get('arcType','DOT')=='DOT','unsupported arc type')
        yield (key,obj['netName'],obj['layerId'],xy(obj,'start'),xy(obj,'end'),
               obj['width']*MM,obj['angle'])


# As in pcb_ink.artwork, with explicit circular strokes for B10 USB arcs.
def artwork(path):
    """Resolve all dark and clear Gerber primitives in their original order."""
    from gerbonara import GerberFile
    from gerbonara.utils import MM as unit_mm
    result=Polygon()
    batch=[]
    dark=True
    for item in GerberFile.open(path).objects:
        for p in item.to_primitives(unit=unit_mm):
            if dark!=p.polarity_dark and batch:
                group=sh.union_all(batch)
                result=result.union(group) if dark else result.difference(group)
                batch=[]
            dark=p.polarity_dark
            if type(p).__name__=='Arc':
                points = list(approximate_arc(p.cx,p.cy,p.x1,p.y1,p.x2,p.y2,p.clockwise,.0005))
                geom = LineString(points).buffer(p.width/2,quad_segs=24)
            elif type(p).__name__=='Line':
                geom=LineString([(p.x1,p.y1),(p.x2,p.y2)]).buffer(p.width/2,quad_segs=24)
            else:
                coords=p.to_arc_poly().approximate_arcs(.001).outline
                if len(coords)<3:
                    continue
                geom=sh.make_valid(Polygon(coords))
            if geom.area>1e-9:
                batch.append(geom)
    group=sh.union_all(batch)
    result=result.union(group) if dark else result.difference(group)
    return result


def layers(folder, exts):
    meta = load(folder/'native.json')
    check(sha(folder/'gerber.zip')==meta['gerber'] and
          sha(folder/'project'/PCB)==meta['reopen']['sha'],'stale export')
    with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(folder/'gerber.zip') as z:
        out = []
        for ext in exts:
            name, = [n for n in z.namelist() if n.endswith('.'+ext)]
            p = Path(temp)/('layer.'+ext)
            p.write_bytes(z.read(name))
            cache = folder/(sha(p)+'-'+ext+'.wkb')
            if not cache.exists():
                cache.write_bytes(artwork(p).wkb)
            out.append(sh.from_wkb(cache.read_bytes()))
        return out


def drills(folder, name):
    with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(folder/'gerber.zip') as z:
        path = Path(temp)/'holes.drl'
        path.write_bytes(z.read(name))
        for obj in ExcellonFile.open(path).objects:
            for p in obj.to_primitives(unit=UNIT):
                if type(p).__name__=='Circle':
                    yield p.x,p.y
                elif type(p).__name__=='Line':
                    yield (p.x1+p.x2)/2,(p.y1+p.y2)/2
                else:
                    raise ValueError('unsupported drill')


def topology(folder):
    top, bottom = layers(folder,['GTL','GBL'])
    polys = [list(sh.get_parts(g)) for g in (top,bottom)]
    trees = [sh.STRtree(a) for a in polys]
    parent = {}
    def find(a):
        parent.setdefault(a,a)
        while parent[a]!=a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    rows = read(folder/'project'/PCB)
    vias,tracks = features(rows)
    lands = pads(rows)
    plated = list(drills(folder,'Drill_PTH_Through.DRL'))
    expected = [(x,y) for _,_,x,y in vias]+[(x,y) for r,p,n,x,y,w,h,t,*_ in lands if t and n]
    check(all(any(math.dist(a,b)<.001 for b in plated) for a in expected),'missing plated hole')
    hits,missing = [],[]
    def touch(key,net,x,y,through):
        ids = []
        for l in range(1+through):
            found = trees[l].query(sh.Point(x,y),predicate='intersects')
            if len(found)!=1:
                missing.append((key,net,x,y,l))
                continue
            ids.append((l,int(found[0])))
        if len(ids)==2:
            parent[find(ids[1])] = find(ids[0])
        if ids:
            hits.append((ids[0],key,net,x,y))
    for r,p,n,x,y,w,h,t,*_ in lands:
        if n:
            touch(r+'.'+p,n,x,y,t)
    for k,n,x,y in vias:
        touch(k,n,x,y,1)
    nets,groups,terms = defaultdict(set),defaultdict(set),defaultdict(list)
    for i,k,n,x,y in hits:
        j = find(i)
        groups[j].add(n)
        nets[n].add(j)
        terms[j].append((k,x,y))
    shorts = [sorted(ns) for ns in groups.values() if len(ns)>1]
    opens = {n:len(ids) for n,ids in nets.items() if len(ids)>1}
    islands = sorted(nets['GND'],key=lambda j:(-len(terms[j]),j))
    plane = [[[] for _ in islands] for _ in range(2)]
    other = [[],[]]
    for l,layer in enumerate(polys):
        for i,p in enumerate(layer):
            j = find((l,i))
            if j in islands:
                plane[l][islands.index(j)].append(p)
            else:
                other[l].append(p)
    plane = [[sh.union_all(g) for g in layer] for layer in plane]
    groups = [dict(terms=terms[j],area=[round(plane[l][idx].area,5) for l in (0,1)])
              for idx,j in enumerate(islands)]
    info = dict(nets=len(nets),missing=missing,opens=opens,shorts=shorts,plated=len(plated),
                ground_components=len(groups),groups=groups,gerber=sha(folder/'gerber.zip'))
    return info,plane,other


def inspect_export(folder):
    """One native export, one topology. Return it for this board's distance checks."""
    result=topology(folder)
    info=result[0]
    if (folder/'cam.json').exists():
        check(load(folder/'cam.json')==json.loads(json.dumps(info)),'stale CAM')
    else:
        save(folder/'cam.json',info)
    ink=pcb_ink.inspect(folder/'gerber.zip',{},.1,reader=artwork)
    save(folder/'ink.json',ink)
    print(folder.name,info['nets'],'nets',len(info['opens']),'opens',len(info['shorts']),'shorts',ink['status'],flush=True)
    return result


if __name__=='__main__':
    import sys,argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch')
    parser.add_argument('tags',nargs='+')
    args=parser.parse_args()
    for tag in args.tags:
        inspect_export(HOME/args.batch/tag)
