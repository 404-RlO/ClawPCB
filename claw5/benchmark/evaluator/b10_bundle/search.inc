static int connect(int n,int x,int first,int last){
 Net*z=&T[n];
 int goal[2]={z->pads[0].p,z->pads[1].p};
 if(goal[0]/W>goal[1]/W){int t=goal[0];goal[0]=goal[1];goal[1]=t;}
 int slot=A+first*W+x;
 max_holes=1;
 z->size=0;
 for(side=0;side<2;side++){
  nt=0;gen++;attach(goal[side]);
  int p=side?A+last*W+x:slot;
  int end=walk(n,p,0,goal[side]);
  if(end<0)return 0;
  int path[2100],size=0;
  while(end!=-1){
   if(size>=2099)return 0;
   path[size++]=end/9;end=labels[end].from;
  }
  if(!side){
   z->path[z->size++]=-1;
   for(int j=0;j<size;j++)z->path[z->size++]=path[j];
   for(int j=first+1;j<=last;j++)z->path[z->size++]=A+j*W+x;
  }else for(int j=size-2;j>=0;j--)z->path[z->size++]=path[j];
 }
 return holes(z)==2;
}
static void output(char*prefix,Cost a){
 char name[200];snprintf(name,sizeof name,"%s-%d.txt",prefix,stage);
 FILE*f=fopen(name,"w");if(!f)exit(20);
 for(int i=0;i<8;i++){
  Net*z=T+cam[i];fprintf(f,"%s",z->name);
  for(int j=1;j<z->size;j++){
   int p=z->path[j];
   if(j>1&&j+1<z->size&&2*p==z->path[j-1]+z->path[j+1])continue;
   fprintf(f," %d,%d,%d",p%W,p%A/W,p/A+1);
  }fprintf(f,"\n");
 }
 fclose(f);
 printf("stage %d coverage %.2f pitch %.2f turns %d matched %d steps %d rows %d vias %d length %.2f conflicts %d\n",stage,1000.*a.cover/a.length,1000.*a.uniform/a.length,a.b,a.paired,a.s,a.align,a.vias,a.length*.01,a.conflicts);
 fflush(stdout);
}
static int lane_score[W],lanes[W];
static int select_lane(int i,int l,int h,int round,int active){
 int count=0;
 for(int x=384;x<=558;x++){
  if(!free_col(x,l,h))continue;
  int score=-abs(x-originX[i])-abs(x-goalX[i])/3+(rand()%28);
  for(int j=0;j<8;j++)if(!(active&(1<<j))&&mid[j]){
   int gap=abs(x-mid[j]);
   if(gap<=10&&gap>=4)score+=stage>=2?(gap==pitch?95:30):40;
   if(stage>=2&&gap==pitch)score+=15;
  }
  if(x==mid[i])score+=(round%3==0)?120:-30;
  if(stage==1)score+=lane_score[x];
  if(round%4==1)score+=rand()%140;
  lanes[count++]=x;
  if(count==1||score>lanes[W-1]){lanes[W-1]=score;lanes[W-2]=x;}
 }
 if(!count)return -1;
 if(round%5==4)return lanes[rand()%count];
 return lanes[W-2];
}
static void plan(void){
 /* Locate strips for parallel vertical tracks by offsetting a common
    centreline, checking the complete swept section against frozen copper. */
 for(int x=384;x<=558;x++)if(free_col(x,lo,hi)){
  int a=x,b=x;
  while(a>380&&free_col(a-1,lo,hi))a--;
  while(b<565&&free_col(b+1,lo,hi))b++;
  int size=1+(b-a)/pitch;
  lane_score[x]=size*7+((x-a)%pitch==0?24:0);
 }
}
static void solve(char*prefix,int budget){
 for(int i=1;i<=nn;i++)if(!strncmp(T[i].name,"D_DATA",6)){
  int k=T[i].name[6]-'0';if(k<0||k>7||cam[k]||T[i].count!=2)exit(21);
  cam[k]=i;originX[k]=T[i].pads[0].p%W;goalX[k]=T[i].pads[1].p%W;
 }
 for(int i=0;i<8;i++)if(!cam[i])exit(22);
 pitch=6;
 Cost base=cost();output(prefix,base);
 for(stage=1;stage<=3;stage++){
  Cost cur=cost(),prev=cur;
  int accepted=0;
  for(int round=0;round<budget;round++){
   int ids[8],m=round%10<6?1:round%10<9?2:3;
   int i=rand()%8;
   ids[0]=i;
   if(cur.conflicts||base.vias>16&&cur.vias>16){
    for(int j=0;j<8;j++){
     Net*z=T+cam[j];if(holes(z)>2 && round%4==1)ids[0]=j;
     for(int u=1;u<z->size;u++){
      int p=z->path[u];if(area[0][p].hard==-1)ids[0]=j;
     }
    }
   }
   i=ids[0];busy=1<<i;
   for(int j=1;j<m;j++){
    int k=rand()%8;
    if(j==1&&round%2)k=i^1;
    while(busy&(1<<k))k=(k+1)%8;
    ids[j]=k;busy|=1<<k;
   }
   collect();
   for(int j=0;j<m;j++){int n=cam[ids[j]];backup[j]=T[n];stamp(T+n,-1);}
   lo=83+rand()%70;hi=158+rand()%67;
   if(stage==1){memset(lane_score,0,sizeof(lane_score));plan();}
   weight=10+rand()%10;limit=33000;
   angle_fee=60+rand()%65;diag_fee=4+rand()%10;jog_fee=165;
   via_cost=stage==3?295:120;
   int routed=0;
   for(int j=0;j<m;j++){
    int k=ids[j],n=cam[k];
    guides(busy);
    int x=select_lane(k,lo,hi,round,busy);
    if(x<0||!connect(n,x,lo,hi))break;
    stamp(T+n,1);routed++;busy^=1<<k;collect();
   }
   if(routed==m){
    Cost a=cost();
    if(allowed(a,cur,base,prev)){       cur=a;accepted++;continue;
    }
   }
   for(int j=0;j<routed;j++)stamp(T+cam[ids[j]],-1);
   for(int j=0;j<m;j++){int n=cam[ids[j]];T[n]=backup[j];stamp(T+n,1);}
  }
  cur=slide(cur,base,prev);printf("accepted %d ",accepted);output(prefix,cur);
  if(cur.conflicts)exit(23);
 }
}
