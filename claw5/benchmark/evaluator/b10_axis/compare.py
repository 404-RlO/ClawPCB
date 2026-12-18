"""Compare six re-opened Claw5 B10 boards on the same placement with the original K run."""
import argparse,hashlib,json,statistics,sys
from pathlib import Path
from collections import Counter
from run import BASE,HOME,HERE

SEEDS=(194,211,228,245,262,279)
def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def verify(folder,tag,f):
    meta=load(folder/(tag+'-summary.json'))
    assert meta['sha256']==sha(f)
    assert meta['gerber_sha256']==sha(folder/(tag+'-reopen.zip'))
    assert meta['parts']==125 and len(meta['locked'])==10 and meta['nets']==108
    for step in ('save','reopen'):
        c=meta['checks'][step]
        assert c['sha256']==sha(folder/(tag+'-'+step+'.json'))
        assert c['drc']['state']=='passed' and c['drc']['totalCount']==0 and c['netlist_match']
        assert all(not c[k]['hasMore'] and not c[k]['total'] for k in ('ratlines','independent'))
    cam=meta['cam']
    assert cam['nets']==108 and cam['ground_components']==1 and not any(cam[k] for k in ('missing','opens','shorts'))
    return dict(sha=meta['sha256'],drc=0,ratlines=0,cam=cam,silk=meta['silk_cam'])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',help='final run directory name under LQ14F')
    p.add_argument('--preview',action='store_true',help='Check available geometry, never write a report')
    p.add_argument('--team',action='store_true',help='Read the three ablation stages and compare against axis05')
    opts=p.parse_args()
    root=HOME/opts.output
    if not __debug__ or root.resolve().parent!=HOME.resolve():p.error('Invalid directory or disabled checks')
    sys.path[:0]=[str(root),str(HERE.parent/'b10_bus')]
    from place import P,pads,boxes,documents,table,refs,pinmap,nets,ox,oy,mm
    from lq14_quality import analyze
    from pcb_route_quality import tangent
    from parallel import parallel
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
            if key[0]=='H':assert a['direction']['hv_pct']>85
            if key[0] in 'ABC':
                assert a['direction']['hv_pct']>85
                assert sha(f)==load(folder/(tag+'-quality.json'))['board_sha256']
            elif not opts.preview:
                assert a['counts']==load(folder/(tag+'-saved-quality.json'))['counts']
                checks[key]=verify(folder,tag,f)
        tracks=[];lengths=Counter();bus=[]
        for kind in ['LINE','ARC']:
            for _,b in table(d,kind):
                x,y,u,v=[round((b[prop]-offset)*mm,5)for prop,offset in [('startX',ox),('startY',oy),('endX',ox),('endY',oy)]]
                n=b['netName'];angle=b.get('angle',0)
                tracks.append([n,b['layerId'],x,y,u,v,b['width'],angle])
                lengths[n]+=tangent((x,y),(u,v),angle)[2]
                if n in {f'D_DATA{i}'for i in range(8)} and not angle:bus.append((n,b['layerId'],x,y,u,v))
        vias=[[b['netName'],round((b['centerX']-ox)*mm,4),round((b['centerY']-oy)*mm,4),b['viaDiameter'],b['holeDiameter']]for _,b in table(d,'VIA')]
        cnt=Counter(t[0]for t in vias)
        boards[key]=dict(tracks=tracks,vias=vias,pads=padlist,boxes=bounds,steps=[[q['net'],q['layer'],*q['a'],*q['b']] for q in a['stairs']['items']])
        c=a['counts'];direc=a['direction']
        scores[key]=dict(sha=sha(f),hv=direc['hv_pct'],long=direc['long_count'],bends=c['bends'],short=c['short_between_bends'],
            steps=a['stairs']['count'],vias=c['vias'],ground=cnt['GND'],other=cnt.total()-cnt['GND'],length=c['total_mm'],
            nets_mm=dict(lengths),arcs=c['arcs'],skew=[r['skew_mil']for r in a['match_groups']],bus=parallel(bus)['parallel_pct'],
            hv_mm=round(direc['h_mm']+direc['v_mm'],4),oblique=direc['oblique_mm'],arc_mm=direc['arc_mm'])
    for seed in SEEDS:
        folders={'H':root,'O':BASE}
        if opts.team:
            child=root
            for label in 'CBAO':
                info=load(child/f'runY{seed}.json')
                assert info['seed']==seed and info['status']==0 and info['key']==str(seed)
                parent=HOME/info['parent']
                assert parent.resolve().parent==HOME.resolve()
                assert sha(parent/f'rY{seed}.txt')==sha(child/f'rC{seed}.txt')
                folders[label]=child=parent
            assert folders['O']==HOME/'axis05'
        for prefix,folder in folders.items():
            board(prefix+str(seed),folder,f'K{seed}L')
    board('Reference',HOME/'phase2','Reference')
    def mean(mode):
        return {k:round(statistics.mean(scores[mode+str(i)][k]for i in SEEDS),4) for k in
                ('hv','long','bends','short','steps','vias','ground','other','length','bus','hv_mm','oblique','arc_mm')}
    means=dict(old=mean('O'),new=mean('H'))
    if opts.team:
        means.update({letter:mean(letter) for letter in 'ABC'})
        for seed in SEEDS:
            old=scores['O'+str(seed)]
            final=scores['H'+str(seed)]
            assert final['bends']<old['bends'] and final['steps']<old['steps']
            assert final['vias']<=old['vias'] and final['bus']>old['bus']
    print(means)
    for k,m in scores.items():print(k,*[m[j] for j in ('hv','long','bends','steps','short','vias','other','length','bus')])
    if opts.preview:return
    summary=dict(scores=scores,means=means,checks=checks)
    (root/'metrics.json').write_text(json.dumps(summary,indent=2))
    view=HERE.parent/'b10_team' if opts.team else HERE
    html=(view/'viewer.html').read_text(encoding='utf-8-sig')
    for k,v in [('BOARDS',boards),('REPORT',summary)]:
        html=html.replace('@@'+k,json.dumps(v,separators=(',',':')).replace('<',r'\u003c'))
    (root/'index.html').write_text(html,encoding='utf8')
if __name__=='__main__':main()
