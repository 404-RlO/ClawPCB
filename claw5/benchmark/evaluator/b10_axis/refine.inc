 /* With the rest of the board frozen, try each group in both directions.
    Keep branches of multi-pin nets anchored through the same pad list. */
 for(turn=1;turn<=6;turn++){
  weight=turn%2?12:15;cap=3;price=turn<=2?26:turn<=4?16:34;
  via_cost=turn%2?1700:1150;
  for(int i=tot-1;i>0;i--){int j=rand()%(i+1),k=ord[j];ord[j]=ord[i];ord[i]=k;}
  for(int i=0;i<tot;i++){
   int n=ord[i];Net *z=&T[n];
   if(z->high||!strncmp(z->name,"USB_D",5)||!strncmp(z->name,"OC",2))continue;
   int h=holes(z),b1,b2;
   int d1=stats(z,&b1);
   if(!b1&&!h)continue;
   old=*z;stamp(z,-1);
   if(z->count==2&&turn%2==0){
    Pad swap=z->pads[1];z->pads[1]=z->pads[0];z->pads[0]=swap;
   }
   route(n);
   int d2=stats(z,&b2);
   int extra=holes(z)-h;
   int qa=shape(&old),qb=shape(z);
   if(z->size && extra<=0 && d2<=d1+200 && b2<=b1+1 &&
      qb+d2+extra*350<qa+d1 && diagonals(z)<=diagonals(&old)+22){
    printf("round %d %s holes %+d bends %+d delta %.2f\n",turn,z->name,extra,b2-b1,(d2-d1)*.01);
   }else *z=old;
   stamp(z,1);
  }
 }
 {

