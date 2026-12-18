/* Derived from the Claw5 negotiated grid search. Dimensions, clearances and layer bias come from the project. Each component is a native connected set. */
#include <stdio.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define A (W*H)
#define N (2*A)
#define INF 100000000
#ifndef RADIUS
#define RADIUS 11
#endif
#define BOX ((2*RADIUS+1)*(2*RADIUS+1))
typedef struct {int d,g,p;} Item;
typedef struct {int hist,dist,prev,tree,stamp,dir,run,closed;} Cell;
typedef struct {int hard,occ,hist,own;} Via;
typedef struct {int p,t,component; char ref[20];} Pad;
typedef struct {char name[40];Pad pads[1024];int count,path[42000],size,bad,high,cls;} Net;
Cell C[N];Via V[A];Net T[MAX];Item heap[N*2];
int len,tag,turn,gen,level,off[9]={1,W+1,W,W-1,-1,-W-1,-W,1-W,0};
int ord[MAX],tot,nn,ix[3][BOX],cnt[3],weight=13;
static inline int sq(int x){return x*x;}
static inline int oct(int p,int q){
 int x=abs(p%W-q%W),y=abs(p%A/W-q%A/W);
 return 10*(x>y?x:y)+5*(x>y?y:x);
}
static inline void push(int p,int g,int d,int prev){
 C[p].dist=g;C[p].stamp=tag;C[p].prev=prev;
 if(len>=N*2-1)exit(5);int i=++len;
 while(i>1&&heap[i>>1].d>d){heap[i]=heap[i>>1];i>>=1;}
 heap[i]=(Item){d,g,p};
}
static inline Item pop(){
 Item r=heap[1],t=heap[len--];int i=1,k;
 while((k=2*i)<=len){
  k+=(k<len&&heap[k+1].d<heap[k].d);
  if(t.d<=heap[k].d)break;
  heap[i]=heap[k];i=k;
 }
 heap[i]=t;return r;
}

// Each width has a separate occupancy field. Router input provides an exact net->width map.
#ifndef CLASS_WIDTHS
#define NC 1
#define CLASS_WIDTHS 8
#endif
const int widths[NC]={CLASS_WIDTHS};
typedef struct{int hard,occ;} Space;
Space area[NC][N];
int stencil[NC][NC+1][BOX],count[NC][NC+1];
void mark(int p,int id,int j){
 int *h=&area[j][p].hard;
 *h=(*h&&*h!=id)?-1:id;
}
void configure(char*file){
 FILE*f=fopen(file,"r");if(!f)exit(2);
 int id,w,seen[MAX]={0};
 while(fscanf(f,"%d%d",&id,&w)==2){
  int j=0;while(j<NC&&widths[j]!=w)j++;
  if(j==NC||id<=0||id>=MAX-1||seen[id])exit(3);
  seen[id]=1;
  T[id].cls=j;
 }
 for(int i=1;i<MAX-1;i++)if(!seen[i])exit(3);
 fclose(f);
 for(int j=0;j<NC;j++)for(int k=0;k<=NC;k++){
#ifdef TT_GAP
  double radius=(widths[j]/2e6+(k==NC?VT_BASE:TT_GAP+widths[k]/2e6))*10+.03;
#else
  double radius=k==NC?VIA_TRACK:TRACK_TRACK;
#endif
  for(int y=-RADIUS;y<=RADIUS;y++)for(int x=-RADIUS;x<=RADIUS;x++)
   if(x*x+y*y<radius*radius)stencil[j][k][count[j][k]++]=y*W+x;
 }
}

void readgrid(char* file){
 FILE *f=fopen(file,"r");if(!f)exit(2);

 FILE*mask=fopen("pads.bin","rb");if(!mask)exit(7);
 for(int c=0;c<NC;c++)for(int j=0;j<N;j++){
  int16_t v;if(!fread(&v,2,1,mask)) exit(7);area[c][j].hard=v;
 }
 if(fgetc(mask)!=EOF)exit(7);
 fclose(mask);
 for(int j=-RADIUS;j<=RADIUS;j++)for(int i=-RADIUS;i<=RADIUS;i++){
  int r=i*i+j*j;
  if(r<16)ix[0][cnt[0]++]=j*W+i;
  if(r<=39)ix[1][cnt[1]++]=j*W+i;
  if(r<VIA_VIA)ix[2][cnt[2]++]=j*W+i;
 }
 int id,pos,t,k,h;
 while(fscanf(f,"%d%d%d%d%d",&id,&pos,&t,&k,&h)==5){
  if(id<=0||id>=MAX-1||pos<0||pos>=N||(t&&pos>=A))exit(6);
  Net*z=&T[id];if(z->count>=1024)exit(6);
  if(id>nn)nn=id;
  sprintf(z->name,"%d",id);Pad*u=&z->pads[z->count++];
  u->component=h;u->p=pos;u->t=t;sprintf(u->ref,"%d",k);
 }
 fclose(f);
 for(int n=1;n<=nn;n++){
  Net *z=&T[n];if(z->count<2)continue;
  z->high=0;
  for(int j=0;j<z->count;j++){
   int p=z->pads[j].p;
   if(area[z->cls][p].hard!=n){fprintf(stderr,"blocked %s %s %d %d owner %d\n",z->name,z->pads[j].ref,p%W,p/W,area[z->cls][p].hard);exit(3);}
  }
  ord[tot++]=n;
 }
}
void stamp(Net *z,int add){
 for(int i=0;i<z->size;i++){
  int p=z->path[i];if(p<0)continue;
  int a=p%A;
  int c=z->cls;
  for(int j=0;j<NC;j++){
   for(int k=0;k<count[c][j];k++){
    int b=a+stencil[c][j][k];if((unsigned)b<A)area[j][b+(p-a)].occ+=add;
   }
  }
  for(int k=0;k<count[c][NC];k++){int b=a+stencil[c][NC][k];if((unsigned)b<A)V[b].occ+=add;}
  if(i&&z->path[i-1]>=0&&abs(z->path[i-1]-p)==A){
   for(int j=0;j<NC;j++)for(int k=0;k<count[j][NC];k++){
    int b=a+stencil[j][NC][k];if((unsigned)b<A){area[j][b].occ+=add;area[j][b+A].occ+=add;}
   }
   for(int k=0;k<cnt[2];k++){int b=a+ix[2][k];if((unsigned)b<A)V[b].occ+=add;}
  }
 }
}
int tree[50000],nt;
void attach(int p){if(C[p].tree!=gen){if(nt>=50000)exit(6);C[p].tree=gen; tree[nt++]=p;}}
int back(int p){return p>=A?p-A:p+A;}
static int price,cap,via_cost;
/* Advisory channel prices never modify the DRC stencil or forbid escape.
   Use the module schedule first, then negotiate only conflicted nets. */
static int attraction, planned, tile, cols, rows, group[MAX], seq[MAX];
static int *owner;
static unsigned char *toll;
static long charged, assisted, visits, guided_steps;
static int shared, guided;
static int16_t *guide;
static int16_t *strip;
static FILE *audit;
static void loadplan(void){
 FILE *f=fopen("dispatch.txt","r");
 int m,k,e;
 if(!f || fscanf(f,"%d%d%d%d%d",&tile,&cols,&rows,&m,&e)!=5 ||
    tile<1 || tile>128 || cols!=(W+tile-1)/tile || rows!=(H+tile-1)/tile ||
    m!=tot || e<0 || e>2*cols*rows) exit(9);
 owner=calloc(2*cols*rows,sizeof(int));
 toll=calloc(2*cols*rows,1);
 if(!owner || !toll)exit(9);
 for(int i=0;i<m;i++){
  int n,g;
  if(fscanf(f,"%d%d",&n,&g)!=2 || n<=0 || n>nn || T[n].count<2 ||
     g<=0 || g>tot || group[n])exit(9);
  seq[i]=n;group[n]=g;
 }
 for(int i=0;i<e;i++){
  int g,c;
  if(fscanf(f,"%d%d%d",&k,&g,&c)!=3 || k<0 || k>=2*cols*rows ||
     owner[k] || g<1 || g>tot || c<1 || c>6)exit(9);
  owner[k]=g;toll[k]=(unsigned char)c;
 }
 if(shared){
  int count;
  if(fscanf(f,"%d",&count)!=1 || count<0 || count>N)exit(9);
  strip=calloc(N,sizeof(*strip));if(!strip)exit(9);
  for(int i=0;i<count;i++){
   int l,x,y,u,v,n;
   if(fscanf(f,"%d%d%d%d%d%d",&l,&x,&y,&u,&v,&n)!=6 ||
      l<0||l>1||x<0||x>u||u>=W||y<0||y>v||v>=H||n<=0||n>=MAX-1)exit(9);
   for(int b=y;b<=v;b++)for(int a=x;a<=u;a++){
    int k=l*A+b*W+a;
    if(strip[k]&&strip[k]!=n)exit(9);
    strip[k]=n;
   }
  }
 }
 if(guided){
  int count;
  if(fscanf(f,"%d",&count)!=1 || count<0 || count>N)exit(9);
  guide=calloc(N,sizeof(*guide));if(!guide)exit(9);
  for(int i=0;i<count;i++){
   int l,x,y,u,v,n;
   if(fscanf(f,"%d%d%d%d%d%d",&l,&x,&y,&u,&v,&n)!=6 ||
      l<0||l>1||x<0||x>=W||u<0||u>=W||y<0||y>=H||v<0||v>=H||
      n<=0||n>nn||T[n].count<2)exit(9);
   int dx=(u>x)-(u<x),dy=(v>y)-(v<y);
   if((!dx&&!dy)||(dx&&dy&&abs(u-x)!=abs(v-y)))exit(9);
   for(;;x+=dx,y+=dy){
    int k=l*A+y*W+x,hard=area[T[n].cls][k].hard;
    if((guide[k]&&guide[k]!=n)||(hard&&hard!=n))exit(9);
    guide[k]=n;
    if(x==u&&y==v)break;
   }
  }
 }
 fclose(f);
 audit=fopen("execution.tsv","w");if(!audit)exit(9);
 fprintf(audit,"turn\trank\tnet\tgroup\tconflicts_before\tforeign_steps_priced\treserved_steps_seen\tstrip_visits%s\n",guided?"\tguide_hits":"");
}
static inline int channel(int q,int n){
 if(!planned || turn>24)return 0;
 if(guided && turn<=6 && guide[q]){
  visits++;
  if(guide[q]==n){guided_steps++;assisted++;return turn==1?-5:-2;}
  charged++;return turn==1?5:2;
 }
 if(shared && strip[q]){
  visits++;
  if(strip[q]==n){assisted++;return turn<=4?-1:0;}
  charged++;return turn<=6?3:1;
 }
 int k=(q/A*rows+q%A/W/tile)*cols+(q%W)/tile;
 if(!owner[k])return 0;
 if(owner[k]==group[n]){assisted++;return attraction&&turn<=4?-1:0;}
 charged++;
 return turn<=6?toll[k]:1;
}
static void schedule(void){
 if(!planned || turn>24){
  for(int i=tot-1;i>0;i--){int j=rand()%(i+1),k=ord[j];ord[j]=ord[i];ord[i]=k;}
  return;
 }
 for(int i=0;i<tot;i++)ord[i]=seq[i];
 /* Early negotiations keep related signals contiguous. The most congested
    module goes first. Lane order breaks ties inside that module. Later
    passes revert to per-net conflict bids and finally to free mixing. */
 if(shared && turn>=2 && turn<=6){
  int pressure[MAX]={0};
  for(int i=0;i<tot;i++){
   int n=ord[i];pressure[group[n]]+=T[n].bad;
  }
  for(int i=1;i<tot;i++){
   int j=i,n=ord[i];
   while(j>0 && pressure[group[ord[j-1]]]<pressure[group[n]]){
    ord[j]=ord[j-1];j--;
   }
   ord[j]=n;
  }
  return;
 }
 /* Stable insertion by accumulated conflict, keeping the original priority
    as tie breaker. Only nets to be rerouted are visited by the caller. */
 if(turn>1)for(int i=1;i<tot;i++){
  int j=i,n=ord[i];
  while(j>0 && T[ord[j-1]].bad<T[n].bad){ord[j]=ord[j-1];j--;}
  ord[j]=n;
 }
}

void route(int n){
 Net *z=&T[n];int m=z->count;int used[1024]={0};nt=0;gen++;z->size=0;
 int first=0;
 if(turn>1&&m>2&&turn<30)first=rand()%m;
 int done=0;
 for(int i=0;i<m;i++)if(z->pads[i].component==z->pads[first].component){
  used[i]=1;done++;attach(z->pads[i].p);if(z->pads[i].t)attach(z->pads[i].p+A);
 }
 int best[1024],dest[1024],last=0;for(int i=0;i<m;i++)best[i]=INF;
 while(done<m){
  int pick=-1,low=INF;
  for(int i=0;i<m;i++)if(!used[i]){
   for(int k=last;k<nt;k++){
    int q=tree[k],d=oct(z->pads[i].p,q)+((q/A!=z->pads[i].p/A)&&!z->pads[i].t?250:0);
    if(d<best[i])best[i]=d,dest[i]=q;
   }
   if(best[i]<low)pick=i,low=best[i];
  }
  if(pick<0)exit(6);last=nt;
  int start=z->pads[pick].p,goal=dest[pick],end=-1;
  len=0;tag++;
  push(start,0,0,-1);if(z->pads[pick].t)push(start+A,0,0,-1);
  while(len){
   Item r=pop();int p=r.p,g=r.g;
   if(C[p].dist!=g||C[p].closed==tag)continue;C[p].closed=tag;
   if(C[p].tree==gen){end=p;break;}
   int prev=C[p].prev,di=prev==-1?0:p-prev;
   if(abs(di)==A)di=0;
   for(int k=0;k<8;k++){
    int q=p+off[k];Cell *c=C+q;
    Space *pt=&area[z->cls][q];
    if(c->closed==tag)continue;if(pt->hard&&pt->hard!=n)continue;
    int change=di&&di!=off[k];
    if(change&&di!=off[(k+7)%8]&&di!=off[(k+1)%8])continue;
    int run=di&&!change?C[p].run+1:1;
    /* dir stores the heading preceding this run. Never inherit across a via. */
    int prior=di?C[p].dir:0;
    /* Discount a 45+45 corner only when it changes axis. A return
       to the previous heading is an offset jog, not a corner. */
    int extra=(k&1)?(run<=cap?2:price):(((k==0||k==4)==(p>=A))?1:0);
    int fee=0;
    if(change){
     int span=C[p].run;
     int elbow=!(k&1)&&prior&&prior!=off[k];
     fee=elbow?14:78;
     if(span<((k&1)?4:cap))fee+=48;
     if(prior==off[k] && span<=10)fee+=66;
    }
    int v=g+10+(k%2)*4+extra+fee+(q/A==PREFER?0:BIAS);

    /* Only a currently discounted bank cell can bypass the ordinary
       prefilter. Empty guide plans must replay the shared search exactly. */
    if(c->stamp==tag&&c->dist<=v&&!(guided&&turn<=6&&guide[q]==n))continue;
    if(pt->occ)v+=level+(pt->occ>3?3:pt->occ)*level/5;
    v+=c->hist+channel(q,n);
    if(c->stamp==tag&&c->dist<=v)continue;
    int est=oct(q,goal)*weight/10+(q/A!=goal/A?290:0);
    c->dir=change?di:prior;c->run=run;push(q,v,v+est,p);
   }
   int a=p%A,q=back(p);Via *b=V+a;
   if(C[q].closed!=tag&&!b->hard&&b->own!=gen){
    int v=g+(z->high?8500:via_cost)+b->hist+(b->occ?level*6:0);
    if(C[q].stamp!=tag||C[q].dist>v)push(q,v,v+oct(q,goal)*weight/10+(q/A!=goal/A?290:0),p);
   }
  }
  if(end==-1){fprintf(stderr,"impossible %s %s %d %d => %d %d\n",z->name,z->pads[pick].ref,start%W,start/W,goal%W,goal%A/W);exit(4);}
  if(z->size>=41999)exit(6);z->path[z->size++]=-1;
  while(end!=-1){
   if(z->size>=42000)exit(6);attach(end);z->path[z->size++]=end;
   int q=C[end].prev;
   if(q!=-1&&abs(end-q)==A){
    int a=end%A;for(int k=0;k<cnt[2];k++){int r=a+ix[2][k];if((unsigned)r<A)V[r].own=gen;}
   }
   end=q;
  }
  for(int i=0;i<m;i++)if(!used[i]&&z->pads[i].component==z->pads[pick].component){
   used[i]=1;done++;attach(z->pads[i].p);if(z->pads[i].t)attach(z->pads[i].p+A);
  }
 }
}

int main(int argc,char** argv){
 if(argc!=6 || !argv[5][0] || !strchr("ABCSG",argv[5][0]) || argv[5][1])return 2;
 price=atoi(getenv("PRICE"));cap=atoi(getenv("CAP"));via_cost=atoi(getenv("VIA"));configure(argv[4]);readgrid(argv[1]);
 FILE*silk=fopen("ink-mask.bin","rb");
 if(!silk)return 7;
 for(int i=0;i<A;i++){int b=fgetc(silk);if(b<0)return 8;if(b)V[i].hard=1;}
 fclose(silk);
 guided=argv[5][0]=='G';planned=argv[5][0]!='C';shared=argv[5][0]=='S'||guided;attraction=argv[5][0]=='B'||shared;
 if(planned)loadplan();
 srand(argc>3?atoi(argv[3]):11);int min=INF;
 for(turn=1;turn<=160;turn++){
  level=turn==1?8:turn*9+6;
  if(level>190)level=190;
  schedule();
  for(int i=0;i<tot;i++){
   int n=ord[i];Net *z=&T[n];
#ifdef SINGLE_PASS
   if(turn==1||z->bad){
#else
   if(turn==1||z->bad||turn%65==0){
#endif
    charged=assisted=visits=guided_steps=0;
    stamp(z,-1);route(n);stamp(z,1);
    if(planned){
     fprintf(audit,"%d\t%d\t%d\t%d\t%d\t%ld\t%ld\t%ld",turn,i+1,n,group[n],z->bad,charged,assisted,visits);
     if(guided)fprintf(audit,"\t%ld",guided_steps);
     fputc('\n',audit);
    }
   }
  }
  if(planned)fflush(audit);
  int conflicts=0,bad=0,nv=0;
  double length=0;
  for(int n=1;n<=nn;n++){
   Net *z=&T[n];stamp(z,-1);z->bad=0;
   for(int i=0;i<z->size;i++){
    int p=z->path[i];if(p<0)continue;
    int q=z->path[i-1],a=p%A;
    if(area[z->cls][p].occ){
     z->bad++;C[p].hist+=65;
     for(int k=0;k<8;k++)C[p+off[k]].hist+=10;
     if(turn>16&&z->bad==1)printf(" %s(%d,%d,%d)",z->name,p%W,a/W,p/A);
    }
    if(q>=0&&abs(p-q)==A){
     nv++;if(V[a].occ){
      z->bad+=3;
      for(int k=0;k<cnt[1];k++)if((unsigned)(a+ix[1][k])<A)V[a+ix[1][k]].hist+=130;
     }
    }else if(q>=0)length+=abs(p-q)==1||abs(p-q)==W?.1:.141421356;
   }
   if(z->bad)bad++,conflicts+=z->bad;
   stamp(z,1);
  }
  printf("\n%d: %d nets %d conflicts %d vias %.2fmm\n",turn,bad,conflicts,nv,length);fflush(stdout);
  if(conflicts<min){
   min=conflicts; FILE *f=fopen(argv[2],"w");
   for(int n=1;n<=nn;n++){
    Net *z=&T[n];
    for(int i=0;i<z->size;i++){
     int p=z->path[i];if(p<0){fprintf(f,"\n%s",z->name);continue;}
     if(i>0&&i+1<z->size&&z->path[i-1]>=0&&z->path[i+1]>=0&&2*p==z->path[i-1]+z->path[i+1])continue;
     fprintf(f," %d,%d,%d",p%W,p%A/W,p/A+1);
    }
   }
   fclose(f);
  }
  if(!bad)return 0;
 }
 return 1;
}
