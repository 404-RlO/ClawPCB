"""Convert the active routing grid to a coarse capacity map and optional local guidance."""
import argparse
from pathlib import Path
import sys
import json
import numpy as np
from scipy.ndimage import distance_transform_cdt
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'scripts'))
from pcb_channels import plan,bundle_plan


def build(grid,reference,widths,pitch=20,shape=(601,1001),*,joint=False):
    h,w=((n+pitch-1)//pitch for n in shape)
    groups={}
    ports={}
    blocked=np.zeros((h,w),float)
    for line in grid:
        kind,index,*params=line.split()
        if kind!='P':continue
        ident=int(index)
        name,x,y,dx,dy,thru,active,part=params
        i,j=int(float(x)*10+.505)//pitch,int(float(y)*10+.505)//pitch
        if not (0<=i<w and 0<=j<h):raise ValueError('pad outside capacity grid')
        blocked[j,i]+=(float(dx)+.4)*(float(dy)+.4)*(2 if int(thru) else 1)
        if active=='1' and name!=reference and widths[name]<32:
            groups.setdefault(ident,[]).append((i,j))
            ports.setdefault(ident,[]).append((part,(int(float(x)*10+.505),int(float(y)*10+.505)),name))
    capacity=np.maximum(.5, (pitch/10-blocked/(2*pitch/10))/.42)
    result=plan(groups,capacity.tolist())
    field=np.zeros((max(groups,default=0)+1,h,w),np.uint8)
    for n,paths in result['paths'].items():
        if not paths:continue
        mask=np.ones((h,w),bool)
        for path in paths:
            for x,y in path:mask[y,x]=False
        field[n]=np.clip(distance_transform_cdt(mask,metric='chessboard'),0,3)
    result.update(shape=list(field.shape),pitch=pitch,capacity=capacity.round(4).tolist())
    if joint:
        # Match the coarse router's protected classes. Only equal-width two-pin
        # signals eligible for refinement can take part in a shared trunk.
        links={n:(p[0][0],p[0][1],p[1][0],p[1][1]) for n,p in ports.items()
               if len(p)==2 and not p[0][2].startswith(('CIN_','COUT_')) and widths[p[0][2]]==min(widths.values())}
        step=max(6,int(np.ceil((min(widths.values())*.0254+.2)*10)))
        result['joint']=bundle_plan(links,result['paths'],capacity.tolist(),pitch,step)
        result['joint']['names']={n:ports[n][0][2] for n in links}
    return result,field


def inject(src,report,*,initial=False):
    count,h,w=report['shape']
    pitch=report['pitch']
    def patch(old,new):
        nonlocal src
        if src.count(old)!=1:raise ValueError('incompatible local router')
        src=src.replace(old,new)
    if initial:
        if 'joint' not in report:raise ValueError('missing bundle plan')
        patch('void route(int n){','void route(int n){\n strength=turn<=6?2:turn<=22?1:0;')
    else:
        patch('static int price,cap,via_cost;',f'''static int price,cap,via_cost;
    static unsigned char lane[{count}][{h}][{w}];
    _Static_assert((W+{pitch}-1)/{pitch}=={w} && (H+{pitch}-1)/{pitch}=={h},"channel shape");''')
        patch('fclose(field);','''fclose(field);
     FILE *lanes=fopen("channels.bin","rb");
     if(!lanes||fread(lane,1,sizeof lane,lanes)!=sizeof lane||fgetc(lanes)!=EOF)return 14;
     fclose(lanes);''')
        patch('int v=g+10+(k%2)*4+extra+fee+plane;',f'''int v=g+10+(k%2)*4+extra+fee+plane;
        /* Soft corridor only. Leave the last two sweeps free to escape it. */
        if(turn<=4 && n<{count})v+=lane[n][q%A/W/{pitch}][q%W/{pitch}];''')
    if 'joint' in report:
        definitions=[]
        for band in report['joint']['bundles']:
            lanes=band['lanes']
            for j,item in enumerate(lanes):
                following=lanes[j+1]['id'] if j+1<len(lanes) else 0
                defs=','.join(map(str,(band['axis'],band['start'],band['end'],item['position'],following)))
                definitions.append(f"[{item['id']}]={{"+defs+'}')
        table=','.join(definitions) or '{0}'
        patch('static int price,cap,via_cost;',f'''static int price,cap,via_cost,strength;
static const int bundle_pitch={report['joint']['spacing']};
static const struct {{int axis,lo,hi,position,next;}} guide[MAX]={{{table}}};''')
        patch('    if(n==reference && q>=A)', '''    if(strength && guide[n].hi){
     int pos=guide[n].axis?q%A/W:q%W;
     if(pos>=guide[n].lo && pos<=guide[n].hi){
      int side=guide[n].axis?q%W:q%A/W;
      int miss=abs(side-guide[n].position);
      v+=strength*((abs(off[k])!=(guide[n].axis?W:1))*3+
                   (miss>4*bundle_pitch?4:miss/bundle_pitch));
     }
    }
    if(n==reference && q>=A)''')
        if initial:return src
        patch('  weight=turn%2?12:15;', '  strength=turn<=4?1:0;\n  weight=turn%2?12:15;')
        patch('void route(int n){','''static unsigned char ribbon[N];
static void neighbours(int n);
void route(int n){
 if(guide[n].hi)neighbours(n);''')
        patch('    if(strength && guide[n].hi){','''    if(guide[n].hi && ribbon[q] && abs(off[k])==(guide[n].axis?W:1))
       v-=ribbon[q];
    else if(strength && guide[n].hi){''')
        patch('   if(z->size && extra<=0', '''   int delta=guide[n].hi ? support(n,z)-support(n,&old):0;
   if(z->size && delta>=0 && extra<=0''')
        header=Path(__file__).with_name('bundle.h').read_text(encoding='utf8')
        patch('int main(int argc,char** argv){',header+'\nint main(int argc,char** argv){')
    return src


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch',type=Path,help='inspect a batch with channel guidance')
    args=p.parse_args()
    r=json.loads((args.batch/'channels.json').read_text(encoding='utf8'))
    if (args.batch/'channels.bin').stat().st_size!=int(np.prod(r['shape'])):p.error('channel size')
    print({key:r[key] for key in ('branches','overfull','peak','shape')})

