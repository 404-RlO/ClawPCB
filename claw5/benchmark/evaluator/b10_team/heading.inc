/* Directional labels: the next legal moves depend on the incoming heading.
   Keep the predecessor immutable after settling a label. 8 = starting point
   or new layer. The whole tentative path is discarded on budget exhaustion. */
typedef struct { int cost, from, epoch; unsigned short span; unsigned char prev, holes; } Label;
static Label labels[N*9];
static int max_holes,limit,angle_fee,jog_fee,diag_fee,boost;
static unsigned char lane[2][N];
static int step_cost(int d,int k,Label *s) {
 int same=k==d, diag=k&1;
 int val=diag?14+(same&&s->span>=3?diag_fee:3):10;
 if(d!=8&&!same){
   val+=angle_fee;
   if(s->prev==k && s->span<=((d&1)?8:12))val+=jog_fee;
   if(s->prev!=8 && s->span<((d&1)?3:4))val+=115;
 }
 return val;
}
static inline void offer(int q,int k,int g,int parent,int span,int before,int h,int goal,int two){
 int id=q*9+k;
 Label *b=labels+id;
 if (b->epoch==-tag || (b->epoch==tag&&b->cost<=g))return;
 *b=(Label){g,parent,tag,span,before,h};
 int rem=q/A==goal/A?0:(two?via_cost:250);
 push(id,g,g+oct(q,goal)*weight/10+rem,parent);
}
static int walk(int n,int start,int thru,int goal){
 Net*z=&T[n]; int two=z->count==2&&!z->pads[0].t&&!z->pads[1].t;
 len=0;tag++;
 offer(start,8,0,-1,0,8,0,goal,two);
 if(thru)offer(start+A,8,0,-1,0,8,0,goal,two);
 int left=limit;
 while(len&&left-->0){
   Item r=pop();int id=r.p,p=id/9,d=id%9;
   Label *s=labels+id;
   if(s->epoch!=tag||s->cost!=r.g)continue;
   s->epoch=-tag;
   if(C[p].tree==gen)return id;
   for(int j=(d==8?0:d+7),stop=j+(d==8?8:3);j<stop;j++){
    int k=j&7,q=p+off[k];
    Space *a=&area[z->cls][q];
    if(a->occ||(a->hard&&a->hard!=n))continue;
    int g=r.g+step_cost(d,k,s);
    if(boost&&!(k&1)&&lane[(k>>1)&1][q])g-=boost;
    offer(q,k,g,id,k==d?s->span+1:1,k==d?s->prev:d,s->holes,goal,two);
   }
   if(s->holes>=max_holes)continue;
   int a=p%A;
   if(V[a].hard||V[a].occ||V[a].own==gen)continue;
   offer(back(p),8,r.g+via_cost,id,0,8,s->holes+1,goal,two);
 }
 return -1;
}

