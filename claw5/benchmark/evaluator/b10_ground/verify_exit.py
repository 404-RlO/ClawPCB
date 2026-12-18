"""Compare local reservations with their unchanged V4 baseline and signal-only control."""
import sys
import math
import zipfile
import shapely as sh
from experiment import HOME,PCB,read,load,save,table,sha,check,frozen,pinmap
from ground_cam import features,layers
from access import access,layout
from plan_exit import shift


def compare(dest,tag):
    prior=HOME/'ground02/V4'
    f=dest/tag
    file=f/'project'/PCB
    old=read(prior/'project'/PCB)
    new=read(file)
    c,s,t,cam,ink,native=[load(f/(key+'.json')) for key in
                          ('changes','saved','trial','cam','ink','native')]
    check(c['prior']==sha(prior/'project'/PCB) and c['staged']==sha(dest/'reserved'/tag/'project'/PCB),'previous board')
    check(sha(file)==s['board_sha256'] and t['board_sha256']==sha(f/'trial.epcb2'),'geometry binding')
    for k in ('save','reopen'):
        receipt=load(f/(k+'.json'))
        check(native[k]['sha']==sha(file) and native[k]['receipt']==sha(f/(k+'.json')),'receipt')
        d=receipt['drc']
        check(d['totalCount']==0 and d['state']=='passed' and not d['failedItems'] and not d['violations'],'native DRC')
        for key in ('ratlines','second'):
            a=receipt[key]
            check(not a['hasMore'] and not a['items'] and a['total']==0,'ratlines')
    check(cam['gerber']==sha(f/'gerber.zip')==ink['sha256']==native['gerber'],'export')
    check(cam['nets']==108 and not (cam['opens'] or cam['shorts'] or cam['missing']),'CAM')
    check(ink['viaSubset']==128 and ink['layers']==load(prior/'ink.json')['layers'],'ink or drill change')
    gate=load(prior/'saved.json')
    for g in (s,t):
        check(g['geometry']=='PASS' and g['counts']==gate['counts'] and g['direction']==gate['direction']
              and g['stairs']['count']==gate['stairs']['count'] and g['match_groups']==gate['match_groups'],'quality')
    expect=frozen(old)
    updates=shift(old,c['reservation'])
    check(c['updates']==updates,'incorrect update')
    for k,b in updates.items():
        expect['LINE',k]=b
    check(frozen(new)==expect and pinmap(new)==pinmap(old) and layout(new)==layout(old),'nonlocal edit')
    check(dict(table(new,'LINE'))==dict(table(old,'LINE'))|updates,'trace change')
    via,lines=features(new)
    original=[(x,y) for _,n,x,y in features(read(HOME/'ground01/V1/project'/PCB))[0] if n=='GND']
    holes=[(x,y) for _,n,x,y in via if n=='GND']
    check(len(holes)==32 and set(holes)==set(original)|set(map(tuple,c['vias'])),'via budget')
    bottom,=layers(f,['GBL'])
    main=max(sh.get_parts(bottom),key=lambda p:p.area)
    patch=max(sh.get_parts(main.buffer(-.1)),key=lambda p:p.area)
    direct=sum(patch.covers(sh.Point(p)) for p in c['vias'])
    def trunk(net):
        return max((sh.LineString([a,b]) for k,n,l,a,b,w in lines if n==net and l==2 and a[0]==b[0]),key=lambda g:g.length)
    clk,scl=trunk('C_PCLK'),trunk('M_SCL')
    stats=dict(sha=sha(file),direct=direct,main_area=main.area,pitch=scl.distance(clk),
               parallel=min(clk.bounds[3],scl.bounds[3])-max(clk.bounds[1],scl.bounds[1]),
               length=sum(math.dist(a,b) for _,n,l,a,b,_ in lines if n=='M_SCL'))
    for mode in ('slots','access','fine'):
        p=dest/(tag+'-'+mode+'.json')
        if mode=='fine' and not p.exists():
            save(p,access(f,step=.025,include_shells=True))
        a=load(p)
        check(a['board']==sha(file) and a['gerber']==cam['gerber'],'distance binding')
        v=load(HOME/'ground02'/('V4-'+mode+'.json'))
        check(len(a['paths'])==68 and set(a['paths'])==set(v['paths']),'terminal mismatch')
        stats[mode]={k:a[k] for k in ('median','p90','worst','over5')}
        stats[mode]['diff']={k:[dist,a['paths'][k]] for k,dist in v['paths'].items() if dist!=a['paths'][k]}
    return stats


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    results={}
    for tag in sys.argv[2:]:
        value=compare(dest,tag)
        print(tag,value['direct'],value['pitch'],value['length'],value['slots'],value['fine']['diff'],flush=True)
        results[tag]=value
    save(dest/'comparison.json',results)
