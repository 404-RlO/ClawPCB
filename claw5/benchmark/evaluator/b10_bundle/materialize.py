"""Replace only the eight camera nets in Team04, preflight all three stages."""
import sys,json,shutil,hashlib,argparse,subprocess,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from b10_bundle.experiment import HOME,OLD,BUS,SEEDS

def build(dest,seed,stage,coord=int):
    from base import documents,src,ox,oy,mm
    tag=f'{" BCK"[stage]}{seed}L'
    text=(OLD/f'K{seed}L-initial.epcb2').read_text(encoding='utf8')
    rows=documents(text)[-1][1]
    template={}
    kept=[]
    for h,b in rows:
        if h['type'] in ('LINE','VIA','ARC') and b['netName'] in BUS:
            assert h['type']!='ARC'
            template[h['type']]=b
        else:
            kept.append((h,b))
    new=[]
    def add(kind,net,**fields):
        idx=10000+len(new)
        key=hashlib.sha256(f'{tag}-{idx}'.encode()).hexdigest()[:16]
        new.append((dict(type=kind,ticket=idx,id=key),dict(template[kind],netName=net,zIndex=idx,**fields)))
    X=lambda x:round(ox+(x/10+.025)/mm,5)
    Y=lambda y:round(oy+y/10/mm,5)
    seen=set()
    for row in (dest/f'{seed}-{stage}.txt').read_text().splitlines():
        net,*points=row.split()
        assert net in BUS and net not in seen
        seen.add(net)
        pts=[(coord(x),coord(y),int(l)) for x,y,l in (p.split(',') for p in points)]
        for (x,y,l),(u,v,k) in zip(pts,pts[1:]):
            assert {l,k}<={1,2}
            if l!=k:
                assert (x,y)==(u,v)
                add('VIA',net,centerX=X(x),centerY=Y(y))
            else:
                assert (x,y)!=(u,v)
                add('LINE',net,layerId=l,startX=X(x),startY=Y(y),endX=X(u),endY=Y(v),width=8)
    assert seen==BUS
    i=next(i for i,(h,b)in enumerate(kept)if h['type']=='POUR')
    kept[i:i]=new
    prefix=text[:text.rindex('{"type":"DOCHEAD"')]
    dump=lambda x:json.dumps(x,separators=(',',':'),ensure_ascii=False)
    body=prefix+text[len(prefix):].splitlines()[0]+'\n'+'|\n'.join(dump(h)+'||'+dump(b)for h,b in kept)
    shutil.copytree(src,dest/tag)
    (dest/tag/'pcb/PCB.epcb2').write_text(body,encoding='utf8',newline='\n')
    return tag

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output')
    p.add_argument('--seeds',type=int,nargs='+',default=SEEDS,choices=SEEDS)
    args=p.parse_args()
    if not __debug__ or not re.fullmatch('[A-Za-z0-9_-]+',args.output):p.error('bad parameters')
    dest=HOME/args.output
    sys.path.insert(0,str(dest))
    tags=[build(dest,s,i) for i in (3,2,1) for s in args.seeds]
    subprocess.run([sys.executable,'-B','make.py',*tags],cwd=dest,check=True)

