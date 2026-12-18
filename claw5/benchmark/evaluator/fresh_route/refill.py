"""Rebuild every trial before selection. Only read this run's fresh inputs."""
import argparse
import re
import shutil
from validate import HOME,PCB,load,save,sha,check,evidence,check_initial
from assess import assess
from pcb_transfer import receipts


def refill(dest,tag,*,details=False):
    check(re.fullmatch('K[0-9]+L',tag),'invalid trial')
    path=dest/tag/PCB
    g=load(dest/(tag+'-quality.json'))
    check(g['geometry']=='PASS' and g['board_sha256']==sha(path),'trial geometry')
    # The native CAD adapter expects a flat batch directory.
    f=dest/('probe-'+tag)
    if not f.exists():
        f.mkdir()
        shutil.copytree(dest/tag,f/'project')
        verified,copper=evidence(f)
    else:
        verified,copper=assess(f),None
    check(sha(path)==sha(f/'trial.epcb2'),'probe does not match trial')
    return (f,verified,copper) if details else f


def apply_plan(probe,out,record):
    import hashlib,json
    from experiment import MM,read,table
    from ground_cam import features
    board=probe/'project'/PCB
    rows=read(board)
    raw=board.read_text(encoding='utf8')
    offset=raw.rindex('{"type":"DOCHEAD"')
    via,_=features(rows)
    ids={(x,y):key for key,n,x,y in via if n=='GND'}
    canvas=table(rows,'CANVAS')[0][1]
    bodies=dict(table(rows,'VIA'))
    ticket=max(h['ticket'] for h,b in rows)
    expected={(h['type'],h['id']):b for h,b in rows if h['type']!='POURED'}
    changes={}
    extra=[]
    def encode(a,b):return '||'.join(json.dumps(v,separators=(',',':')) for v in (a,b))
    for old,new in record['moves']:
        if old:
            key=ids[tuple(old)]
            obj=bodies[key]
            check(not obj['locked'] and key not in changes,'locked or repeated via')
            if not new:
                changes[key]=None
                del expected['VIA',key]
                continue
        else:
            ticket+=1
            key=hashlib.sha256(f"{record['board']}:{ticket}".encode()).hexdigest()[:16]
            obj=dict(next(bodies[k] for k in ids.values() if not bodies[k]['locked']),zIndex=ticket)
        x,y=new
        obj=dict(obj,centerX=round(canvas['originX']+x/MM,5),centerY=round(canvas['originY']+y/MM,5))
        expected['VIA',key]=obj
        if old:changes[key]=obj
        else:extra.append(encode(dict(type='VIA',ticket=ticket,id=key),obj))
    lines=[]
    for line in raw[offset:].splitlines():
        head=json.loads(line.split('||',1)[0])
        key=head.get('id')
        if head['type']=='POURED':continue
        if head['type']=='VIA' and key in changes:
            if changes[key] is None:continue
            line=encode(head,changes[key])
        lines.append(line.removesuffix('|'))
    out.mkdir()
    shutil.copytree(probe/'project',out/'project')
    (out/'project'/PCB).write_text(raw[:offset]+'|\n'.join(lines+extra),encoding='utf8',newline='\n')
    after=check_initial(out)
    check(expected=={(h['type'],h['id']):b for h,b in after},'unplanned changes')
    save(out/'allocation.json',record)
    return evidence(out)[0]


def prepare_design(dest,tag,f,profile,verified,copper):
    from plan import plan,PROFILE
    from pcb_transfer import compare_verified
    g,_,_,initial=verified
    cache=f/'proposal.json'
    if not cache.exists():save(cache,plan(f,verified,copper))
    record=load(cache)
    check(record['board']==g['board_sha256'] and record['gerber']==initial['normal']['gerber']
          and record['profile']==sha(PROFILE),'stale allocation')
    if not record['achievable'] or not record['moves']:return f,verified
    out=dest/('placed-'+tag)
    placed=apply_plan(f,out,record) if not out.exists() else assess(out)
    check(load(out/'allocation.json')==record,'wrong plan')
    new,_,ink,models=placed
    gate=compare_verified(verified,placed)
    # Only the initial design stage can allocate unused hole budget.
    # Every new hole must fit the original board cap. No later increase.
    check(new['counts']['vias']==record['final_vias']<=profile['guard']['vias'],'via budget')
    check(not (set(gate['style_issues'])-{'vias'}) and not any(gate['plane_issues'].values()),'allocation regression')
    residual={k:max(abs(v['mm']-record['models'][k]['pins'][pin]) for pin,v in a['pins'].items())
              for k,a in models.items()}
    if not (out/'prediction-error.json').exists():save(out/'prediction-error.json',residual)
    if (models['normal']['p90']>profile['goals']['p90_mm'] or
        models['normal']['worst']>profile['goals']['worst_mm']):return f,verified
    return out,placed


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('tags',nargs='+')
    a=p.parse_args()
    check(re.fullmatch('[A-Za-z0-9_-]+',a.batch),'batch')
    for tag in a.tags:
        print(tag,flush=True)
        refill(HOME/a.batch,tag)
