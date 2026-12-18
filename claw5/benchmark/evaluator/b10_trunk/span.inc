/* Measure common straight intervals on the longest bottom trunk of each
   data line. This fast routing estimate is independent of the board audit. */
typedef struct {int x,l,h,id;} Rail;
static int span[9],two4,even,order[8],extent[8];
static void measure_group(void){
 Rail v[8];int m=0;
 memset(extent,0,sizeof extent);
 for(int i=0;i<8;i++){
  Rail r={0};
  for(int j=0;j<ns;j++){
   Segment t=segs[j];if(t.n!=i||!t.dir||!t.layer)continue;
   if(t.h-t.l>r.h-r.l)r=(Rail){t.c,t.l,t.h,i};
  }
  if(!r.x)continue;
  extent[i]=r.h-r.l;
  int k=m++;while(k&&v[k-1].x>r.x){v[k]=v[k-1];k--;}v[k]=r;
 }
 memset(span,0,sizeof span);even=two4=0;
 int groups[8]={0};
 for(int i=0;i<m;i++){
  order[i]=v[i].id;
  int l=v[i].l,h=v[i].h;
  for(int j=i+1;j<m;j++){
   int dx=v[j].x-v[j-1].x;if(dx<4||dx>10)break;
   if(l<v[j].l)l=v[j].l;
   if(h>v[j].h)h=v[j].h;
   if(h-l<20)break;
   if(j==i+2)even+=(h-l)*(4-abs(dx-(v[i+1].x-v[i].x)));
   if(j==i+3)groups[i]=h-l;
   if(h-l>span[j-i+1])span[j-i+1]=h-l;
  }
 }
 if(m==8)two4=groups[0]<groups[4]?groups[0]:groups[4];
}
static int mode;
static int group_score(Cost a){
 measure_group();
 int together=span[4]*14+span[5]*22+span[6]*106+span[7]*4+span[8]*4+even/2;
 if(mode==4)together=span[4]*32+span[5]*6+span[6]*12+two4*45+even/2;
 if(mode==8)together=span[4]*9+span[5]*14+span[6]*24+span[7]*40+span[8]*55+even/2;
 return (int)(1600000.*a.cover/a.length)+together-a.b*208-a.s*605-a.t*295
   +a.paired*236+a.align*85-a.vias*1150-a.length/4-a.diag*3;
}

