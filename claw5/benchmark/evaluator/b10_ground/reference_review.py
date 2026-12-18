"""Check trial and saved copper, remeasure plane access and export a research copy."""
import argparse
import json
import zipfile
import numpy as np
import shapely as sh
from access import terminals,layout
from experiment import HOME, PCB, sha, load, read, check, save, table, copper, frozen, pinmap, geometry
from reference_plane import distances
from reference_trial import BASE,DIGEST,visual
from review_stages import exposed
from ground_cam import topology, features


def measure(folder,step,shells,plane,rows):
    via=[(x,y)for _,n,x,y in features(rows)[0] if n=='GND']
    smd,plated=terminals(shells, rows=rows)
    result=distances(plane[0][0],plane[1][0],smd,via+plated,(0,0,100,60),step)
    result.update(board=sha(folder/'project'/PCB),gerber=sha(folder/'gerber.zip'),
                  include_shells=shells,via_count=len(via))
    return result


def review(folder):
    pcb=folder/'project'/PCB
    rows=read(pcb)
    old=read(BASE/'project'/PCB)
    check(sha(BASE/'project'/PCB)==DIGEST==load(folder/'changes.json')['source'],'source changed')
    def fixed(source):
        return {(h['type'],h['id']):b for h,b in source if h['type']!='POURED' and not
                (h['type'] in ('LINE','VIA') and b['netName'] in ('VDD','GND') and not b['locked'])}
    check(fixed(rows)==fixed(old) and layout(rows)==layout(old) and pinmap(rows)==pinmap(old),'protected objects')
    trial=read(folder/'trial.epcb2')
    check(copper(trial)==copper(rows) and frozen(trial)==frozen(rows),'save mutations')
    meta=load(folder/'native.json')
    for phase in ('save','reopen'):
        receipt=folder/(phase+'.json')
        check(meta[phase]['sha']==sha(pcb) and sha(receipt)==meta[phase]['receipt'],'receipt')
        r=load(receipt)
        check(r['drc']['state']=='passed' and not any(r['drc'][k] for k in ('totalCount','violations','failedItems')),'drc')
        check(all(not any(r[k][a] for a in ('items','hasMore','total')) for k in ('ratlines','second')),'ratlines')
    for name,file in [('trial',folder/'trial.epcb2'),('saved',pcb)]:
        data=geometry(file)
        check(data['board_sha256']==sha(file)==load(folder/(name+'.json'))['board_sha256'],'stale geometry')
        failures=visual(load(BASE/'saved.json'),data)
        check(not failures,'appearance '+str(failures))
    check(exposed(rows)<=exposed(old),'extra ground ends')
    ink=load(folder/'ink.json')
    check(ink['sha256']==sha(folder/'gerber.zip')==meta['gerber'],'artwork hash')
    check(ink['layers']==load(BASE/'ink.json')['layers'] and ink['viaSubset']==data['counts']['vias'],'ink changed')
    results={}
    for f in [BASE,folder]:
        board=read(f/'project'/PCB)
        info,plane,_=topology(f)
        check(info['nets']==108 and info['ground_components']==1 and not any(info[k] for k in ('opens','shorts','missing')),'copper')
        main=max(sh.get_parts(plane[1][0]),key=lambda g:g.area)
        core=max(sh.get_parts(main.buffer(-.1)),key=lambda g:g.area)
        ground={(x,y)for _,n,x,y in features(board)[0] if n=='GND'}
        stats=dict(ground_area=info['groups'][0]['area'],main=main.area,core=core.area,
                   direct=sum(main.covers(sh.Point(p)) for p in ground),
                   robust=sum(core.covers(sh.Point(p)) for p in ground),
                   exposed=exposed(board),off_plane=len(ground)-sum(main.covers(sh.Point(p)) for p in ground))
        results[f.name]=stats
        for key,step,shells in [('normal',.05,True),('fine',.025,True),('no_shells',.05,False)]:
            a=measure(f,step,shells,plane,board)
            if f==BASE and shells:
                prior=load(HOME/'ground-audit'/('V14-fine.json' if key=='fine' else 'V14.json'))
                check(a['board']==prior['board'] and a['gerber']==prior['gerber'] and
                      all(prior['pins'][k]['mm']==v['mm'] for k,v in a['pins'].items()),'baseline drift')
            stats[key]=dict(p90=a['p90'],worst=a['worst'],pins={k:v['mm'] for k,v in a['pins'].items()})
            if f!=BASE:
                oldpins=results[BASE.name][key]['pins']
                delta={k:[oldpins[k],v]for k,v in stats[key]['pins'].items() if oldpins[k]!=v}
                print(key,a['p90'],a['worst'],delta,flush=True)
                check(all(after<=before for before,after in delta.values()),'pin regression')
                stats[key]['changes']=delta
                (folder/('plane-'+key+'.json')).write_text(json.dumps(a),encoding='utf8')
    old,new=results[BASE.name],results[folder.name]
    check(new['direct']>=old['direct'] and new['robust']>=old['robust'] and new['main']>=old['main'],'plane loss')
    check(new['normal']['worst']<old['normal']['worst'] and new['normal']['p90']<old['normal']['p90'],'no improvement')
    (folder/'reference-review.json').write_text(json.dumps(results,indent=2),encoding='utf8')
    bundle=folder.parent/('B10-'+folder.name+'-research.zip')
    files=[next((folder/'project').glob('*.eprj3')),pcb]
    if not bundle.exists():
        with zipfile.ZipFile(bundle,'x',compression=zipfile.ZIP_DEFLATED) as z:
            for file in files:z.write(file,file.relative_to(folder/'project'))
    with zipfile.ZipFile(bundle) as z:
        check(len(z.namelist())==2 and all(z.read(file.relative_to(folder/'project').as_posix())==file.read_bytes() for file in files),'package')
    print('research only',bundle,sha(bundle))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch')
    parser.add_argument('tag')
    args=parser.parse_args()
    review(HOME/args.batch/args.tag)

