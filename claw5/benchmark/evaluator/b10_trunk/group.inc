/* A single transaction reserves the full cross section before fanout.
   Warm-started lanes can also be kept while joining adjacent subgroups. */
static int picked[8],slot[8],columns[300];
static int assign(int m,int round){
 int cnt=0;
 for(int x=350;x<=554;x++)if(free_col(x,lo,hi))columns[cnt++]=x;
 if(cnt<m)return 0;
 int best=-1000000,ok=0;
 int start=rand()%cnt,spacing=4+rand()%4;
 pitch=spacing;
 int intent=rand()%3; int randomize=rand()%3==0;
 for(int t=0;t<cnt;t++){
  int j=(t+start)%cnt,xs[8],score=rand()%90;
  for(int k=0;k<m;k++){
   if(k){
    int target=xs[k-1]+spacing;
    while(j<cnt&&columns[j]<target)j++;
    if(j==cnt||columns[j]>xs[k-1]+10){
     if(m!=8||k!=4||mode!=4)break;
     if(j==cnt)break;
    }
    if(columns[j]==target)score+=15;
   }
   int x=columns[j];xs[k]=x;
   int id=picked[k];if(randomize)score+=rand()%180;
   int dist=abs(x-mid[id]);
   score-=dist/(intent+1);
   if(mid[id]==x)score+=8;
   if(m<6){
    for(int r=0;r<8;r++)if(!(busy&(1<<r))&&mid[r]){
     int d=abs(mid[r]-x);
     if(d>=4&&d<=10)score+=d==spacing?54:34;
    }
   }
   if(k==m-1&&score>best){
    best=score;ok=1;memcpy(slot,xs,m*sizeof(int));
   }
  }
 }
 return ok;
}
static void reserve(int x,int v){
 for(int y=lo;y<=hi;y++){
  int a=x+y*W;
  for(int k=0;k<count[0][0];k++)area[0][A+a+stencil[0][0][k]].occ+=v;
  for(int k=0;k<count[0][NC];k++)V[a+stencil[0][NC][k]].occ+=v;
 }
}
static int choose(int round){
 int m=1;
 int r=round%36;
 if(r==0)m=8;
 else if(r<3)m=mode==4?4:6;
 else if(r<6)m=3+rand()%2;
 else if(r<11)m=2;
 busy=0;
 for(int i=0;i<m;i++){
  int k=rand()%8;
  if(i==0&&round%5==0){
   for(int u=0;u<8;u++)if(extent[u]<extent[k])k=u;
  }
  if(i>0&&rand()%2){
   int best=999;
   for(int u=0;u<8;u++)if(!(busy&(1<<u))){
    int d=abs(mid[u]-mid[picked[i-1]]);
    if(d<best){best=d;k=u;}
   }
  }
  while(busy&(1<<k))k=(k+1)%8;
  picked[i]=k;busy|=1<<k;
 }
 for(int i=1;i<m;i++){
  int id=picked[i],j=i;
  while(j&&mid[id]<mid[picked[j-1]]){picked[j]=picked[j-1];j--;}
  picked[j]=id;
 }
 if(m>1&&rand()%3==0){
  int j=rand()%(m-1),t=picked[j];picked[j]=picked[j+1];picked[j+1]=t;
 }
 return m;
}
static Net elite[8];
static void store_team(void){for(int i=0;i<8;i++)elite[i]=T[cam[i]];}
static void restore_team(void){
 for(int i=0;i<8;i++){Net*z=T+cam[i];stamp(z,-1);*z=elite[i];stamp(z,1);}
}
static void record(char*prefix,Cost a){
 measure_group();
 printf("group %d span4 %d span5 %d span6 %d span8 %d score %d ",mode,span[4],span[5],span[6],span[8],a.score);
 output(prefix,a);
}
static void solve(char*prefix,int budget){
 for(int i=1;i<=nn;i++)if(!strncmp(T[i].name,"D_DATA",6)){
  int k=T[i].name[6]-'0';if(k<0||k>7||cam[k]||T[i].count!=2||T[i].cls)exit(21);
  cam[k]=i;
 }
 for(int i=0;i<8;i++)if(!cam[i])exit(22);
 pitch=6;stage=3;mode=atoi(getenv("GROUP"));
 Cost base=cost(),cur=base,winner=base;
 if(base.conflicts)exit(28);
 record(prefix,base);store_team();
 int successes[9]={0},changes=0;
 for(int round=0;round<budget;round++){
  if(round&&round%650==0){
   restore_team();cur=winner;
   cur=slide(cur,base,base);
   if(cur.score>winner.score){winner=cur;store_team();record(prefix,cur);}
  }
  collect();measure_group();
  int m=choose(round);
  for(int j=0;j<m;j++){Net*z=T+cam[picked[j]];backup[j]=*z;stamp(z,-1);}
  lo=63+rand()%76;hi=152+rand()%128;
  if(round%4==0){lo=76+rand()%29;hi=147+rand()%58;}
  if(round%5==1){lo=62+rand()%19;hi=256+rand()%32;}
  weight=11+rand()%9;limit=m>=4?7000:29000;
  angle_fee=60+rand()%105;diag_fee=3+rand()%9;jog_fee=170;via_cost=260;
  int routed=0;
  if(m==1&&round%4==1){
   pitch=4+rand()%5;guides(busy);
   if(fanout(picked[0],&backup[0])){stamp(T+cam[picked[0]],1);routed=1;}
  }else if(assign(m,round)){
   for(int j=0;j<m;j++)reserve(slot[j],1);
   if(rand()%2)for(int j=0;j<m/2;j++){
    int k=m-1-j,t=picked[j];picked[j]=picked[k];picked[k]=t;
    t=slot[j];slot[j]=slot[k];slot[k]=t;
    static Net tmp;tmp=backup[j];backup[j]=backup[k];backup[k]=tmp;
   }
   for(int j=0;j<m;j++){
    int i=picked[j],n=cam[i];reserve(slot[j],-1);
    guides(busy);
    if(!connect(n,slot[j],lo,hi)){
     for(int u=j+1;u<m;u++)reserve(slot[u],-1);
     break;
    }
    stamp(T+n,1);routed++;busy^=1<<i;collect();
   }
  }
  if(routed==m){
   successes[m]++;
   Cost a=cost();
   int temp=(650-round%650)*5;
   if(valid(a,base)&&(a.score>cur.score||(temp&&rand()%10000<10000.*exp((a.score-cur.score)/(double)temp)))){
    cur=a;changes++;
    if(a.score>winner.score){winner=a;store_team();record(prefix,a);}
    continue;
   }
  }
  for(int j=0;j<routed;j++)stamp(T+cam[picked[j]],-1);
  for(int j=0;j<m;j++){Net*z=T+cam[picked[j]];*z=backup[j];stamp(z,1);}
 }
 restore_team();cur=slide(winner,base,base);cur=cost();
 printf("accepted %d complete",changes);
 for(int j=1;j<=8;j++)printf(" %d",successes[j]);
 printf("\n");record(prefix,cur);
}

