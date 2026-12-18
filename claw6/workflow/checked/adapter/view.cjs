'use strict';
const fs=require('fs'),p=require('path'),cp=require('child_process');
const read=f=>JSON.parse(fs.readFileSync(f,'utf8').replace(/^\uFEFF/,''));
const task=read('input/task.json'),plan=fs.existsSync('plan.json')?read('plan.json'):null;
const envelope=require('../tool/envelope.cjs');
function dist(P,A,B){
 const dx=B[0]-A[0],dy=B[1]-A[1],x=P[0]-A[0],y=P[1]-A[1];
 const t=Math.max(0,Math.min(1,(x*dx+y*dy)/(dx*dx+dy*dy||1)));
 return Math.hypot(x-dx*t,y-dy*t);
}
function cross(a,b,c){return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])}
function gap(a,b,c,d){
 if(cross(a,b,c)*cross(a,b,d)<0&&cross(c,d,a)*cross(c,d,b)<0)return 0;
 return Math.min(dist(a,c,d),dist(b,c,d),dist(c,a,b),dist(d,a,b))
}
function view(m,name,area=[]){
 if(!name.startsWith('lead-')&&name!=='first'){
   const bus=read('public.json');
   m={...m,routes:m.routes.concat(bus.routes),vias:m.vias.concat(bus.vias)};
 }
 const [W,H]=task.size_mil,[ox,oy,X,Y]=area.length?area:[0,0,W,H];
 const scale=Math.min(1460/(X-ox),1020/(Y-oy)),draw=[],items=[],boxes=[],issues=[];
 const emit=(op,c,x,y,u,v,w=1,s='')=>draw.push([op,c,25+(x-ox)*scale,25+(y-oy)*scale,25+(u-ox)*scale,25+(v-oy)*scale,w,s]);
 const label=(s,x,y,c='d9e7ef',size=11)=>emit('text',c,x,y,x,y,size,s);
 for(let i=0;i<=W;i+=50){emit('line','223648',i,0,i,H);if(i>=ox&&i<=X)label(i,i,oy,'799eb9')}
 for(let i=0;i<=H;i+=50){emit('line','223648',0,i,W,i);if(i>=oy&&i<=Y)label(i,ox,i,'799eb9')}
 emit('box','d9e7ef',0,H,W,0,2);
 for(const [name,h] of Object.entries(task.permanent)){const [x,y]=h.center; if(h.pad)emit('line','8d8f92',x,y,x,y,h.pad[0]*scale);label(name,x,y)}
 for(let [ref,[x,y,t]] of Object.entries({...plan.anchor,...m.place})){
  const d=task.parts[ref],[w,h]=envelope(d),sign=t===180?-1:1;
  if(Math.min(x-w,y-h,W-x-w,H-y-h)<14.999)issues.push('edge '+ref);
  for(const [r,u,v,a,b] of boxes)if(Math.abs(u-x)<w+a+9.999&&Math.abs(v-y)<h+b+9.999)issues.push('body '+r+'/'+ref);
  boxes.push([ref,x,y,w,h]);emit('box','486d77',x-w,y+h,x+w,y-h);
  for(let [k,n,u,v,angle,hole,[kind,a,b]] of d.pads){
   const px=x+sign*u,py=y+sign*v;
   if(kind==='POLY'){a=110;b=71}
   if(angle%180)[a,b]=[b,a];
   const l=px-a/2,r=px+a/2,top=py-b/2,bt=py+b/2;
   emit('rect',!n?'536475':n==='GND'?'539b88':'e4c18a',l,bt,r,top);
   const corners=[[l,top],[l,bt],[r,bt],[r,top]];
   items.push({id:ref+'.'+k,n,layer:hole?0:1,r:0,pad:true,edges:corners.map((p,i)=>[p,corners[(i+1)%4]]),rect:[l,top,r,bt]});
  }
 }
 for(const [i,[n,layer,width,...pts]] of m.routes.entries())for(let j=1;j<pts.length;j++){
   const [a,b]=[pts[j-1],pts[j]],dx=Math.abs(b[0]-a[0]),dy=Math.abs(b[1]-a[1]);
   if(Math.min(dx,dy,Math.abs(dx-dy))>.01)issues.push('angle '+i+'.'+j);
   emit('line',['','fa8054','4cb8fa','9b80df','e891ca'][layer],...a,...b,width*scale);
   items.push({n,id:'line'+i+'.'+j,layer,r:width/2,edges:[[a,b]]});
 }
 for(const [n,x,y]of m.vias){
   emit('line','ffe59d',x,y,x,y,task.limits.via*scale);emit('line','091525',x,y,x,y,task.limits.drill*scale);
   items.push({n,id:'via@'+x+','+y,layer:0,r:task.limits.via/2,edges:[[[x,y],[x,y]]]});
 }
 for(const [i,a] of items.entries())for(const b of items.slice(i+1)){
   if(a.n===b.n||a.pad&&b.pad||a.layer&&b.layer&&a.layer!==b.layer)continue;
   let g=Infinity;
   for(const [s,t]of a.edges)for(const [u,v] of b.edges)g=Math.min(g,gap(s,t,u,v));
   if(a.rect){let [l,t,r,bt]=a.rect;for(const [x,y]of b.edges[0])if(x>=l&&x<=r&&y>=t&&y<=bt)g=0}
   g-=a.r+b.r;
   if(g<task.limits.clearance-.001)issues.push([a.id,a.n,b.id,b.n,g.toFixed(3)].join(' '));
 }
 for(const [r,x,y,w,h] of boxes)label(r,x,y);
 const file='panels/'+name;
 fs.mkdirSync('panels',{recursive:true});
 fs.writeFileSync(file+'.json',JSON.stringify({width:Math.ceil((X-ox)*scale)+50,height:Math.ceil((Y-oy)*scale)+50,draw}));
 cp.execFileSync('powershell.exe',['-NoProfile','-ExecutionPolicy','Bypass','-File',p.join(__dirname,'../tool/draw.ps1'),file],{windowsHide:true});
 console.log(file+'.png',issues);
 return issues;
}
if(require.main===module){
 const [role,stage,...box]=process.argv.slice(2);
 if((!plan.roles[role]&&role!=='lead')||!/^[a-z0-9_-]+$/i.test(stage)||![0,4].includes(box.length))throw Error('role stage [x0 y0 x1 y1]');
 const f='modules/'+role+'.json';
 const m=fs.existsSync(f)?read(f):{place:{},routes:[],vias:[]};
 view(m,role+'-'+stage,box.map(Number));
 if(plan.method&&fs.existsSync(f))console.log('role checks',require('../tool/planning.cjs').review(task,plan,role,m));
}
module.exports={view,read,task,plan,envelope};

