/* Vary lengths of up to three segments, keeping both physical pins fixed.
   Deleting a leg is legal only when the remaining tangents meet at <=45 deg.
   Insert a candidate tangent at a via so that the fanout can change topology. */
static void relax(char*prefix,Cost base,int budget){
 Cost win=base,cur=base;
 store_team();record(prefix,base);
 int accepts=0,i=0; Net*active=NULL;
 for(int t=0;t<budget;t++){
  if(t%100==0||t%160000==0){
   if(active)stamp(active,1);
   if(t&&t%160000==0){restore_team();cur=win;}
   i=rand()%8;active=T+cam[i];stamp(active,-1);
  }
  int n=cam[i];Net*z=&T[n];Run r[64];int m=0;
  for(int j=2;j<z->size;j++){
   int p=z->path[j-1],q=z->path[j],d=q-p;
   if(m&&r[m-1].d==d)r[m-1].n++;
   else{if(m>=60)exit(26);r[m++]=(Run){d,q%W-p%W,q%A/W-p%A/W,1};}
  }
  int a=rand()%m,b=rand()%m,c=rand()%m;
  if(t%3==0){
   int v=rand()%m;if(abs(r[v].d)!=A)continue;
   int j=v+(rand()%2),p=j==v?j-1:j;
   int k=(heading(r[p].d)+(rand()%2?1:7))%8;
   int dx[]={1,1,0,-1,-1,-1,0,1},dy[]={0,1,1,1,0,-1,-1,-1};
   memmove(r+j+1,r+j,(m-j)*sizeof(Run));m++;
   r[j]=(Run){off[k],dx[k],dy[k],0};
   a=j;b=rand()%m;c=rand()%m;
  }
  if(a==b||a==c||b==c||abs(r[a].d)==A||abs(r[b].d)==A||abs(r[c].d)==A)continue;
  int u=det(r[b],r[c]),v=det(r[c],r[a]),w=det(r[a],r[b]);
  if(!u&&!v&&!w)continue;
  if(!(u%2)&&!(v%2)&&!(w%2)){u/=2;v/=2;w/=2;}
  int shift=1+rand()%(t%5?3:10);
  if(rand()%2)shift=-shift;
  if(t%7==0&&u)shift=-r[a].n/u;
  if(!shift)continue;
  r[a].n+=u*shift;r[b].n+=v*shift;r[c].n+=w*shift;
  if(r[a].n<0||r[b].n<0||r[c].n<0)continue;
  int prev=-1,ok=1;
  for(int j=0;j<m;j++){
   if(!r[j].n)continue;
   if(abs(r[j].d)==A){prev=-1;continue;}
   int k=heading(r[j].d);
   if(prev>=0&&(k-prev+9)%8>2){ok=0;break;}
   prev=k;
  }
  if(!ok)continue;
  /* Restrict occupancy edits to the active net's local stencils. */
  int count=z->size;
  int path[2100];if(count>=2100)exit(27);
  memcpy(path,z->path,count*sizeof(int));
  int p=path[1];z->size=2;
  for(int j=0;j<m&&ok;j++)for(int k=0;k<r[j].n;k++){
   p+=r[j].d;
   if((unsigned)p>=N||z->size>=2000){ok=0;break;}
   Space s=area[0][p];
   if(s.occ||(s.hard&&s.hard!=n)||(abs(r[j].d)==A&&(V[p%A].hard||V[p%A].occ))){ok=0;break;}
   z->path[z->size++]=p;
  }
  if(ok&&p==path[count-1]){
   Cost next=cost();double temp=5.+(160000-t%160000)*(variant==1?.018:.010);
   if(valid(next,base)&&(next.score>=cur.score||rand()%10000<10000.*exp((next.score-cur.score)/temp))){
    cur=next;accepts++;
    if(next.score>win.score&&span[6]>=204&&span[8]>=156&&next.align>=14&&next.s==0&&coverage()>=.75615&&next.b<56){
      win=cur;store_team();record(prefix,win);
    }
    continue;
   }
  }
  memcpy(z->path,path,count*sizeof(int));z->size=count;
 }
 if(active)stamp(active,1);restore_team();cur=cost();printf("accepted %d\n",accepts);record(prefix,cur);
}
