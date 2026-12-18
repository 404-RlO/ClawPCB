"""Compare camera-only bundle stages with verified Team04 boards and human reference."""
import argparse,json,statistics,sys
from collections import Counter
from experiment import HOME,OLD,BASE,SEEDS,HERE,sha,load
from compare import verify
from geometry import stats,background

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',help='final run directory name under LQ14F')
    p.add_argument('--preview',action='store_true',help='Check available geometry, never write a report')
    opts=p.parse_args()
    root=HOME/opts.output
    if not __debug__ or root.resolve().parent!=HOME.resolve():p.error('Invalid directory or disabled checks')
    sys.path[:0]=[str(root),str(HERE.parent/'b10_bus')]
    from place import P,pads,boxes,documents,table,refs,pinmap,nets,ox,oy,mm
    from lq14_quality import analyze
    from pcb_route_quality import tangent
    fixed=load(BASE/'poses.json')
    assert load(root/'poses.json')==fixed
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
            if key[0] in 'BC':
                assert sha(f)==load(folder/(tag+'-quality.json'))['board_sha256']
            elif not opts.preview:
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
        print(key,*(scores[key][k] for k in fields),flush=True)
        return background(tracks,vias)
    fields='bus span span5 span6 pitch turns paired jogs aligned holes camera_mm hv bends steps vias'.split()
    print('group',*fields)
    links=[]
    for seed in SEEDS:
        frozen=board('A'+str(seed),OLD,f'K{seed}L')
        for prefix,tag in zip('BCD','BCK'):
            if prefix=='D':
                if (root/f'J{seed}L').exists():
                    # Check that re-positioning designators preserves the entire route.
                    def copper(code):
                        d=documents((root/f'{code}{seed}L/pcb/PCB.epcb2').read_text(encoding='utf8'))[-1][1]
                        return {k:dict(table(d,k)) for k in ['LINE','ARC','VIA','COMPONENT']}
                    assert copper('K')==copper('J')
                    tag='J'
                links.append(f'<a href="{tag}{seed}L/LQ14F-B10.eprj3">{seed}</a>')
            actual=board(prefix+str(seed),root,f'{tag}{seed}L')
            scores[prefix+str(seed)]['project']=f'{tag}{seed}L'
            if prefix=='D' and not opts.preview:
                silk=checks[prefix+str(seed)]['silk']
                assert silk['labels_to_drill_mm']>=.1 and silk['labels_to_mask_mm']>=.1
                assert silk['overlap_drill']<=checks['A'+str(seed)]['silk']['overlap_drill']
            assert frozen==actual, (seed,prefix,'changed non-camera copper')
    board('Reference',HOME/'phase2','Reference')
    means={g:{k:round(statistics.mean(scores[g+str(seed)][k] for seed in SEEDS),4)
              for k in fields}for g in 'ABCD'}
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
