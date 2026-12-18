"""Apply fenced crystal guards to fresh, unwritten B10 trials and audit actual copper."""
import argparse
import hashlib
from itertools import pairwise, product
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys

from validate import HOME, PCB, HERE, check, geometry, sha, save, load, table, read
from electrical import shapes, gate
from ground_cam import features, pads, artwork, sh
from pcb_crystal_lane import shoulders, stations
from pcb_crystal_return import audit


def rules(root):
    manifest = load(root/'input.json')
    path = root/'fence-rules.json'
    check(sha(path)==manifest['crystal_fence']==manifest['files'][path.name], 'fence profile changed')
    for name in ('reference-lanes.json','reference-lane.bin','rules.electrical.json','electrical-plan.json'):
        check(sha(root/name)==manifest['files'][name], 'stale '+name)
    cfg=load(path)
    if cfg.get('reserve_rails'):
        for name in ('crystal-rails.json','fence-keep.bin'):
            check(sha(root/name)==manifest['files'][name], 'stale '+name)
    return cfg


def obstacles(rows):
    lands = {}
    for ref,pin,n,x,y,w,h,*_ in pads(rows):
        land = sh.box(x-w/2,y-h/2,x+w/2,y+h/2)
        lands.setdefault((ref,pin,n),[]).append(land)
    signals = [(l,shape) for k,n,l,kind,shape in shapes(rows) if n!='GND']
    foreign = [g for (_,_,n),gs in lands.items() if n!='GND' for g in gs]
    return lands,foreign,signals


def load_ids(rows, spec):
    names,pad_shapes = {},{}
    pp = pads(rows)
    for r in spec['rules']:
        names[r['id']] = []
        for ref in r['loads']:
            p, = [p for p in pp if p[0]==ref and p[2]==spec['ground']]
            key = ref+'.'+p[1]
            check(p[8]=='RECT' and not p[7], 'unsupported load footprint')
            x,y,w,h = p[3:7]
            names[r['id']].append(key)
            pad_shapes[key] = sh.box(x-w/2,y-h/2,x+w/2,y+h/2)
    return names,pad_shapes


def shield_path(zone,rails):
    """Keep the original GND trunk. Follow the outer copper on silk bypasses."""
    remaining = [r for r in rails if r['zone']==zone['id']]
    path = [zone['guard'][0]]
    extra = []
    for a,b in pairwise(zone['guard']):
        edge = sh.LineString([a,b])
        for r in list(remaining):
            if [list(a),list(b)]!=r['edge']:
                continue
            lane = r['points']
            check(len(lane)==4 and all(edge.distance(sh.Point(p)) < 1e-5 for p in (lane[0],lane[-1])),
                  'detached guard rail')
            path.extend(lane)
            extra.extend([p,q] for p,q in pairwise(lane))
            remaining.remove(r)
        path.append(b)
    check(not remaining and sh.LineString(path).is_simple,'unmatched rail edge')
    return path,extra


def design(root, rows, zones, cfg):
    """The core receives geometry only. All board- and CAD-specific data live here."""
    lands,foreign,signals = obstacles(rows)
    routes = load(HERE.parents[1]/'constraints/LQ14F-B10-routing.json')
    width = routes['widths_mil']['GND']*.0254
    clearance = cfg['clearance']+.003
    check(width <= cfg['guard_width']+1e-8, 'unqualified guard width')
    wire = sh.union_all(foreign + [g for l,g in signals if l!=2])
    dia = cfg['via_diameter']
    boundary = sh.box(3,3,97,57).buffer(3).buffer(-.95)
    artwork_root = root/'D-template-cam'
    silk = artwork(artwork_root/'placement.GTO')
    mask = artwork(artwork_root/'placement.GTS')
    fixed = sh.union_all([
        sh.union_all(foreign + [g for l,g in signals]).buffer(dia/2+clearance),
        sh.union_all([g for gs in lands.values() for g in gs]).buffer(dia/2+.103),
        silk.buffer(cfg['drill']/2+.11),mask.buffer(dia/2+.056)])
    sh.prepare(fixed)
    sh.prepare(wire)
    holes = [(x,y) for _,n,x,y in features(rows)[0]]
    chosen = []
    rails = load(root/'crystal-rails.json') if cfg.get('reserve_rails') else []
    def valid(x,y):
        return (sh.contains_xy(boundary,x,y) and not sh.intersects_xy(fixed,x,y)
                and all(math.hypot(x-u,y-v)>=cfg['min_pitch'] for u,v in holes))
    for zone in zones:
        path,added = shield_path(zone,rails)
        for a,b in added:
            check(sh.LineString([a,b]).distance(wire)>width/2+clearance,'rail blocked by foreign copper')
        base = sh.LineString(path)
        check(base.is_simple and zone['ground']=='GND','invalid guard')
        other = sh.union_all([sh.Polygon(z['area']) for z in zones if z['id']!=zone['id']]
                             + [sh.LineString(z['guard']) for z in chosen])
        def free(line,space):
            return (boundary.covers(line) and line.distance(wire)>space
                    and (other.is_empty or line.distance(other)>.25)
                    and line.intersection(base).length<.01)
        arms = shoulders(path,free,width/2+clearance)
        options = []
        for left,right in product(*[([arm,[]] if arm else [[]]) for arm in arms]):
            guard = [*left[::-1],*path,*right]
            if not sh.LineString(guard).is_simple:
                continue
            r = stations(guard,[path[0],path[-1]],valid,cfg)
            if r['count']<2:
                continue
            mouth = math.dist(guard[0],guard[-1])
            ends = max(r['end_gaps_mm'])
            rank = (max(0,ends-cfg['limits']['max_end_gap_mm']),
                    max(0,r['max_gap_mm']-cfg['limits']['max_pitch_mm']),
                    max(0,max(r['physical_anchor_distances_mm'])-cfg['limits']['max_return_mm']),
                    mouth, -len(left)-len(right), r['count'])
            options.append((rank,dict(id=zone['id'],**r,mouth_mm=mouth,
                                      previous_mouth_mm=math.dist(path[0],path[-1]),
                                      added=added+[list(p) for arm,anchor in [(left,path[0]),(right,path[-1])]
                                             for p in pairwise([anchor,*arm])])))
        check(options,'no legal fence on '+zone['id'])
        best = min(options,key=lambda p:p[0])[1]
        chosen.append(best)
        holes.extend(best['vias'])
    return dict(zones=chosen,width_mm=width,target_width_mm=cfg['guard_width'],production_approved=False)


def relabel(root,folder,rows,detail):
    """Run the frozen label placer again using the final, off-grid drill positions."""
    template = root/'labels.py'
    check(sha(template)==load(root/'input.json')['files']['labels.py'],'label solver changed')
    script = template.read_text(encoding='utf8')
    a,b = script.index('i=sys.argv[1];v=[]'),script.index('g=s.union_all(')
    positions = [(x,y) for _,_,x,y in features(rows)[0]]
    positions.extend(p for zone in detail['zones'] for p in zone['vias'])
    save(folder/'drills.json',positions)
    script = script[:a]+"""v=[s.Point(x,y).buffer(.32) for x,y in json.loads(Path(sys.argv[1]).read_bytes())]
"""+script[b:]
    solver = folder/'labels-final.py'
    with solver.open('x',encoding='utf8') as file:
        file.write(script)
    subprocess.run([sys.executable,'-B','-c',
                    "import runpy; runpy.run_path("+repr(str(solver.relative_to(root)))+",run_name='__main__')",
                    str((folder/'drills.json').relative_to(root)),folder.name+'/final'],
                   cwd=root,check=True,timeout=180)
    result = load(folder/'final-optimized.json')
    check(result.keys()==load(root/'poses.json').keys(),'incomplete silkscreen labels')
    return result


def emit(board, dest, rows, detail, labels=None):
    raw = board.read_text(encoding='utf8')
    offset = raw.rindex('{"type":"DOCHEAD"')
    canvas = table(rows,'CANVAS')[0][1]
    ticket = max(h['ticket'] for h,b in rows)
    lines = [line.removesuffix('|') for line in raw[offset:].splitlines()
             if json.loads(line.split('||',1)[0])['type']!='POURED']
    def xy(p):
        return [round(canvas['origin'+k]+v/.0254,5) for k,v in zip('XY',p)]
    expected = {(h['type'],h['id']):b for h,b in rows if h['type']!='POURED'}
    if labels:
        from lq14_board import designators
        refs=designators(rows)
        for i,line in enumerate(lines):
            hdr,payload=line.split('||',1)
            h=json.loads(hdr)
            if h['type']!='ATTR':
                continue
            b=json.loads(payload)
            if b['key']!='Designator':
                continue
            x,y,angle=labels[refs[b['parentId']]]
            u,v=xy((x,y))
            b.update(x=u,y=v,angle=angle)
            expected['ATTR',h['id']]=b
            lines[i]=hdr+'||'+json.dumps(b,separators=(',',':'),ensure_ascii=False)
    def add(kind,body):
        nonlocal ticket
        ticket += 1
        key = hashlib.sha256(f"{detail['input']}:{ticket}:guard".encode()).hexdigest()[:16]
        h = dict(type=kind,ticket=ticket,id=key)
        b = dict(body,zIndex=ticket,locked=True)
        lines.append('||'.join(json.dumps(o,separators=(',',':')) for o in (h,b)))
    via = next(b for _,b in table(rows,'VIA') if b['netName']=='GND'
               and b['viaDiameter']==25 and b['holeDiameter']==15 and b['viaType']=='NORMAL')
    edge = next(b for _,b in table(rows,'LINE') if b['netName']=='GND' and b['locked'] and b['layerId']==1)
    check(abs(edge['width']*.0254-detail['width_mm'])<1e-7,'width drift')
    for z in detail['zones']:
        for a,b in z['added']:
            x,y = xy(a)
            u,v = xy(b)
            add('LINE',dict(edge,startX=x,startY=y,endX=u,endY=v))
        for p in z['vias']:
            x,y = xy(p)
            add('VIA',dict(via,centerX=x,centerY=y))
    with dest.open('x',encoding='utf8',newline='\n') as f:
        f.write(raw[:offset]+'|\n'.join(lines))
    after = read(dest)
    new = {(h['type'],h['id']):b for h,b in after}
    check(all(new.get(k)==b for k,b in expected.items()) and
          len(new)==len(expected)+sum(len(z['added'])+z['count'] for z in detail['zones']),
          'changed pre-existing objects')


def synthesize(root,tag):
    cfg = rules(root)
    original = root/tag/PCB
    record = root/(tag+'-quality.json')
    check(not (root/'ranking.json').exists() and not (root/('probe-'+tag)).exists(),'closed batch')
    check(load(record)['board_sha256']==sha(original) and load(record)['geometry']=='PASS','trial geometry')
    rows = read(original)
    zones = gate(root,original)['zones']
    folder = root/(tag+'-fence')
    folder.mkdir()
    detail = design(root,rows,zones,cfg)
    detail['input'] = sha(original)
    dest = folder/'candidate.epcb2'
    labels = relabel(root,folder,rows,detail)
    emit(original,dest,rows,detail,labels)
    result = geometry(dest)
    save(folder/'geometry.json',result)
    detail['board'] = sha(dest)
    detail['profile'] = sha(root/'fence-rules.json')
    save(folder/'plan.json',detail)
    check(result['geometry']=='PASS','crystal fence geometry')
    gate(root,dest,folder/'electrical.json')
    original.rename(folder/'unfenced.epcb2')
    record.rename(folder/'unfenced.json')
    shutil.copyfile(dest,original)
    save(record,result)
    print(tag,'fence holes',[(z['id'],z['count'],z['max_gap_mm']) for z in detail['zones']],flush=True)


def verify_native(folder,copper,models):
    root = folder.parent
    cfg = rules(root)
    board = folder/'project'/PCB
    rows = read(board)
    report = load(folder/'electrical.json')
    check(report['board']==sha(board) and report['status']=='CAM_PASS' and
          report['gerber']==sha(folder/'gerber.zip')==copper[0]['gerber'],'stale crystal CAM')
    # Exact locked via set ties the native board to its particular candidate.
    actual = sorted((x,y) for k,n,x,y in features(rows)[0] if n=='GND')
    locked = {k for k,b in table(rows,'VIA') if b['locked'] and b['netName']=='GND'}
    marks = sorted((x,y) for k,n,x,y in features(rows)[0] if k in locked)
    matches = []
    for path in root.glob('K*L-fence/plan.json'):
        d = load(path)
        expected = sorted(tuple(p) for z in d['zones'] for p in z['vias'])
        if len(marks)==len(expected) and all(math.dist(a,b)<.00001 for a,b in zip(marks,expected)):
            matches.append((path,d))
    if len(matches)>1:
        matches = [(path,d) for path,d in matches if path.parent.name.startswith(
            (folder.name.split('-',1)[1] if folder.name.startswith(('probe-','placed-')) else load(root/'ranking.json')['selected'])+'-')]
    check(len(matches)==1,'unbound crystal fence')
    path,d = matches[0]
    check(d['board']==sha(path.parent/'candidate.epcb2') and d['input']==sha(path.parent/'unfenced.epcb2')
          and d['profile']==sha(root/'fence-rules.json'),'fence plan drift')
    names,lands = load_ids(rows,load(root/'rules.electrical.json'))
    guards = {z['id']:z['guard'] for z in d['zones']}
    zones = [dict(z,guard=guards[z['id']]) for z in report['zones']]
    rails = load(root/'crystal-rails.json') if cfg.get('reserve_rails') else []
    fixed = {k for k,b in table(rows,'LINE') if b['locked'] and b['netName']=='GND'}
    ground = sh.union_all([sh.LineString([a,b]) for k,n,l,a,b,w in features(rows)[1] if k in fixed and l==1])
    for z in report['zones']:
        trunk,_ = shield_path(z,rails)
        new_guard = sh.LineString(guards[z['id']])
        check(new_guard.buffer(.00001).covers(sh.LineString(trunk)) and
              ground.buffer(.00001).covers(new_guard),'guard truncated')
    checks = {}
    for name,m in models.items():
        check(m['board']==sha(board) and m['gerber']==report['gerber'],'stale paths')
        checks[name] = audit(zones,copper[1][0][0],copper[1][1][0],actual,m['pins'],names,
                             limits=cfg['limits'],pads=lands)
    ok = all(v['status']=='PASS' and sum(z['via_count'] for z in v['metrics'].values())==len(marks)
             for v in checks.values())
    return dict(status='PASS' if ok else 'BLOCK',board=sha(board),gerber=report['gerber'],
                plan=sha(path),tag=path.parent.name.split('-')[0],profile=d['profile'],
                checks=checks,production_approved=False)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('batch')
    cli.add_argument('seeds',type=int,nargs='+')
    args = cli.parse_args()
    check(re.fullmatch('[A-Za-z0-9_-]+',args.batch),'invalid batch')
    for seed in args.seeds:
        synthesize(HOME/args.batch,f'K{seed}L')
