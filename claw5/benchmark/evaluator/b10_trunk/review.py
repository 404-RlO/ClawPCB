"""Compare camera-only bundle stages with verified Bundle04 boards and human reference."""
import argparse,json,statistics,sys
from collections import Counter
from optimize import HOME,SEEDS,HERE,sha,load,BASELINE
from experiment import BASE
from select_team import read
from geometry import bundle_span,BUS
from compare import verify
from geometry import stats,background

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',help='final run directory name under LQ14F')
    p.add_argument('--preview',action='store_true',help='Check available geometry, never write a report')
    p.add_argument('--runs',nargs='+',default=['trunk04','trunk05'])
    opts=p.parse_args()
    root=HOME/opts.output
    if not __debug__ or root.resolve().parent!=HOME.resolve():p.error('Invalid directory or disabled checks')
    if any((HOME/d).resolve().parent!=HOME.resolve() for d in opts.runs):p.error('invalid run')
    if not opts.preview:root.mkdir(exist_ok=True)
    sys.path[:0]=[str(root),str(HERE.parent/'b10_bus')]
    sys.path.insert(0,str(BASELINE))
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
        print(key,*(scores[key][k] for k in fields),flush=True)
        return background(tracks,vias)
    fields='bus span span5 span6 span8 pitch turns paired jogs aligned holes camera_mm hv bends steps vias'.split()
    print('group',*fields)
    links=[]
    for seed in SEEDS:
        old_tag=load(BASELINE/'metrics.json')['scores'][f'D{seed}']['project']
        frozen=board(f'A{seed}',BASELINE,old_tag)
        tag=f'J{seed}L'
        dest=next(HOME/d for d in reversed(opts.runs) if (HOME/d/tag).is_dir())
        actual=board(f'D{seed}',dest,tag)
        assert frozen==actual,(seed,'non-camera copper changed')
        selection=load(dest/'selection.json')[str(seed)]
        grid=dest/f'{seed}-3.txt'
        assert sha(grid)==selection['sha']==sha(HOME/selection['chosen'])
        metrics=read(grid)[0]
        new=scores[f'D{seed}']
        for field in metrics:
            assert abs(metrics[field]-new[field])<.011,(field,metrics[field],new[field])
        assert new['holes']<=scores[f'A{seed}']['holes']
        if not opts.preview:
            silk=checks[f'D{seed}']['silk']
            assert min(silk['labels_to_drill_mm'],silk['labels_to_mask_mm'])>=.1
            assert silk['overlap_drill']<=checks[f'A{seed}']['silk']['overlap_drill']
        new['project']=dest.name+'/'+tag
        new['grid_source']=selection['chosen']
        links.append(f'<a href="../{dest.name}/{tag}/LQ14F-B10.eprj3">{seed}</a>')
    board('Reference',HOME/'phase2','Reference')
    means={g:{k:round(statistics.mean(scores[g+str(seed)][k] for seed in SEEDS),4)
              for k in fields}for g in 'AD'}
    for g in means:print(g,*means[g].values())
    if opts.preview:return
    summary=dict(scores=scores,means=means,checks=checks)
    (root/'metrics.json').write_text(json.dumps(summary,indent=2))
    view=HERE
    html=(view/'viewer.html').read_text(encoding='utf-8-sig')
    html=html.replace('@@LINKS','  '.join(links))
    for k,v in [('BOARDS',boards),('REPORT',summary)]:
        html=html.replace('@@'+k,json.dumps(v,separators=(',',':')).replace('<',r'\u003c'))
    (root/'index.html').write_text(html,encoding='utf8')
if __name__=='__main__':main()
