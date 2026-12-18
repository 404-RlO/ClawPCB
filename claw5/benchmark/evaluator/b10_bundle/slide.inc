/* Slide long channels without adding corners. For three straight runs u,v,w
   the signed minors det(v,w), det(w,u), det(u,v) give a zero displacement.
   Vias move with the intermediate vertices. Check all occupied cells again. */
typedef struct {int d,x,y,n;} Run;
static int det(Run a,Run b){return a.x*b.y-b.x*a.y;}
static int allowed(Cost a,Cost cur,Cost base,Cost prev){
 return a.conflicts<cur.conflicts||(
    a.conflicts==cur.conflicts && a.score>cur.score && a.vias<=cur.vias &&
    a.b<=base.b && a.s<=base.s && a.t<=base.t &&
    a.length<=base.length+680 && a.diag<=base.diag+105 &&
    a.cover*prev.length>=prev.cover*a.length-5*prev.length &&
    (stage<3||a.uniform>=prev.uniform-25));
}
static Cost slide(Cost cur,Cost base,Cost prev){
 static Net best;
 for(int pass=0;pass<5;pass++){
  int before=cur.score;
  for(int i=0;i<8;i++){
   int n=cam[i];Net*z=&T[n];best=*z;stamp(z,-1);
   Run r[64];int m=0;
   for(int j=2;j<z->size;j++){
    int p=z->path[j-1],q=z->path[j],d=q-p;
    if(m&&r[m-1].d==d)r[m-1].n++;
    else{
     if(m>=64)exit(24);
     r[m++]=(Run){d,q%W-p%W,q%A/W-p%A/W,1};
    }
   }
   for(int a=0;a<m;a++)for(int b=a+1;b<m;b++)for(int c=b+1;c<m;c++){
    if(abs(r[a].d)==A||abs(r[b].d)==A||abs(r[c].d)==A)continue;
    int u=det(r[b],r[c]),v=det(r[c],r[a]),w=det(r[a],r[b]);
    if((!u&&!v&&!w))continue;
    for(int t=-8;t<=8;t++){
     if(!t||r[a].n+t*u<=0||r[b].n+t*v<=0||r[c].n+t*w<=0)continue;
     int ok=1,p=z->path[1];z->size=2;
     for(int j=0;j<m&&ok;j++){
      int len=r[j].n+t*(j==a?u:j==b?v:j==c?w:0);
      for(int k=0;k<len;k++){
       p+=r[j].d;
       if((unsigned)p>=N||p%W<3||p%W>W-4||z->size>=42000){ok=0;break;}
       Space s=area[z->cls][p];
       if(s.occ||(s.hard&&s.hard!=n)||
          (abs(r[j].d)==A&&(V[p%A].hard||V[p%A].occ))){ok=0;break;}
       z->path[z->size++]=p;
      }
     }
     if(!ok||p!=best.path[best.size-1])continue;
     Cost next=cost();
     if(allowed(next,cur,base,prev)){cur=next;best=*z;}
    }
   }
   *z=best;stamp(z,1);
  }
  if(cur.score==before)break;
 }
 return cur;
}
