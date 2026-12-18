/* A path is serialized from the prior tree to a new pin. Rebuild between
   anchors only. A branch root may slide along the already connected tree.
   Never detach later fan-out nodes or discard pad centres. */
static unsigned short refs_at[N];
static int anchored(int p,Net*z){
 if(refs_at[p]>1)return 1;
 for(int j=0;j<z->count;j++)
  if(p==z->pads[j].p||(z->pads[j].t&&p==z->pads[j].p+A))return 1;
 return 0;
}
static Net before,after;
static int splice(int n,int first,int left,int right,int pass){
 Net*z=&T[n];int *v=z->path;
 int root=v[left],start=v[right];
 if(right-left<3||root==start)return 0;
 before.size=right-left+2;before.path[0]=-1;
 memcpy(before.path+1,v+left,(right-left+1)*sizeof(int));
 int b,s,t,l,b2,s2,t2,l2;
 int cost=severity(&before,&b,&s,&t,&l),h=holes(&before);
 if(!b&&!h)return 0;
 nt=0;gen++;
 for(int i=1;i<z->size;i++){
  if(v[i]<0)continue;
  if((i<left||i>right)&&v[i]!=start)C[v[i]].hist=gen;
  if((i<=left||i>right)&&v[i-1]>=0&&abs(v[i]-v[i-1])==A){
   for(int k=0;k<cnt[2];k++){int u=v[i]%A+ix[2][k];if((unsigned)u<A)V[u].own=gen;}
  }
 }
 int movable=0;
 if(left==first&&first>1){
  for(int i=1;i<first;i++)if(v[i]==root)movable=1;
 }
 if(movable){
  for(int i=1;i<first;i++)if(v[i]>=0&&v[i]!=start)attach(v[i]);
 }
 attach(root);
 weight=movable?(pass==1?3:pass==2?0:9):pass==1?13:pass==2?10:16;
 angle_fee=pass==1?130:pass==2?190:98;
 diag_fee=pass==1?3:pass==2?1:7;
 jog_fee=205;boost=0;max_holes=h;limit=pass==2?65000:42000;
 via_cost=pass==2?180:320;
 int end=walk(n,start,0,root);
 if(end<0)return 0;
 after.size=1;after.path[0]=-1;
 while(end!=-1){
  if(after.size>=41999)return 0;
  after.path[after.size++]=end/9;
  end=labels[end].from;
 }
 int delta=after.size-before.size;
 if(z->size+delta>41990)return 0;
 int proposed=severity(&after,&b2,&s2,&t2,&l2);
 if(b2>b||s2>s||t2>t||proposed>=cost||
    l2>l+100||diagonals(&after)>diagonals(&before)+16)return 0;
 /* Verify the joins too. A subpath that would create a right turn
    directly inside a branch cannot be accepted. */
 old=*z;
 memmove(v+right+1+delta,v+right+1,(z->size-right-1)*sizeof(int));
 memcpy(v+left,after.path+1,(after.size-1)*sizeof(int));
 z->size+=delta;
 if(shape(z)-9*diagonals(z)>shape(&old)-9*diagonals(&old)){
   *z=old;return 0;
 }
 for(int i=1;i<before.size;i++)refs_at[before.path[i]]--;
 for(int i=1;i<after.size;i++)refs_at[after.path[i]]++;
 printf("branch %s %d movable %d bends %+d steps %+d length %.2f\n",z->name,pass,movable,b2-b,s2-s,(l2-l)*.01);
 return 1;
}
static void branches(void){
 for(int pass=1;pass<=3;pass++){
  for(int i=0;i<tot;i++){
   int n=ord[i];Net*z=&T[n];
   if(z->high||!strncmp(z->name,"USB_D",5)||!strncmp(z->name,"OC",2)||
      !strncmp(z->name,"D_DATA",6)||z->count<3)continue;
   stamp(z,-1);
   for(int j=0;j<z->size;j++)if(z->path[j]>=0)refs_at[z->path[j]]++;
   for(int last=z->size-1;last>0;){
    int first=last;while(first>0&&z->path[first-1]>=0)first--;
    for(int r=last;r>first;){
     int l=r-1;
     while(l>first&&!anchored(z->path[l],z))l--;
     splice(n,first,l,r,pass);
     r=l;
    }
    last=first-2;
   }
   for(int j=0;j<z->size;j++)if(z->path[j]>=0)refs_at[z->path[j]]--;
   stamp(z,1);
  }
 }
}
