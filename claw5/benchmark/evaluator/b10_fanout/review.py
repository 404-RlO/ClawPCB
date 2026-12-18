"""Measure saved B10-245 camera routing. All distances in mm."""
import argparse,json,sys
from collections import Counter,defaultdict
from math import dist
from fanout import HOME,BASE as OLD,HERE,sha,load
from experiment import BASE
from fine import read,copper
from geometry import stats,background,bundle_span,BUS
from compare import verify
from pcb_stairs import direction

def extras(tracks,vias,pads):
    by_net={}
    ends=Counter()
    crossing=[]
    for n in sorted(BUS):
        totals=0
        points=[]
        vertices=defaultdict(list)
        for m,l,x,y,u,v,w,angle in tracks:
            if m!=n:continue
            assert not angle
            a,b=(x,y),(u,v)
            points.extend((a,b))
            totals+=abs(x-u)+abs(y-v)
            vertices[l,a].append(direction(a,b))
            vertices[l,b].append(direction(b,a))
            if l==2 and x==u and min(y,v)<16<max(y,v):crossing.append((x,n))
        for (l,p),ds in vertices.items():
            if len(ds)==2 and (None in ds or (ds[1]-ds[0])%8!=4):
                if not any(m==n and dist(p,(x,y))<.0001 for m,x,y,*_ in vias):
                    ends['fpc' if p[1]<16 else 'u17']+=1
        # Terminal positions on the drawn tracks, not the nominal pad centres.
        a,b=[min(points,key=lambda p:dist(p,(x,y)))for _,m,x,y,*_ in pads if n==m]
        by_net[n]=round((totals-abs(a[0]-b[0])-abs(a[1]-b[1]))/2,5)
    crossing.sort()
    gaps=[]
    if len(crossing)==8 and {n for x,n in crossing}==BUS:
        gaps=[round(b[0]-a[0],5)for a,b in zip(crossing,crossing[1:])]
    return dict(back=round(sum(by_net.values()),3),back_by_net=by_net,gaps=gaps,
                fpc=ends['fpc'],u17=ends['u17'])

def main(flow=None, *, run=None, baseline='fan15', previous='fan-final'):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',help='final run directory name under LQ14F')
    p.add_argument('--preview',action='store_true',help='Check available geometry, never write a report')
    p.add_argument('--runs',nargs='+',default=[run or ('flow04' if flow else 'fan15')])
    opts=p.parse_args()
    root=HOME/opts.output
    if not __debug__ or root.resolve().parent!=HOME.resolve():p.error('Invalid directory or disabled checks')
    if any((HOME/d).resolve().parent!=HOME.resolve() for d in opts.runs):p.error('invalid run')
    if not opts.preview:root.mkdir(exist_ok=True)
    sys.path[:0]=[str(root),str(HERE.parent/'b10_bus')]
    sys.path.insert(0,str(OLD))
    from place import P,pads,boxes,documents,table,refs,pinmap,nets,ox,oy,mm
    from lq14_quality import analyze
    from pcb_route_quality import tangent
    fixed=load(BASE/'poses.json')
    assert all(load(HOME/d/'poses.json')==fixed for d in opts.runs)
    P.update(load(BASE/'pos9.json'))
    padlist=[[n,net,x,y,round(w,4),round(h,4),int(bool(t)),d]for n,net,x,y,w,h,t,d in pads()]
    bounds={n:[round(z,4)for z in b.bounds]for n,b in boxes()}
    boards={};scores={};checks={}
    def board(key,folder,tag):
        f=folder/tag/'pcb/PCB.epcb2'
        a=analyze(f)
        d=documents(f.read_text(encoding='utf8'))[-1][1]
        assert pinmap(d)==nets
        assert {refs[k]:[b[x] for x in ('x','y','angle','layerId')]for k,b in table(d,'COMPONENT')}==fixed
        if key=='Reference':
            assert sha(f)==load(folder/'metrics.json')['scores'][key]['sha']
        else:
            assert a['geometry']=='PASS'
            assert a['direction']['hv_pct']>85
            if not opts.preview:
                assert a['counts']==load(folder/(tag+'-saved-quality.json'))['counts']
                checks[key]=verify(folder,tag,f)
        tracks=[];lengths=Counter()
        for kind in ['LINE','ARC']:
            for _,b in table(d,kind):
                x,y,u,v=[round((b[prop]-offset)*mm,5)for prop,offset in [('startX',ox),('startY',oy),('endX',ox),('endY',oy)]]
                n=b['netName'];angle=b.get('angle',0)
                tracks.append([n,b['layerId'],x,y,u,v,b['width'],angle])
                lengths[n]+=tangent((x,y),(u,v),angle)[2]

        vias=[[b['netName'],round((b['centerX']-ox)*mm,4),round((b['centerY']-oy)*mm,4),b['viaDiameter'],b['holeDiameter']]for _,b in table(d,'VIA')]
        cnt=Counter(t[0]for t in vias)
        boards[key]=dict(tracks=tracks,vias=vias,pads=padlist,boxes=bounds,steps=[[q['net'],q['layer'],*q['a'],*q['b']] for q in a['stairs']['items']])
        c=a['counts'];direc=a['direction']
        scores[key]=dict(sha=sha(f),hv=direc['hv_pct'],long=direc['long_count'],bends=c['bends'],short=c['short_between_bends'],
            steps=a['stairs']['count'],vias=c['vias'],ground=cnt['GND'],other=cnt.total()-cnt['GND'],length=c['total_mm'],
            nets_mm=dict(lengths),arcs=c['arcs'],skew=[r['skew_mil']for r in a['match_groups']],
            hv_mm=round(direc['h_mm']+direc['v_mm'],4),oblique=direc['oblique_mm'],arc_mm=direc['arc_mm'])

        scores[key].update(stats(tracks,vias))
        scores[key]['span8']=bundle_span([t[:6]for t in tracks if t[0] in BUS],8)[0]
        scores[key].update(extras(tracks,vias,padlist))
        if flow:scores[key].update(flow.readability(tracks,vias,BUS))
        print(key,*(scores[key][k] for k in fields),flush=True)
        return background(tracks,vias)
    fields='bus span span5 span6 span8 turns paired jogs aligned holes camera_mm hv bends steps vias back fpc u17 gaps'.split()
    if flow:fields.extend('crossings fpc_hits close_pairs min_nn median_nn overlap_mm'.split())
    print('group',*fields)
    assert len(opts.runs)==1
    dest=HOME/opts.runs[0]
    frozen=board('A245',HOME/baseline if flow else OLD,'J245L')
    assert frozen==board('D245',dest,'J245L')
    board('Reference',HOME/'phase2','Reference')
    for m in scores.values():assert m['turns']==m['fpc']+m['u17']
    old,new=scores['A245'],scores['D245']
    assert old['sha']==load(HOME/(previous if flow else 'trunk-final')/'metrics.json')['scores']['D245']['sha']
    lines,holes=copper(read(dest/'245-3.txt'))
    def edges(ls):
        return Counter((n,l,*sorted([(x,y),(u,v)]),w)for n,l,x,y,u,v,w,_ in ls if n in BUS)
    assert edges(lines)==edges(boards['D245']['tracks'])
    assert Counter(map(tuple,holes))==Counter(tuple(v[:3]) for v in boards['D245']['vias'] if v[0] in BUS)
    if opts.preview:return
    if flow:
        flow.validate(dest,old,new)
    else:
        assert new['holes']==old['holes'] and new['aligned']>old['aligned']
        assert new['jogs']==0 and new['turns']<old['turns'] and new['back']<old['back']
        assert all(new[k]>=old[k]for k in ['bus','span6','span8'])
    assert len(set(new['gaps']))==1
    silk=checks['D245']['silk']
    assert min(silk['labels_to_drill_mm'],silk['labels_to_mask_mm'])>=.1
    assert silk['overlap_drill']<=checks['A245']['silk']['overlap_drill']
    summary=dict(scores=scores,checks=checks,run=dest.name)
    (root/'metrics.json').write_text(json.dumps(summary,indent=2))
    html=(HERE/'viewer.html').read_text(encoding='utf-8-sig')
    if flow:html=flow.viewer(html)
    html=html.replace('@@LINKS',f'<a href="../{dest.name}/J245L/LQ14F-B10.eprj3">245</a>')
    for k,v in [('BOARDS',boards),('REPORT',summary)]:
        html=html.replace('@@'+k,json.dumps(v,separators=(',',':')).replace('<',r'\u003c'))
    (root/'index.html').write_text(html,encoding='utf8')
if __name__=='__main__':main()
