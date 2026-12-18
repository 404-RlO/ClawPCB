/* Local group negotiation. Freeze all nonmembers, including via clearances. */
 int group[8], count=0;
 for(int i=0;i<tot;i++){
  int n=ord[i];
  if(!is_member(n))continue;
  if(T[n].count!=2 || count>=8) return 15;
  group[count++]=n;
  stamp(&T[n],-1);
  T[n].size=0;
 }
 if(count!=8)return 16;
 /* Dominant spread on the destination connector is X. Leave logical pin order intact. */
 int dst[8], src[8];
 int xmin=W,xmax=0,ymin=H,ymax=0;
 for(int i=0;i<count;i++){
  Net *net=&T[group[i]];
  int k=!strcmp(net->pads[0].ref,"FPC1")?0:1;
  if(strcmp(net->pads[k].ref,"FPC1") || strcmp(net->pads[1-k].ref,"U17"))return 17;
  dst[i]=net->pads[k].p;src[i]=net->pads[1-k].p;
  if(src[i]/W<ymin)ymin=src[i]/W;
  if(dst[i]/W>ymax)ymax=dst[i]/W;
 }
 for(int i=0;i<count;i++)for(int j=i+1;j<count;j++)if(dst[j]%W<dst[i]%W){
  int t=group[i];group[i]=group[j];group[j]=t;
  t=dst[i];dst[i]=dst[j];dst[j]=t;
  t=src[i];src[i]=src[j];src[j]=t;
 }
 for(int k=0;k<NC;k++)for(int p=0;p<N;p++)if(area[k][p].occ)area[k][p].hard=-1;
 for(int p=0;p<A;p++)if(V[p].occ)V[p].hard=1;
 int mid[]={3,4,2,5,1,6,0,7};
 /* Score candidate vertical trunks for bundle capacity and lateral detour.
    Trunk costs taper to zero at both fanouts. No hard lane constraint. */
 lo=ymax+32;hi=ymin-32;
 if(hi<=lo)return 18;
 int cls=T[group[0]].cls, best=INF;
 for(int x=250;x<=700;x+=2){
  int cost=0;
  for(int j=0;j<count;j++){
   if(T[group[j]].cls!=cls)return 19;
   int at=x+(2*j-7)*3;
   cost+=abs(at-src[j]%W)+abs(at-dst[j]%W);
   for(int y=lo;y<=hi;y++)cost+=area[cls][A+y*W+at].hard?6:0;
  }
  if(cost<best){center=x;best=cost;}
 }
 for(int i=0;i<count;i++)lane[group[i]]=center+(2*i-7)*3;
 printf("mode %d, center %d, y %d..%d. order:",mode,center,lo,hi);
 for(int i=0;i<count;i++)printf(" %s",T[group[mid[i]]].name);
 puts("");
 for(turn=1;turn<=80;turn++){
  level=turn*10+25;
  if(level>300)level=300;
  for(int i=0;i<count;i++){
   int n=group[mid[i]];
   Net *z=&T[n];
   if(turn>1&&!z->bad&&turn%12)continue;
   if(z->size)stamp(z,-1);
   route(n);
   if(!z->size)return 20;
   stamp(z,1);
  }

