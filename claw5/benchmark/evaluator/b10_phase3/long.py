"""Local reroute of congested layer changes, starting with a known connected C board."""
from pathlib import Path
from itertools import pairwise
import subprocess,sys,json,math,hashlib
W,H=1001,601
def convert(seed):
 f=Path(f'rC{seed}.txt')
 assert '0 nets 0 conflicts' in Path(f'logC{seed}.txt').read_text().splitlines()[-1]
 assert json.loads(Path(f'runC{seed}.json').read_text())['status']==0
 names={x.split()[2]:int(x.split()[1]) for x in Path('grid9.txt').read_text().splitlines() if x.startswith('P ')}
 def pos(x,y,l):
  assert 0<x<W-1 and 0<y<H-1 and l in (1,2)
  return x+y*W+(l-1)*W*H
 with open(f'warm{seed}.txt','w')as out:
  for line in f.read_text().splitlines():
   if not line.strip():continue
   name,*q=line.split()
   pts=[tuple(map(int,v.split(',')))for v in q]
   vals=[pos(*pts[0])]
   for (x,y,l),(u,v,k) in pairwise(pts):
    if k!=l:
     assert x==u and y==v
     vals.append(pos(u,v,k))
     continue
    dx,dy=u-x,v-y
    r=max(abs(dx),abs(dy))
    assert r and abs(dx) in (0,r) and abs(dy) in (0,r)
    vals.extend(pos(x+i*(dx//r),y+i*(dy//r),l)for i in range(1,r+1))
   print(names[name],len(vals),*vals,file=out)
def compile_router():
 s=Path('phase2.c').read_text()
 # A blocked trial must leave its saved net in place.
 s=s.replace('if(end==-1){fprintf', 'if(end==-1){z->size=0;return;}if(end==-1){fprintf')
 s=s[:s.index('if(end==-1){fprintf')]+s[s.index('  if(z->size>=41999)'):]
 s=s.replace('if(pt->hard&&pt->hard!=n)continue;', 'if(pt->occ || (pt->hard&&pt->hard!=n))continue;')
 s=s.replace('if(!b->hard&&b->own!=gen)', 'if(!b->hard&&!b->occ&&b->own!=gen)')
 s=s.replace('z->high?8500:970','z->high?8500:2400')
 s=s.replace('int main(int argc',r'''
static Net old;
static int holes(Net* z){
 int h=0;
 for(int i=1;i<z->size;i++)if(z->path[i]>=0 && z->path[i-1]>=0 && abs(z->path[i]-z->path[i-1])==A)h++;
 return h;
}
static int stats(Net* z,int* bends){
 int d=0,last=0; *bends=0;
 for(int i=1;i<z->size;i++){
  int p=z->path[i],q=z->path[i-1];
  if(p<0||q<0||abs(p-q)==A){last=0;continue;}
  int off=p-q;
  d+=abs(off)==1||abs(off)==W?10:14;
  if(last && off!=last)(*bends)++;
  last=off;
 }
 return d;
}
int main(int argc''')
 s=s.replace('if(argc!=6','if(argc!=7')
 start=s.index(' for(turn=1;turn<=160;turn++)')
 end=s.index('  int conflicts=0',start)
 s=s[:start]+r'''
 FILE *warm=fopen(argv[6],"r");
 if(!warm)return 8;
 int idx,num;
 while(fscanf(warm,"%d%d",&idx,&num)==2){
  if(idx<1||idx>nn||num<1||num>=42000)return 9;
  Net *z=&T[idx];
  if(z->size+num+1>=42000)return 10;
  z->path[z->size++]=-1;
  for(int j=0;j<num;j++){
   int p;
   if(fscanf(warm,"%d",&p)!=1||p<0||p>=N)return 11;
   z->path[z->size++]=p;
  }
 }
 fclose(warm);
 for(int i=0;i<tot;i++){
  Net*z=&T[ord[i]];
  if(!z->size)return 12;
  stamp(z,1);
 }
 for(turn=1;turn<=20;turn++){
  for(int i=tot-1;i>0;i--){int j=rand()%(i+1),k=ord[j];ord[j]=ord[i];ord[i]=k;}
  for(int i=0;i<tot;i++){
   int n=ord[i];Net *z=&T[n];int h=holes(z);
   if(h==0||z->high||!strncmp(z->name,"USB_D",5)||!strncmp(z->name,"OC",2))continue;
   old=*z;stamp(z,-1);
   route(n);
   int b1,b2;
   int d1=stats(&old,&b1),d2=stats(z,&b2);
   if(z->size && holes(z)<h && d2<=d1+500 && b2<=b1+4){
     printf("round %d %s vias %d -> %d, length %.2f -> %.2f\n",turn,z->name,h,holes(z),d1*.01,d2*.01);
   }else *z=old;
   stamp(z,1);
  }
 }
 {
 '''+s[end:]
 Path('long.c').write_text(s,encoding='utf8')
 subprocess.run([sys.argv[1],'cc','-O3','long.c','-o','long.exe'],check=True)
if __name__=='__main__':
 if not Path('long.exe').exists():compile_router()
 for seed in map(int,sys.argv[2:]):
  convert(seed)
  args=['.\\long.exe','grid.txt',f'rY{seed}.txt',str(seed),'width.txt','C',f'warm{seed}.txt']
  with open(f'logY{seed}.txt','x') as out:r=subprocess.run(args,stdout=out,stderr=subprocess.STDOUT)
  Path(f'runY{seed}.json').write_text(json.dumps(dict(status=r.returncode,args=args)))
  print(seed,r.returncode,flush=True)

