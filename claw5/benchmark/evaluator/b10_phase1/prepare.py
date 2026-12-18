from pathlib import Path
import math,json,hashlib
base=Path('../claw5-02/inkrouter.c')
src=base.read_text(encoding='utf-8-sig')
src=src.replace('int main(int argc,char** argv){\n if(argc!=5)return 2;',"""int main(int argc,char** argv){
 if(argc!=6 || argv[5][0]<'A' || argv[5][0]>'C' || argv[5][1])return 2;
 policy=argv[5][0]-'A';""").replace(
 'int v=g+10+(k%2)*4+', '''int run=di&&!change?C[p].run+1:1;
    int v=g+10+(k%2)*4+direction_extra(policy,p>=A,k,run)+''').replace(
 'c->run=di&&!change?C[p].run+1:1;', 'c->run=run;')
assert 'direction_extra' in src and 'policy=argv' in src
Path('route.c').write_text('#include "../../../../benchmark/evaluator/b10_direction.h"\n'+src,encoding='utf8')
# In every arm reserve the space of H's nominal pair arcs in addition to the original pre-route.
grid=Path('grid9.txt').read_text()
ids={l.split()[2]:int(l.split()[1])for l in grid.splitlines()if l.startswith('P ')}
for name,r in [('USB_DP1',3.24),('USB_DN1',3.74)]:
 q=[(38.51+r*math.sin(t*math.pi/180),41.51+r*math.cos(t*math.pi/180)) for t in range(91)]
 for (a,b),(c,d) in zip(q,q[1:]):
  grid+=f'L {ids[name]} {a} {b} {c} {d}\n'
Path('grid.txt').write_text(grid)

