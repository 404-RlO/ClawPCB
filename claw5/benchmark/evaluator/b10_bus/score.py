"""Report all B10 bus trials, including negotiation failures."""
from pathlib import Path
import sys,json,math,hashlib,re
from collections import defaultdict,Counter
from parallel import parallel
root=Path.cwd()
sys.path.insert(0,str(root))
from place import *
from lq14_quality import analyze
from pcb_stairs import measure_steps
nets8={f'D_DATA{i}' for i in range(8)}
boards={}; results={}
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def get_board(p,key):
    rows=documents(p.read_text(encoding='utf8'))[-1][1]
    assert pinmap(rows)==nets
    assert {refs[k]:[b[u] for u in ('x','y','angle','layerId')]for k,b in table(rows,'COMPONENT')}==load(root/'poses.json')
    def coord(b,t):
        return (round((b[t+'X']-ox)*mm,5),round((b[t+'Y']-oy)*mm,5))
    lines=[];holes=[];elsewhere=defaultdict(list)
    for k in ('LINE','ARC','VIA'):
        for _,b in table(rows,k):
            n=b['netName']
            if n not in nets8:
                elsewhere[n].append((k,)+tuple(b.get(prop)for prop in ('startX','startY','endX','endY','layerId','width','angle','centerX','centerY')))
            elif k=='VIA':holes.append((n,*coord(b,'center')))
            else:
                assert k=='LINE'
                lines.append((n,b['layerId'],*coord(b,'start'),*coord(b,'end')))
    cnt=Counter()
    for n,l,x,y,u,v in lines:cnt[n]+=math.hypot(x-u,y-v)
    assert set(cnt)==nets8
    steps=measure_steps([dict(net=n,layer=l,a=(x,y),b=(u,v))for n,l,x,y,u,v in lines],[dict(net=n,at=(x,y))for n,x,y in holes])
    q=analyze(p)
    assert q['geometry']=='PASS'
    native=False
    meta=p.parents[2]/(p.parents[1].name+'-summary.json')
    if meta.exists():
        report=load(meta)
        assert sha(p)==report['sha256']
        for step in ('save','reopen'):
            check=report['checks'][step]
            assert check['drc']['state']=='passed' and check['drc']['totalCount']==0 and check['netlist_match']
            assert all(not check[t]['total'] and not check[t]['hasMore'] for t in ('ratlines','independent'))
        cam=report['cam']
        assert not any(cam[t]for t in ('opens','shorts','missing')) and cam['nets']==108 and cam['ground_components']==1
        native='silk_cam' in report
    results[key]=dict(**parallel(lines),length=round(sum(cnt.values()),3),holes=len(holes),steps=steps['count'],
                      whole_vias=q['counts']['vias'],whole_mm=q['counts']['total_mm'],native=native,sha256=sha(p))
    boards[key]=dict(lines=lines,vias=holes)
    return elsewhere
for seed in ('228','211','245'):
    original=get_board(root.parent/'phase3'/('K'+seed+'L')/'pcb/PCB.epcb2','A'+seed)
    for tag in ('Y'+seed,'K'+seed):
        last=Path(f'log{tag}.txt').read_text().splitlines()[-1]
        if load(Path('run'+tag+'.json'))['status']:
            results[tag]=dict(failed=last)
            continue
        other=get_board(root/(tag+'L')/'pcb/PCB.epcb2',tag)
        results[tag]['other_changes']=[k for k in original if original[k]!=other[k]]
        results[tag]['search']=last
for tag in ('K228','K211','K245'):
    value=re.search(r'center (\d+), y (\d+)\.\.(\d+)',Path('log'+tag+'.txt').read_text())
    x,lo,hi=map(int,value.groups())
    results[tag]['channel']=[x/10+.025,lo/10,hi/10]
for key,a in results.items():print(key,{k:a[k] for k in ('parallel_pct','covered_mm','length','holes','steps','native','failed') if k in a})
Path('results.json').write_text(json.dumps(results,indent=2))
Path('tracks.json').write_text(json.dumps(boards))

html=(Path(__file__).parent/'view.html').read_text(encoding='utf-8-sig')
for src,key in [(boards,'DATA'),(results,'RESULTS')]:
    html=html.replace('@@'+key,json.dumps(src,separators=(',',':')).replace('<',r'\u003c'))
Path('index.html').write_text(html,encoding='utf8')
