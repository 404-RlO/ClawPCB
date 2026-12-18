/* Grid unit 0.1 mm. Re-use the directional pathfinder for each end of a
   continuous bottom trunk. Keep every copper item outside the bus fixed. */
static int stage, pitch, viaRow, side, lo, hi;
static int cam[8], existing[8], candidates[200],nc;
static Net backup[8];

static void fixed_copper(const char*name){
 FILE*f=fopen(name,"r");if(!f)exit(7);
 double x,y,u,v,r; int l;
 while(fscanf(f,"%d%lf%lf%lf%lf%lf",&l,&x,&y,&u,&v,&r)==6){
  double dx=u-x,dy=v-y,m=dx*dx+dy*dy;
  for(int i=fmax(0,fmin(x,u)-r-7);i<=fmax(x,u)+r+7&&i<W;i++)
  for(int j=fmax(0,fmin(y,v)-r-7);j<=fmax(y,v)+r+7&&j<H;j++){
   double t=m?fmax(0,fmin(1,((i-x)*dx+(j-y)*dy)/m)):0;
   double d=hypot(i-x-t*dx,j-y-t*dy)-r;
   int p=i+j*W;
   if(d<(l?2.856:3.09)){
    if(l!=2)area[0][p].hard=-1;
    if(l!=1)area[0][p+A].hard=-1;
   }
   if(d<5.275)V[p].hard=1;
  }
 }
 fclose(f);
}
static int free_col(int x,int l,int h){
 for(int p=A+x+l*W;p<=A+x+h*W;p+=W)if(area[0][p].hard||area[0][p].occ)return 0;
 return 1;
}
static int hLane[2][H],vLane[2][W],rows[H];
static int originX[8],goalX[8],mid[8];
typedef struct{int n,layer,dir,c,l,h;} Segment;
static Segment segs[512];
static int ns;
typedef struct{int n,x,y;} Hole;
static Hole hv[48];static int nh;
typedef struct{int n,x,y,l,dirs;} Bend;
static Bend bends[512];static int nb;
static int heading(int d){for(int i=0;i<8;i++)if(d==off[i])return i;exit(16);}
static void collect(void){
 ns=nh=nb=0;
 for(int i=0;i<8;i++){
  Net*z=T+cam[i];mid[i]=0;int longest=0;
  for(int j=2;j<z->size;){
   int p=z->path[j-1],q=z->path[j],d=q-p;
   if(abs(d)==A){
    if(nh>=48)exit(17);
    hv[nh++]=(Hole){i,p%W,p%A/W};j++;continue;
   }
   int k=heading(d);
   if(j>2&&abs(p-z->path[j-2])!=A){
    int prev=heading(p-z->path[j-2]);
    int a=k*8+prev,b=((prev+4)%8)*8+((k+4)%8);
    if(nb>=512)exit(18);
    bends[nb++]=(Bend){i,p%W,p%A/W,p/A,a<b?a:b};
   }
   while(j+1<z->size&&z->path[j+1]-z->path[j]==d)j++;
   q=z->path[j++];
   if(k&1)continue;
   int vert=(k>>1)&1,x=vert?p%A/W:p%W,y=vert?q%A/W:q%W;
   if(vert&&p>=A&&abs(x-y)>longest){longest=abs(x-y);mid[i]=p%W;}
   if(abs(x-y)<20)continue;
   if(ns>=512)exit(19);
   segs[ns++]=(Segment){i,p/A,vert,vert?p%W:p%A/W,x<y?x:y,x>y?x:y};
  }
 }
}
typedef struct{int b,s,t,length,vias,cover,uniform,align,paired,score,conflicts,diag;} Cost;
static Cost cost(void){
 collect();
 Cost a={0};int pairs=0;
 for(int i=0;i<8;i++){
  Net*z=T+cam[i];int b,s,t,l;
  severity(z,&b,&s,&t,&l);
  a.b+=b;a.s+=s;a.t+=t;a.length+=l;a.vias+=holes(z);a.diag+=diagonals(z);
  for(int j=1;j<z->size;j++){
   int p=z->path[j];
   if(area[0][p].hard&&area[0][p].hard!=cam[i])a.conflicts++;
   if(j>1&&abs(p-z->path[j-1])==A&&V[p%A].hard)a.conflicts++;
  }
 }
 for(int i=0;i<ns;i++){
  Segment a1=segs[i];unsigned char seen[W]={0};
  for(int j=0;j<ns;j++){
   Segment a2=segs[j];
   if(a1.n==a2.n||a1.layer!=a2.layer||a1.dir!=a2.dir)continue;
   int gap=abs(a1.c-a2.c);
   if(gap<4||gap>10)continue;
   int l=a1.l>a2.l?a1.l:a2.l,h=a1.h<a2.h?a1.h:a2.h;
   if(h-l<20)continue;
   int gain=gap==pitch?3:abs(gap-pitch)==1?2:1;
   for(int k=l;k<h;k++)if(gain>seen[k])seen[k]=gain;
  }
  for(int k=a1.l;k<a1.h;k++)if(seen[k]){
   a.cover++; a.uniform+=seen[k]==3;
  }
 }
 for(int i=0;i<nb;i++)for(int j=0;j<nb;j++){
   Bend a1=bends[i],a2=bends[j];
   if(a1.n==a2.n||a1.l!=a2.l||a1.dirs!=a2.dirs)continue;
   int d=sq(a1.x-a2.x)+sq(a1.y-a2.y);
   if(d<=144){a.paired++;break;}
 }
 for(int i=0;i<nh;i++)for(int j=0;j<nh;j++){
  if(hv[i].n==hv[j].n)continue;
  int x=abs(hv[i].x-hv[j].x),y=abs(hv[i].y-hv[j].y);
  if((x==0&&y<=35)||(y==0&&x<=35)){a.align++;break;}
 }
 a.score= (int)(115000.*a.cover/a.length)-a.b*365-a.s*490-a.t*440-a.length/2-a.vias*450;
 if(stage>=2)a.score+=a.uniform*2+a.paired*175;
 if(stage>=3)a.score+=a.align*260;
 return a;
}
static void guides(int active){
 memset(rows,0,sizeof(rows));memset(hLane,0,sizeof(hLane));memset(vLane,0,sizeof(vLane));
 for(int i=0;i<nh;i++)if(!(active&(1<<hv[i].n)))rows[hv[i].y]++;
 for(int i=0;i<ns;i++){
  Segment s=segs[i];if(active&(1<<s.n))continue;
  if(s.dir)vLane[s.layer][s.c]++;else hLane[s.layer][s.c]++;
 }
}
static int channel(int k,int q){
 if(k&1)return 0;
 int x=q%W,y=q%A/W;
 if(stage>=2){
  if((k&2)?(vLane[q/A][x-pitch]||vLane[q/A][x+pitch]):(hLane[q/A][y-pitch]||hLane[q/A][y+pitch]))return 4;
 }
 return 0;
}
static int via_bonus(int p){
 if(stage!=3)return 0;
 int x=p%W,y=p/W;
 for(int i=0;i<nh;i++)if(!(busy&(1<<hv[i].n))){
  int dx=abs(hv[i].x-x),dy=abs(hv[i].y-y);
  if((dx==0&&dy<=35)||(dy==0&&dx<=35))return 185;
 }
 return 0;
}
