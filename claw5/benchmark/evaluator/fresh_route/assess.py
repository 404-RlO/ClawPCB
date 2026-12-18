"""Measure ground access and apply the shared route acceptance checks."""
import argparse,json,re
from validate import HOME,PCB,load,save,sha,check,check_initial,features
from ground_cam import topology
from access import terminals
from pcb_transfer import compare,receipts
from pcb_plane import distances
import zipfile

def assess(f,copper=None):
    rows=check_initial(f)
    modes=('normal','fine','no_shells')
    if all((f/('access-'+m+'.json')).is_file() for m in modes):
        return receipts(f)
    info,plane,_=copper if copper is not None else topology(f)
    check(info['gerber']==sha(f/'gerber.zip'),'stale measured export')
    via,_=features(rows)
    ground=[(x,y) for _,n,x,y in via if n=='GND']
    for key,step,shells in [('normal',.05,True),('no_shells',.05,False),('fine',.025,True)]:
        path=f/('access-'+key+'.json')
        if path.exists():continue
        smd,plated=terminals(shells, rows=rows)
        report=distances(plane[0][0],plane[1][0],smd,ground+plated,(0,0,100,60),step)
        report.update(board=sha(f/'project'/PCB),gerber=info['gerber'],shells=shells)
        print(f.name,key,report['p90'],report['worst'],len(report['nonmain']),flush=True)
        with path.open('x',encoding='utf8') as dest:json.dump(report,dest)
    return receipts(f)


def package(f):
    dst=f.parent/('B10-'+f.parent.name+'-'+f.name+'.zip')
    files=[next((f/'project').glob('*.eprj3')),f/'project'/PCB]
    if not dst.exists():
        with zipfile.ZipFile(dst,'x',compression=zipfile.ZIP_DEFLATED)as z:
            for file in files:z.write(file,file.relative_to(f/'project'))
    with zipfile.ZipFile(dst) as z:
        check(len(z.namelist())==2 and all(z.read(file.relative_to(f/'project').as_posix())==file.read_bytes() for file in files),'archive')
    print(dst,sha(dst))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('tag')
    args=p.parse_args()
    check(all(re.fullmatch('[A-Za-z0-9_-]+',n)for n in [args.batch,args.tag]),'paths')
    root=HOME/args.batch
    f=root/args.tag
    assess(f)
    if f.name=='Initial':
        package(f)
    else:
        base=root/'Initial'
        check(load(f/'policy.json')['parent']==sha(base/'project'/PCB),'lineage')
        result=compare(base,f)
        print(result,flush=True)
        save(f/'acceptance.json',result)
        check(result['eligible'],'candidate rejected')
        package(f)
