"""Refresh designator locations if moved vias interfere with labels. Preserve all copper."""
import argparse,sys,subprocess,json,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from b10_bundle.experiment import HOME,SEEDS,load

def relabel(root,seed):
    from base import src,documents,refs,mm,ox,oy
    old,new=f'K{seed}L',f'J{seed}L'
    if (root/new).exists():raise FileExistsError(new)
    text=(root/(old+'-initial.epcb2')).read_text(encoding='utf8')
    rows=documents(text)[-1][1]
    # Only the via centres are used by labels.py. Snap to its 0.1 mm grid.
    with (root/f'rJ{seed}.txt').open('x')as f:
        for h,b in rows:
            if h['type']=='VIA':
                x=round((b['centerX']-ox)*mm*10-.25)
                y=round((b['centerY']-oy)*mm*10)
                print(b['netName'],f'{x},{y},1 {x},{y},2',file=f)
    def run(*args):subprocess.run([sys.executable,'-B',*args],cwd=root,check=True)
    run('labels.py','J'+str(seed),new)
    poses=load(root/(new+'-optimized.json'))
    for h,b in rows:
        if h['type']=='ATTR':
            x,y,a=poses[refs[b['parentId']]]
            b.update(x=round(ox+x/mm,5),y=round(oy+y/mm,5),angle=a)
    prefix=text[:text.rindex('{"type":"DOCHEAD"')]
    dump=lambda x:json.dumps(x,separators=(',',':'),ensure_ascii=False)
    body=prefix+text[len(prefix):].splitlines()[0]+'\n'+'|\n'.join(dump(h)+'||'+dump(b)for h,b in rows)
    shutil.copytree(src,root/new)
    (root/new/'pcb/PCB.epcb2').write_text(body,encoding='utf8',newline='\n')
    run('make.py',new)
    run('native_run.py',new)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output')
    p.add_argument('seeds',type=int,nargs='+',choices=SEEDS)
    opt=p.parse_args()
    root=HOME/opt.output
    if not __debug__ or root.resolve().parent!=HOME.resolve():p.error('bad parameters')
    sys.path.insert(0,str(root))
    for seed in opt.seeds:relabel(root,seed)

