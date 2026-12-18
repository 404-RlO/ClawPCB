/* Axial and diagonal centre-line coverage. Rails and pads lie on a 0.1 mm grid.
   Compute reversals as displacement in excess of monotone travel on each axis. */
static int target,variant;
static double coverage(void){
 typedef struct {int net,d,layer,offset,a,b;} Line;
 Line r[256];
 int m=0;
 for(int i=0;i<8;i++){
  Net*z=T+cam[i];
  for(int j=2;j<z->size;){
   int p=z->path[j-1],d=z->path[j]-p;
   if(abs(d)==A){j++;continue;}
   while(j+1<z->size&&z->path[j+1]-z->path[j]==d)j++;
   int q=z->path[j++],x=p%W,y=p%A/W,u=q%W,v=q%A/W;
   int axis=x==u?0:y==v?1:(x-u==y-v?2:3);
   int k=axis==0?x:axis==1?y:axis==2?y-x:x+y;
   int a=axis?x:y,b=axis?u:v;
   if(m>=256)exit(41);
   r[m++]=(Line){i,axis,p/A,k,a<b?a:b,a>b?a:b};
  }
 }
 double total=0,covered=0;
 for(int i=0;i<m;i++){
  Line t=r[i];int n=t.b-t.a;
  double factor=t.d>=2?sqrt(2.):1.;
  total+=n*factor;
  if(n*factor<20)continue;
  unsigned char mark[W]={0};
  for(int j=0;j<m;j++){
   Line u=r[j];int gap=abs(t.offset-u.offset);
   if(u.net==t.net||t.d!=u.d||u.layer!=t.layer||!gap||gap>10*factor)continue;
   int a=t.a>u.a?t.a:u.a,b=t.b<u.b?t.b:u.b;
   if((b-a)*factor>=20)memset(mark+a,1,b-a);
  }
  for(int x=t.a;x<t.b;x++)covered+=mark[x]*factor;
 }
 return covered/total;
}
static int group_score(Cost a){
 measure_group();
 int dispersion=0,back=0,triples=0;
 for(int i=0;i<8;i++){
  Net*z=T+cam[i];int x=0,y=0;
  for(int j=2;j<z->size;j++){
   int p=z->path[j],q=z->path[j-1];
   x+=abs(p%W-q%W);y+=abs(p%A/W-q%A/W);
  }
  int p=z->path[1],q=z->path[z->size-1];
  back+=(x+y-abs(p%W-q%W)-abs(p%A/W-q%A/W))/2;
  if(i)dispersion+=sq(mid[order[i]]-mid[order[i-1]]-target);
 }
 for(int i=0;i<nh;i++){
  int row=0,col=0;
  for(int j=0;j<nh;j++)if(hv[j].n!=hv[i].n){
   int dx=abs(hv[j].x-hv[i].x),dy=abs(hv[j].y-hv[i].y);
   row+=dy==0&&dx<=35;col+=dx==0&&dy<=35;
  }
  if(row>1||col>1)triples++;
 }
 int pct=lround(10000*coverage());
 int loss=0;
 if(span[6]<204)loss+=(204-span[6])*530;
 if(span[8]<156)loss+=(156-span[8])*530;
 if(span[4]<221)loss+=(221-span[4])*58;
 if(span[5]<211)loss+=(211-span[5])*58;
 if(pct<7562)loss+=(7562-pct)*12;
 if(a.align<14)loss+=(14-a.align)*600;
 if(a.paired<30)loss+=(30-a.paired)*92;
 return pct*(variant==1?8:4)-loss-a.b*(variant==2?1650:790)-a.s*1400-a.t*590
   -back*(variant==3?120:55)-dispersion*2400+a.paired*28+a.align*1300+triples*167-a.length/6;
}

