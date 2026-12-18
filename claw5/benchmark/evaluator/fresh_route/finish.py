"""Test tangent corner and offset routing on an unreleased trial, before native validation."""
import argparse,hashlib,json,re
from validate import HOME,PCB,read,table,check,geometry,save,sha,load
from experiment import MM
from branches import inputs
from pcb_fillet import fillets


def apply(file,out,g):
    check(g['board_sha256']==sha(file) and g['geometry']=='PASS','stale trial')
    rows=read(file)
    tracks,objects=inputs(rows)
    fixed={n for group in g['match_groups'] for n in group['nets']}
    fixed.update(b['netName'] for k,b in table(rows,'LINE') if b['locked'])
    fixed.update(b['netName'] for k,b in table(rows,'ARC'))
    changes,counts=fillets(tracks,objects,fixed,g['stairs']['items'])
    canvas=table(rows,'CANVAS')[0][1]
    def xy(p):return [round(canvas['origin'+k]+v/MM,5) for k,v in zip('XY',p)]
    raw=file.read_text(encoding='utf8')
    offset=raw.rindex('{"type":"DOCHEAD"')
    ticket=max(h['ticket'] for h,b in rows)
    output=[]
    for line in raw[offset:].splitlines():
        hdr,body=line.split('||',1)
        h=json.loads(hdr)
        if h['type']!='LINE' or h['id'] not in changes:
            output.append(line.removesuffix('|'))
            continue
        obj=json.loads(body.removesuffix('|'))
        check(not obj['locked'] and obj['netName'] not in fixed,'protected')
        for index,(a,b,sweep) in enumerate(changes.pop(h['id'])):
            x,y=xy(a)
            u,v=xy(b)
            t=dict(obj,startX=x,startY=y,endX=u,endY=v)
            head=h.copy()
            if sweep:
                head.update(type='ARC')
                t.update(arcType='DOT',angle=sweep)
            if index:
                ticket+=1
                head.update(ticket=ticket,id=hashlib.sha256(f"{h['id']}-{ticket}".encode()).hexdigest()[:16])
                t.update(zIndex=ticket)
            output.append('||'.join(json.dumps(z,separators=(',',':')) for z in (head,t)))
    check(not changes,'missing trace')
    with out.open('x',encoding='utf8',newline='\n') as dest:
        dest.write(raw[:offset]+'|\n'.join(output))
    return counts,geometry(out)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('tag')
    p.add_argument('suffix')
    p.add_argument('--select',action='store_true',help='select only if all frozen geometric limits pass')
    a=p.parse_args()
    check(all(re.fullmatch('[A-Za-z0-9_-]+',n)for n in (a.batch,a.tag,a.suffix)),'path')
    d=HOME/a.batch
    if a.suffix=='modules':
        check(a.select and not (d/'ranking.json').exists(),'require an open module trial')
        from module_finish import apply as finish_modules
        finish_modules(d,a.tag)
        raise SystemExit(0)
    name=a.tag+'-'+a.suffix
    counts,g=apply(d/a.tag/PCB,d/(name+'.epcb2'),load(d/(a.tag+'-quality.json')))
    save(d/(name+'.json'),g)
    if a.select:
        from pcb_accept import metrics
        from validate import HERE
        profile=load(HERE.parents[1]/'constraints/LQ14F-B10-acceptance.json')
        limits={**profile['guard'],**{k:v for k,v in profile['goals'].items() if k not in ('p90_mm','worst_mm')}}
        actual=metrics(g)
        failed=[k for k,v in limits.items() if (actual[k]<v if k.endswith('.hv_pct') else actual[k]>v)]
        path=d/a.tag/PCB
        receipt=d/(a.tag+'-quality.json')
        selected=g['geometry']=='PASS' and not failed
        save(d/(a.tag+'-finish.json'),dict(source=sha(path),candidate=g['board_sha256'],selected=selected,
             profile=sha(HERE.parents[1]/'constraints/LQ14F-B10-acceptance.json'),failed=failed,changes=counts))
        if selected:
            path.rename(d/(a.tag+'-straight.epcb2'))
            receipt.rename(d/(a.tag+'-straight.json'))
            (d/(name+'.epcb2')).rename(path)
            save(receipt,g)
    print(counts,g['geometry'],g['counts'],g['stairs']['count'],g['direction']['hv_pct'],g['direction']['bottom']['hv_pct'],g['issues'][:2])
