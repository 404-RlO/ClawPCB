"""Fixed B10 local trial. Reserve a GND hole before replaying the adjacent M_SCL branch."""
import sys
import shutil
import json
import math
from experiment import (HOME, PCB, MM, read, load, save, native, check, table,
                        geometry, build, sha, frozen)
from ground_cam import features


def shift(rows,point):
    # Find the longest vertical on M_SCL, keep 45-degree corners and the two outer endpoints.
    edges = [(k,a,b) for k,n,l,a,b,w in features(rows)[1] if n=='M_SCL' and l==2]
    key,a,b = max((e for e in edges if e[1][0]==e[2][0]),key=lambda e:math.dist(e[1],e[2]))
    check(b[1]<point[1]<a[1] and a[0]<point[0],'outside M_SCL corridor')
    def prev(pos):
        e, = [e for e in edges if e[2]==pos]
        return e
    def nxt(pos):
        e, = [e for e in edges if e[1]==pos]
        return e
    before,after = prev(a),nxt(b)
    chain = [prev(before[1]),before,(key,a,b),after,nxt(after[2])]
    check(all(i[1][1]==i[2][1] for i in (chain[0],chain[-1])),'unexpected topology')
    dx = point[0]+.675-a[0]
    lines = dict(table(rows,'LINE'))
    changes = {}
    length = 0.
    for i,(k,s,t) in enumerate(chain):
        p = dict(lines[k])
        check(not p['locked'] and p['width']==8,'protected line')
        for name in (['endX'] if i==0 else ['startX'] if i==4 else ['startX','endX']):
            p[name] = round(p[name]+dx/MM,5)
        changes[k] = p
        length += math.dist((s[0]+(dx if i else 0),s[1]),(t[0]+(dx if i<4 else 0),t[1]))-math.dist(s,t)
    check(abs(length)<1e-6,'detour')
    return changes


def trial(dest,tag):
    check(tag in ('V5','V5control','V6','V6control'),'unsupported trial')
    prior=HOME/'ground02/V4'
    data=load(prior/'changes.json')
    via=data['vias'].copy()
    site=[42.95,29.0] if tag.startswith('V5') else [42.65,28.95]
    if tag=='V5':
        via[via.index([5.2,45.6])] = site
    if tag=='V6':
        via[via.index([55.2,2.2])] = [50.6,2.2]
        via[via.index([45.8,1.0])] = site
    check(len(via)==len(set(map(tuple,via)))==12,'budget')
    stage=dest/'reserved'
    stage.mkdir(exist_ok=True)
    draft=build(stage,tag,remove=data['remove'],vias=via)
    source=draft/'project'/PCB
    ref=read(source)
    updates=shift(ref,site)
    folder=dest/tag
    folder.mkdir()
    shutil.copytree(draft/'project',folder/'project')
    board=folder/'project'/PCB
    raw=source.read_text(encoding='utf8')
    idx=raw.rindex('{"type":"DOCHEAD"')
    kept=[]
    for entry in raw[idx:].splitlines():
        head=entry.split('||',1)[0]
        h=json.loads(head)
        if h['type']=='LINE' and h['id'] in updates:
            entry=head+'||'+json.dumps(updates[h['id']],separators=(',',':'))
        kept.append(entry.removesuffix('|'))
    board.write_text(raw[:idx]+'|\n'.join(kept),encoding='utf8',newline='\n')
    shutil.copyfile(board,folder/'trial.epcb2')
    g=geometry(board)
    save(folder/'trial.json',g)
    check(g['geometry']=='PASS' and g['direction']['hv_pct']>=85,'geometry')
    save(folder/'changes.json',dict(load(draft/'changes.json'),updates=updates,reservation=site,
                                   prior=sha(prior/'project'/PCB),staged=sha(source)))
    native(folder,expected_routes=updates)


if __name__=='__main__':
    d=HOME/sys.argv[1]
    d.mkdir(exist_ok=True)
    trial(d,sys.argv[2])
