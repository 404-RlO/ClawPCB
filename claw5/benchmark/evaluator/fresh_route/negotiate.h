/* Negotiation on the current solve's fine grid. No external routes are loaded.
 * A group can release its occupancy while all other groups remain stamped.
 * Restore every member, including pad order, if the transaction is rejected. */
static Net checkpoint[MAX];
static int held[MAX], debt[MAX];
typedef struct {int vias,bends,length,diags,claims,shared;} Merit;

static Merit measure_group(int group){
 Merit m={0};
 for(int k=0;k<tot;k++){
  int n=ord[k],b;
  if(module[n].group!=group)continue;
  Net *z=&T[n];
  m.length+=stats(z,&b); m.bends+=b;
  m.vias+=holes(z); m.diags+=diagonals(z);
  for(int j=0;j<z->size;j++)if(z->path[j]>=0)m.claims+=claim(n,z->path[j]);
  if(guide[n].hi)m.shared+=support(n,z);
 }
 return m;
}

static void negotiate_modules(void){
 int done[MAX]={0};
 for(turn=1;turn<=6;turn++){
  strength=turn<=4;
  price=turn<=2?26:turn<=4?16:34;cap=3;
  weight=turn%2?11:14;via_cost=turn%2?1700:1250;
  memset(done,0,sizeof done);
  for(;;){
   int id=0,rank=-1;
   for(int k=0;k<tot;k++){
    int n=ord[k],g=module[n].group;
    int score=module[n].score+debt[g];
    if(!done[g] && score>rank){rank=score;id=g;}
   }
   if(!id)break;
   done[id]=1;
   int count=0,bus=0;
   for(int k=0;k<tot;k++){
    int n=ord[k];
    if(module[n].group!=id||clock_owner[n]||n==reference||T[n].high||
       T[n].count!=2||widths[T[n].cls]>=32)continue;
    if(guide[n].hi)bus=1;
    held[count++]=n;
   }
   if(!count)continue;
   Merit a=measure_group(id);
   if(!bus && !a.claims)continue;
   for(int j=0;j<count;j++){
    int n=held[j];checkpoint[n]=T[n];stamp(&T[n],-1);
   }
   int built=0;
   for(int j=0;j<count;j++){
    int n=held[(turn%2?j:count-1-j)];
    Net *z=&T[n];
    if(turn==2 || turn==3 || turn==6){
     Pad swap=z->pads[1];z->pads[1]=z->pads[0];z->pads[0]=swap;
    }
    route(n);
    if(!z->size)break;
    stamp(z,1);built++;
   }
   Merit b=measure_group(id);
   int accept=built==count && b.vias<=a.vias && b.bends<=a.bends &&
       b.diags<=a.diags && b.length<=a.length && b.claims<=a.claims &&
       (bus?b.shared>a.shared:b.claims<a.claims);
   printf("group %d turn %d size %d built %d claims %d %d support %d %d %s\n",
      id,turn,count,built,a.claims,b.claims,a.shared,b.shared,accept?"keep":"rollback");
   if(!accept){
    for(int j=0;j<built;j++)stamp(&T[held[turn%2?j:count-1-j]],-1);
    for(int j=0;j<count;j++){
     int n=held[j];T[n]=checkpoint[n];stamp(&T[n],1);
    }
    debt[id]+=1+(built!=count?50:0);
   }else debt[id]=0;
  }
 }
}
