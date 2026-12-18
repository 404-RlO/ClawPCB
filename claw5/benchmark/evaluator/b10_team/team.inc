/* B10 camera bus. Group by source side and physical proximity on U17.
   Every routing attempt retains the net's two original pads. */
typedef struct {int n,k,c,start,end;} Span;
typedef struct {int length,steps,tiny,bends,vias,cover,score,diag;} Result;
static int bus[8],group[8],members[8],count_bus;
static Span spans[2048];static int nsp;
static void trace(int n){
 Net*z=&T[n];int begin=-1;
 for(int i=1;i<z->size;i++){
  int a=z->path[i-1],p=z->path[i],d=p-a;
  if(p<0||a<0||(abs(d)!=1&&abs(d)!=W))continue;
  if(i==1||z->path[i-2]<0||a-z->path[i-2]!=d)begin=a;
  if(i+1<z->size&&z->path[i+1]-p==d)continue;
  int vert=abs(d)==W;
  int x=vert?begin%A/W:begin%W,y=vert?p%A/W:p%W;
  if(abs(x-y)<20)continue;
  if(nsp>=2048)exit(14);
  spans[nsp++]=(Span){n,2*(p/A)+vert,vert?p%W:p%A/W,x<y?x:y,x>y?x:y};
 }
}
static void guide(int add){
 for(int i=0;i<nsp;i++){
  Span s=spans[i];
  for(int c=s.c-10;c<=s.c+10;c++){
   if(abs(c-s.c)<5||c<0||c>=((s.k&1)?W:H))continue;
   for(int x=s.start;x<=s.end;x++){
    int p=(s.k>>1)*A+((s.k&1)?x*W+c:c*W+x);
    lane[s.k&1][p]=add;
   }
  }
 }
}
static int coverage(void){
 int total=0;
 for(int i=0;i<nsp;i++){
  Span s=spans[i];unsigned char used[W]={0};
  for(int j=0;j<nsp;j++){
   Span a=spans[j];
   if(a.n==s.n||a.k!=s.k||abs(a.c-s.c)>10||abs(a.c-s.c)<4)continue;
   int l=a.start>s.start?a.start:s.start,h=a.end<s.end?a.end:s.end;
   if(h-l>=20)memset(used+l,1,h-l);
  }
  for(int j=s.start;j<s.end;j++)total+=used[j];
 }
 return total;
}
static Result evaluate(void){
 Result r={0};nsp=0;
 for(int i=0;i<8;i++){
  Net*z=&T[bus[i]];int b,s,t,l;
  r.score+=severity(z,&b,&s,&t,&l);
  r.bends+=b;r.steps+=s;r.tiny+=t;r.length+=l;r.vias+=holes(z);
  r.diag+=diagonals(z);trace(bus[i]);
 }
 r.cover=coverage();
 return r;
}
static Net cache[4];static Result base,current;
static void attempt(int *ids,int size,int round,int reverse){
 for(int i=0;i<size;i++){cache[i]=T[ids[i]];stamp(&T[ids[i]],-1);}
 int routed=0;
 weight=round%3==0?15:round%3==1?12:18;
 via_cost=round%2?195:360;boost=round%3==0?6:round%3==1?8:5;
 limit=105000;angle_fee=round%2?95:125;diag_fee=round%2?8:4;jog_fee=170;
 for(int i=0;i<size;i++){
  int n=ids[i];Net*z=&T[n];
  nsp=0;
  for(int j=0;j<8;j++){
   int j2=i;while(j2<size&&ids[j2]!=bus[j])j2++;
   if(j2==size)trace(bus[j]);
  }
  guide(1);
  if((!strcmp(z->pads[0].ref,"U17"))==reverse){
   Pad p=z->pads[1];z->pads[1]=z->pads[0];z->pads[0]=p;
  }
  max_holes=holes(&cache[i]);route(n);
  guide(0);
  if(!z->size)break;
  stamp(z,1);routed++;
 }
 if(routed==size){
  Result a=evaluate();
  if(a.vias<=current.vias && a.steps<=current.steps && a.tiny<=current.tiny &&
     a.length<=base.length+320 && a.diag<=base.diag+40 && a.bends<=base.bends &&
     a.cover*current.length>=current.cover*a.length &&
     a.score-current.score<8*(a.cover-current.cover)){
    printf("team %d",round);
    for(int i=0;i<size;i++)printf(" %s",T[ids[i]].name);
    printf(" cover %d -> %d bends %d -> %d steps %d -> %d\n",current.cover,a.cover,current.bends,a.bends,current.steps,a.steps);
    current=a;return;
  }
 }
 for(int i=0;i<routed;i++)stamp(&T[ids[i]],-1);
 for(int i=0;i<size;i++){T[ids[i]]=cache[i];stamp(&T[ids[i]],1);}
}
static int origin(int n){
 Net*z=&T[n];if(z->count!=2)exit(18);
 for(int i=0;i<2;i++)if(!strcmp(z->pads[i].ref,"U17")&&!strcmp(z->pads[1-i].ref,"FPC1"))return z->pads[i].p;
 exit(19);
}
static void coordinate(void){
 for(int n=1;n<=nn;n++)if(!strncmp(T[n].name,"D_DATA",6)&&strlen(T[n].name)==7){
  int i=T[n].name[6]-'0';if(i<0||i>=8||bus[i])exit(15);
  bus[i]=n;
 }
 int sides[8][4]={0},sizes[8]={0};
 for(int i=0;i<8;i++){
  if(!bus[i])exit(16);
  int p=origin(bus[i]),side=-1;
  for(int j=0;j<i;j++){
   int q=origin(bus[j]);
   if((p%W==q%W||p/W==q/W)&&oct(p,q)<=60)side=group[j];
  }
  if(side<0)side=count_bus++;
  if(sizes[side]>=4)exit(17);
  sides[side][sizes[side]++]=bus[i];group[i]=side;
 }
 base=current=evaluate();
 for(turn=1;turn<=5;turn++){
  for(int g=0;g<count_bus;g++){
   int m=sizes[g],*a=sides[g],ids[4];
   for(int i=0;i<m;i++)ids[i]=a[(turn%2)?i:m-1-i];
   for(int i=0;i<m;i++)attempt(ids+i,1,turn,turn%2);
   for(int i=1;i<m;i++)attempt(ids+i-1,2,turn,(turn+1)%2);
   if(m>2)attempt(ids,m,turn,turn%2);
  }
 }
 printf("camera groups %d, projected coverage %.2f -> %.2f, bends %d -> %d\n",count_bus,1000.*base.cover/base.length,1000.*current.cover/current.length,base.bends,current.bends);
}
