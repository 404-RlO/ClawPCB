static int severity(Net*z,int *b,int *steps,int *tiny,int *length){
 *length=stats(z,b); *steps=*tiny=0;
 int last=0,prev=0,span=0,lg=0;
 for(int i=1;i<z->size;i++){
   int p=z->path[i],q=z->path[i-1],d=p-q;
   if(p<0||q<0||abs(d)==A){last=prev=span=0;continue;}
   if(last&&d!=last){
    int diag=abs(last)!=W&&abs(last)!=1;
    if(prev==d&&span<=(diag?8:12))(*steps)++;
    if(prev&&span<(diag?3:4))(*tiny)++;
    prev=last;span=0;
   }
   last=d;span++;
   if(span==22&&abs(d)!=W&&abs(d)!=1)lg++;
 }
 return 210*(*b)+255*(*steps)+170*(*tiny)+*length+3*diagonals(z)+135*lg+500*holes(z);
}
static int angle_passes(int passes){
 int changed=0;
 for(turn=1;turn<=passes;turn++){
  weight=turn%2?14:11;angle_fee=turn%3==1?112:155;
  jog_fee=turn%3==1?160:260;diag_fee=turn%3==1?6:turn%3==2?3:10;
  via_cost=turn%2?690:500;
  limit=85000;boost=0;
  for(int i=tot-1;i>0;i--){int j=rand()%(i+1),k=ord[j];ord[j]=ord[i];ord[i]=k;}
  for(int i=0;i<tot;i++){
   int n=ord[i];Net *z=&T[n];
   if(z->high||!strncmp(z->name,"USB_D",5)||!strncmp(z->name,"OC",2))continue;
   int b,s,t,l,b2,s2,t2,l2;
   int base=severity(z,&b,&s,&t,&l),h=holes(z);
   if(!b&&!h)continue;
   old=*z;stamp(z,-1);
   if(z->count==2&&turn%2==0){
    Pad swap=z->pads[1];z->pads[1]=z->pads[0];z->pads[0]=swap;
   }
   max_holes=h;route(n);
   int score=severity(z,&b2,&s2,&t2,&l2);
   if(z->size && score<base && holes(z)<=h && l2<=l+160 && b2<=b &&
      s2<=s && t2<=t && diagonals(z)<=diagonals(&old)+18){
    printf("pass %d %s bends %d steps %d length %.2f\n",turn,z->name,b2-b,s2-s,(l2-l)*.01);changed++;
   }else *z=old;
   stamp(z,1);
  }
 }
 return changed;
}
