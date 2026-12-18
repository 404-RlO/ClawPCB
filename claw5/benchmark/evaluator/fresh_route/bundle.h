/* Ordered lanes on the fine routing grid. Inject after the grid router's stats().
 * Read the current neighbouring tracks whenever a bus member is ripped up.
 * No pad, pin assignment or design rule is changed. */
static int along(int n,int p){
 return guide[n].axis ? p%A/W : p%W;
}
static int across(int n,int p){
 return guide[n].axis ? p%W : p%A/W;
}
/* Only credit ordered, same-layer parallel runs. Ignore single-cell neighbours. */
static int shared(int a, Net *u,int b,Net *v){
 int total=0;
 for(int i=1;i<u->size;){
  int p=u->path[i-1],q=u->path[i++];
  if(p<0||q<0||abs(q-p)!=(guide[a].axis?W:1))continue;
  int d=q-p;
  while(i<u->size && u->path[i]>=0 && u->path[i]-q==d)q=u->path[i++];
  if(abs(along(a,p)-along(a,q))<10)continue;
  for(int j=1;j<v->size;){
   int s=v->path[j-1],t=v->path[j++];
   if(s<0||t<0||s/A!=p/A||abs(t-s)!=abs(d))continue;
   int step=t-s;
   while(j<v->size && v->path[j]>=0 && v->path[j]-t==step)t=v->path[j++];
   int gap=across(b,s)-across(a,p);
   if(gap<bundle_pitch || gap>bundle_pitch*2)continue;
   int lo=fmax(guide[a].lo,fmax(fmin(along(a,p),along(a,q)),fmin(along(b,s),along(b,t))));
   int hi=fmin(guide[a].hi,fmin(fmax(along(a,p),along(a,q)),fmax(along(b,s),along(b,t))));
   if(hi-lo>=10)total+=hi-lo;
  }
 }
 return total;
}
/* Resolve the planned lane against its neighbours' actual copper, including
 * any legal detours. No encouragement to squeeze below the preferred pitch. */
static void neighbours(int n){
 memset(ribbon,0,sizeof ribbon);
 for(int k=1;k<=nn;k++){
  int sign=guide[n].next==k?-1:guide[k].next==n?1:0;
  if(!sign)continue;
  Net *z=&T[k];
  for(int j=1;j<z->size;j++){
   int p=z->path[j],q=z->path[j-1];
   if(p<0||q<0||abs(p-q)!=(guide[n].axis?W:1))continue;
   int t=along(n,p);
   if(t<guide[n].lo||t>guide[n].hi)continue;
   for(int d=bundle_pitch;d<=bundle_pitch*2;d++){
    int v=across(n,p)+sign*d;
    if(v<0||v>=(guide[n].axis?W:H))continue;
    int r=p+sign*d*(guide[n].axis?1:W);
    int val=(d==bundle_pitch)?6:4;
    if(val>ribbon[r])ribbon[r]=val;
   }
  }
 }
}
static int support(int n,Net *z){
 int m=guide[n].next;
 int score=m?shared(n,z,m,&T[m]):0;
 for(int k=1;k<=nn;k++)if(guide[k].next==n)score+=shared(k,&T[k],n,z);
 return score;
}
