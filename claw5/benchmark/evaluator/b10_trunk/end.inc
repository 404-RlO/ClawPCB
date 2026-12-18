/* Re-route just one fanout. Keep the opposite fanout and the common
   cross section intact. A diagonal splice can move the trunk entrance. */
static int fanout(int id,Net*old){
 int n=cam[id];Net*z=T+n;int sign=(old->path[1]%A/W<old->path[old->size-1]%A/W)?1:-1;
 int k=0,size=0,best=0;
 for(int j=2;j<old->size;j++){
  int p=old->path[j],q=old->path[j-1];
  if(p>=A&&p-q==W*sign)size++;else size=0;
  if(size>best){k=j;best=size;}
 }
 if(best<50)return 0;
 side=rand()%2;int dir=side?sign:-sign;
 int end=dir>0?k:k-best;
 int goal=old->path[dir>0?old->size-1:1],step=side?W:-W;
 int advance=rand()%35-11;
 if(rand()%3==0)advance=rand()%(best-22);
 int anchor=end-dir*advance;
 if(advance<0)anchor=end;
 z->size=1;z->path[0]=-1;
 for(int j=dir>0?1:old->size-1;j!=anchor;j+=dir)z->path[z->size++]=old->path[j];
 int p=old->path[anchor];z->path[z->size++]=p;
 for(int j=advance;j<0;j++){
  p+=step;if(area[0][p].hard||area[0][p].occ)return 0;
  z->path[z->size++]=p;
 }
 hi=lo=p%A/W;
 max_holes=1;nt=0;gen++;attach(goal);
 int tail=walk(n,p,0,goal);
 if(tail<0)return 0;
 int path[2050],sz=0;
 while(tail!=-1){
  if(sz>=2049)return 0;
  path[sz++]=tail/9;tail=labels[tail].from;
 }
 for(int j=sz-2;j>=0;j--)z->path[z->size++]=path[j];
 return holes(z)==holes(old);
}

