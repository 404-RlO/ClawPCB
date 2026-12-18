"""Drop complete reference branches only where a wide same-layer pour is expected.
The native checks and the independent manufacturing copper still have to pass.
"""
from validate import PCB,read,table,sh,geometry,save,sha,check
from pcb_plane import visual
from branches import inputs
from prune import branches
import json
import math


def redundant(rows):
    tracks,objects=inputs(rows)
    anchors=[[],[]]
    foreign=[[],[]]
    for n,l,kind,g in objects:
        (anchors if n=='GND' else foreign)[l-1].append(g)
    edges={}
    eligible=set()
    locks={key for key,line in table(rows,'LINE') if line['locked']}
    for k,n,l,a,b,w in tracks:
        if n=='GND':
            edges[k]=(l,a,b)
        else:
            foreign[l-1].append(sh.LineString([a,b]).buffer(w/2))
    masks=[sh.union_all(layer) for layer in anchors]
    def fixed(l,p):
        return masks[l-1].covers(sh.Point(p))
    obstacles=[sh.STRtree(layer) for layer in foreign]
    for k,(l,a,b) in edges.items():
        if k not in locks and not len(obstacles[l-1].query(sh.LineString([a,b]),predicate='dwithin',distance=.34)):
            eligible.add(k)
    groups=list(branches(edges,fixed))
    # Prefer to retire bent runs. Limit removed straight copper so neither
    # layer nor the entire drawing loses its horizontal/vertical proportion.
    def reserve(layer):
        lengths=[(math.dist(a,b),a[0]!=b[0] and a[1]!=b[1])
                 for _,_,l,a,b,_ in tracks if not layer or layer==l]
        return sum(d for d,diag in lengths if diag)/sum(d for d,_ in lengths)
    removed=[]
    full=reserve(0)
    for l in (1,2):
        fraction=max(full,reserve(l))
        pool=[]
        for group in groups:
            if edges[group[0]][0]!=l or not set(group)<=eligible:continue
            gain=0.
            for key in group:
                _,a,b=edges[key]
                gain+=math.dist(a,b)*(int(a[0]!=b[0] and a[1]!=b[1])-fraction)
            pool.append((gain,group))
        budget=0.
        for gain,group in sorted(pool,reverse=True):
            if budget+gain>=0:
                budget+=gain
                removed.extend(group)
    return removed


def simplify(out,tag):
    file=out/tag/PCB
    before=file.read_bytes()
    # make.py has just analysed this exact file. Only reuse that result inside this step.
    from validate import load,HERE
    original=load(out/(tag+'-quality.json'))
    check(original['board_sha256']==sha(file) and
          original['rules_sha256']==sha(HERE.parents[1]/'constraints/LQ14F-B10-routing.json'),'stale geometry')
    if original['geometry']!='PASS':return
    removed=set(redundant(read(file)))
    if not removed:return
    text=before.decode('utf8')
    offset=text.rindex('{"type":"DOCHEAD"')
    keep=[]
    for line in text[offset:].splitlines(keepends=True):
        h=json.loads(line.split('||',1)[0])
        if h['type']=='LINE' and h['id'] in removed:continue
        keep.append(line)
    path=out/(tag+'-covered.epcb2')
    path.write_bytes((text[:offset]+''.join(keep)).encode('utf8'))
    new=geometry(path)
    selected=new['geometry']=='PASS' and not visual(original,new)
    save(out/(tag+'-coverage.json'),dict(original=sha(file),removed=sorted(removed),selected=selected,trial=sha(path)))
    print(tag,'coverage',len(removed),new['counts'],new['direction']['hv_pct'],new['stairs']['count'],selected,flush=True)
    if selected:
        (out/(tag+'-full.epcb2')).write_bytes(before)
        path.replace(file)
        report=out/(tag+'-quality.json')
        report.rename(out/(tag+'-full-quality.orig'))
        save(report,new)


if __name__=='__main__':
    import argparse,re
    from validate import HOME
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('tag')
    a=p.parse_args()
    check(re.fullmatch('[A-Za-z0-9_-]+',a.batch) and re.fullmatch('K[0-9]+L',a.tag),'invalid id')
    out=HOME/a.batch
    check(not (out/'ranking.json').exists() and not (out/(a.tag+'-coverage.json')).exists(),'closed trial')
    simplify(out,a.tag)
