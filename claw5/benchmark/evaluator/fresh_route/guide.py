"""Geometry-derived two-layer routing costs. The field is not a connectivity proof."""
import numpy as np
from scipy.ndimage import distance_transform_edt


def pressure(shape, step, pads, radius=5.0):
    """Falloff from reference pads. Distances and pad coordinates are in mm."""
    if not pads or radius<=0 or step<=0:
        raise ValueError("missing reference pads or invalid grid")
    sites=np.ones(shape,dtype=bool)
    for x,y in pads:
        i,j=round(y/step),round(x/step)
        if not (0<=i<shape[0] and 0<=j<shape[1]):
            raise ValueError("reference outside routing grid")
        sites[i,j]=False
    d=distance_transform_edt(sites)*step
    return np.clip(np.ceil(4*(1-d/radius)),0,4).astype('uint8')


def guided(code,ref):
    """Inject the same risk and jog penalties into negotiation and local search."""
    def patch(old,new):
        nonlocal code
        if code.count(old)!=1: raise ValueError(old)
        code=code.replace(old,new)
    patch('static int price,cap,via_cost;',f'''static int price,cap,via_cost;
static unsigned char risk[A];
static const int reference={int(ref)};''')
    patch('fclose(silk);','''fclose(silk);
 FILE *field=fopen("risk.bin","rb");
 if(!field||fread(risk,1,A,field)!=A||fgetc(field)!=EOF)return 13;
 fclose(field);''')
    patch('int v=g+10+(k%2)*4+extra+fee;', '''/* Do not occupy the opposite-side plane beneath reference terminals. */
    int plane=(q>=A && n!=reference)?(risk[q-A]+2)/3:0;
    if(change){
     if((k&1)||!prior||prior==off[k])fee+=8;
     if(prior==off[k] && C[p].run<=10)fee+=18;
    }
    int v=g+10+(k%2)*4+extra+fee+plane;''')
    patch('z->high?8500:via_cost','z->high?8500:(n==reference?820:via_cost+35*risk[a]+150)')
    # Keep a physical tree even when the real pour fragments. Prefer a
    # continuous bottom reference, and charge for crossing its projected gaps.
    patch("int v=g+10+(k%2)*4+extra+fee+plane;", """int v=g+10+(k%2)*4+extra+fee+plane;
    if(n==reference && q>=A)v=g+8+(k%2)*4+extra+fee;""")
    patch('run<=cap?7:price','run<=cap?7:price+38')
    if 'static Net old;' in code:
        patch('if(z->high||widths', 'if(n==reference||z->high||widths')
    else:
        patch('int hist,dist,prev,tree,stamp,dir,run;', 'int hist,dist,prev,tree,stamp,dir,run,closed;')
        patch('if(C[p].dist!=g)continue;', 'if(C[p].dist!=g||C[p].closed==tag)continue;C[p].closed=tag;')
        patch('if(pt->hard', 'if(c->closed==tag)continue; if(pt->hard')
        patch('if(!b->hard', 'if(C[q].closed!=tag&&!b->hard')
    if "static Net old;" not in code:
        # Recompute the largest traversable region each time the reference is
        # ripped up. Use a soft fee: blocked escapes still need a connected path.
        patch("void route(int n){", """
static int zone[A],fifo[A],largest;
static void flood(void){
 int serial=0,maximum=0;
 largest=0;
 Space *bottom=area[T[reference].cls]+A;
 for(int i=0;i<A;i++)zone[i]=(bottom[i].occ ||
        (bottom[i].hard && bottom[i].hard!=reference))?-1:0;
 for(int i=0;i<A;i++){
  if(zone[i])continue;
  int count=1;
  fifo[0]=i; zone[i]=++serial;
  for(int j=0;j<count;j++){
   int p=fifo[j];
   for(int k=0;k<8;k+=2){
    int q=p+off[k];
    if((unsigned)q>=A || zone[q] || abs(q%W-p%W)>1)continue;
    zone[q]=serial;fifo[count++]=q;
   }
  }
  if(count>maximum){maximum=count;largest=serial;}
 }
}
void route(int n){
 if(n==reference)flood();""")
        patch("n==reference?820:", "n==reference?(zone[a]==largest?760:1450):")
        patch("if(turn==1||z->bad||turn%65==0)", "if(turn==1||z->bad||turn%65==0||(turn==12 && n==reference))")
    return code
