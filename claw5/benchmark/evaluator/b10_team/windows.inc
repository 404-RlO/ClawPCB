/* Optimise a single layer or a layer transition at a time. Keep the pads
   and the two outer vias fixed. The inner via can move only if legal. */
static int long_runs(Net*z){
 int len=0,last=0,n=0;
 for(int i=1;i<z->size;i++){
  int d=z->path[i]-z->path[i-1];
  if(z->path[i]<0||z->path[i-1]<0||d!=last)len=0;
  if(abs(d)==W-1||abs(d)==W+1){if(++len==22)n++;}
  last=d;
 }
 return n;
}
static Net saved_window;
static void windows(void){
 for(int pass=1;pass<=3;pass++){
  for(int i=0;i<tot;i++){
   int n=ord[i];Net*z=&T[n];
   if(z->count!=2||z->high||!strncmp(z->name,"USB_D",5)||!strncmp(z->name,"OC",2))continue;
   int camera=!strncmp(z->name,"D_DATA",6);
   if(!holes(z))continue;
   stamp(z,-1);
   int via[128],k=0;
   for(int j=2;j<z->size;j++)if(abs(z->path[j]-z->path[j-1])==A){
    if(k==127)exit(20);via[++k]=j;
   }
   via[0]=1;via[k+1]=z->size;
   for(int j=0;j<z->size;j++)if(z->path[j]>=0)refs_at[z->path[j]]++;
   for(int j=k-(pass!=1);j>=0;j--){
    int l=via[j],r=via[j+1+(pass!=1)]-1;
    saved_window=*z;
    if(camera){
     nsp=0;
     for(int id=0;id<8;id++)if(bus[id]!=n)trace(bus[id]);
     guide(1);
    }
    int ok=splice(n,1,l,r,pass);
    if(camera)guide(0);
    if(!ok)continue;
    int reject=long_runs(z)>long_runs(&saved_window)||diagonals(z)>diagonals(&saved_window)+9;
    Result a={0};
    if(camera){
     a=evaluate();
     if(a.cover*current.length<current.cover*a.length||a.bends>current.bends||a.steps>current.steps)reject=1;
    }
    if(reject){
     for(int u=1;u<z->size;u++)refs_at[z->path[u]]--;
     *z=saved_window;
     for(int u=1;u<z->size;u++)refs_at[z->path[u]]++;
    }else{
     if(camera)current=a;
     printf("window kept %s pass %d\n",z->name,pass);
     /* Overlapping two-layer intervals must use the new via indices. */
     if(pass!=1)break;
    }
   }
   for(int j=1;j<z->size;j++)refs_at[z->path[j]]--;
   stamp(z,1);
  }
 }
}
