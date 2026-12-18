"""Paired B10 directional and multi-net trials on the saved axis05 grid."""
from pathlib import Path
import sys, argparse, os, re, json, subprocess
from concurrent.futures import ThreadPoolExecutor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'b10_axis'))
from run import HOME, BASE, ZIG, setup, edit
from finish import prepare
from refine import local_source, trial

def fragment(name):
    return (HERE/name).read_text(encoding='utf-8-sig')+'\n'

def router(team):
    s=local_source()
    s=edit(s,' C[p].dist=g;C[p].stamp=tag;C[p].prev=prev;','')
    s=edit(s,'void route(int n){',fragment('heading.inc')+'void route(int n){')
    s=s[:s.index('  len=0;tag++;')]+'''  end=walk(n,start,z->pads[pick].t,goal);
  if(end==-1){z->size=0;return;}
  if(z->size>=41999)exit(6);z->path[z->size++]=-1;
  while(end!=-1){
   int p=end/9,q=labels[end].from;
   if(z->size>=42000)exit(6);
   attach(p);z->path[z->size++]=p;
   if(q!=-1&&abs(p-q/9)==A){
    int a=p%A;for(int k=0;k<cnt[2];k++){int r=a+ix[2][k];if((unsigned)r<A)V[r].own=gen;}
   }
   end=q;
  }
'''+s[s.index('  if(z->pads[pick].t){attach(start);'):]
    s=edit(s,'int main(int argc',fragment('round.inc')+(fragment('team.inc') if team else '')+'int main(int argc')
    s=s[:s.index(' /* With the rest')]+(' coordinate();\n' if team else ' angle_passes(4);\n')+' {\n'+s[s.index('   int conflicts=0'):]
    if team in ('branches','windows'):
        s=edit(s,'int main(int argc',fragment('branches.inc')+'int main(int argc')
        s=edit(s,' coordinate();',' branches();')
        s=edit(s,'if(a->occ||','if((C[q].hist==gen&&C[q].tree!=gen)||a->occ||')
        s=edit(s,'offer(back(p),8','if(C[back(p)].hist==gen&&C[back(p)].tree!=gen)continue;offer(back(p),8')
    if team=='windows':
        s=edit(s,'int main(int argc',fragment('windows.inc')+'int main(int argc')
        s=edit(s,' branches();',' coordinate();windows();')
        s=edit(s,'turn=1;turn<=5','turn=6;turn<=12')
        s=edit(s,'via_cost=round%2?195:360','via_cost=round%2?110:225')
        s=edit(s,'limit=105000;angle_fee=round%2?95:125','limit=125000;angle_fee=round%2?72:112')
        s=edit(s,'a.bends<=base.bends','a.bends<=base.bends+1')
        s=edit(s,'<8*(a.cover','<12*(a.cover')
        s=edit(s,'jog_fee=205;boost=0;', 'jog_fee=205;boost=!strncmp(z->name,"D_DATA",6)?7:0;')
    return s

def validate_candidate(previous,candidate):
    if candidate['geometry']!='PASS' or not (85 < candidate['direction']['hv_pct'] <= 100):
        raise ValueError('Geometry or HV threshold failed')
    if candidate['counts']['vias']>previous['counts']['vias']:
        raise ValueError('Added vias')
    if (candidate['counts']['bends']>=previous['counts']['bends'] or
            candidate['stairs']['count']>=previous['stairs']['count']):
        raise ValueError('No paired improvement in bends and steps')

def validate_grid(parent,dest,seed):
    info=json.loads((parent/f'runY{seed}.json').read_text())
    if info['seed']!=seed or info['status']!=0:
        raise ValueError('Invalid input run')
    for key in ('grid.txt','grid9.txt','pos9.json','poses.json','width.txt','ink-mask.bin'):
        if (parent/key).read_bytes()!=(dest/key).read_bytes():
            raise ValueError('Different grid input: '+key)

def run(parent,dest,seeds,team,native=False):
    setup(dest)
    for seed in seeds:validate_grid(parent,dest,seed)
    prepare(dest)
    (dest/'expand.py').write_text((BASE/'long.py').read_text(encoding='utf8').split('def compile_router')[0],encoding='utf8')
    (dest/'local.c').write_text(router(team),encoding='utf8')
    subprocess.run([ZIG,'cc','-O3','local.c','-o','local.exe'],cwd=dest,check=True)
    os.chdir(dest)
    with ThreadPoolExecutor(3)as pool:
        tasks=[pool.submit(trial,parent,dest,str(key)) for key in seeds]
        for job in tasks:job.result()
    for seed in seeds:
        a=json.loads((dest/f'K{seed}L-quality.json').read_text())
        previous=json.loads((HOME/'axis05'/f'K{seed}L-quality.json').read_text())
        validate_candidate(previous,a)
    if native:
        subprocess.run([sys.executable,'-B','native_run.py',*[f'K{k}L' for k in seeds]],cwd=dest,check=True)

def plan(name,team_from=None,branches_from=None,windows_from=None,pipeline=False):
    """Return a list of (parent, destination, mode). Never overwrite past stages."""
    if not all(re.fullmatch('[A-Za-z0-9_-]+',v) for v in
               (name,team_from or 'x',branches_from or 'x',windows_from or 'x')):
        raise ValueError('Expected a simple result folder name')
    if pipeline:
        folders=['axis05',name+'-a',name+'-b',name+'-c',name]
        return list(zip(folders,folders[1:],[False,True,'branches','windows']))
    mode='branches' if branches_from else 'windows' if windows_from else bool(team_from)
    return [(team_from or branches_from or windows_from or 'axis05',name,mode)]

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output')
    g=p.add_mutually_exclusive_group()
    g.add_argument('--pipeline',action='store_true',help='Run all four stages from axis05')
    g.add_argument('--team-from')
    g.add_argument('--branches-from')
    g.add_argument('--windows-from')
    p.add_argument('--seeds',type=int,nargs='+',default=[228,262,245,211,279,194])
    p.add_argument('--native',action='store_true',help='Reopen final boards and inspect CAM')
    a=p.parse_args()
    if not __debug__ or len(set(a.seeds))!=len(a.seeds) or not all(n>0 for n in a.seeds):
        p.error('Keep assertions enabled and use distinct positive seeds')
    stages=plan(a.output,a.team_from,a.branches_from,a.windows_from,a.pipeline)
    for _,dest,_ in stages:
        if (HOME/dest).exists():p.error('Previous result exists: '+dest)
    for parent,dest,mode in stages:
        run(HOME/parent,HOME/dest,a.seeds,mode,a.native and dest==a.output)
