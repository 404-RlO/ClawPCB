static int diagonals(Net* z){
 int d=0;
 for(int i=1;i<z->size;i++){
  int p=z->path[i],q=z->path[i-1];
  if(p>=0&&q>=0&&(abs(p-q)==W+1||abs(p-q)==W-1))d++;
 }
 return d;
}
static int shape(Net* z){
 int last=0,prior=0,len=0,score=0;
 for(int i=1;i<z->size;i++){
  int p=z->path[i],q=z->path[i-1];
  if(p<0||q<0||abs(p-q)==A){last=prior=len=0;continue;}
  int d=p-q;
  if(last&&d!=last){
   int diag=abs(last)!=W&&abs(last)!=1;
   score+=145;
   if(prior==d&&len<=(diag?8:12))score+=138;
   if(prior&&len<(diag?3:4))score+=125;
   if(diag==(abs(d)!=W&&abs(d)!=1))score+=5000;
   prior=last;len=0;
  }
  last=d;len++;
 }
 return score+diagonals(z)*9;
}
