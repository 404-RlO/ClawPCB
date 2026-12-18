const fs=require('fs'),parts=require('./parts.json'),spec=require('./rules/LQ14F-B10-routing.json');
const read=n=>JSON.parse(fs.readFileSync('modules/'+n+'.json','utf8').replace(/^\uFEFF/,''));
const names=require.main===module||process.argv[1]?.endsWith("export.cjs")?process.argv.slice(2):[],mods=Object.fromEntries((names.length?names:fs.readdirSync('modules').filter(f=>f.endsWith('.json')).map(f=>f.slice(0,-5))).map(n=>[n,read(n)]));
const pos={},owner={},obj=[],issues=[],nets=new Set(Object.values(parts).flatMap(p=>p.pads.map(a=>a[1])).filter(Boolean)),lengths={};
for(let [r,p] of Object.entries(parts))if(p.fixed){pos[r]=p.fixed;owner[r]='fixed'}
for(let [m,d] of Object.entries(mods))for(let [r,v] of Object.entries(d.place)){
 if(!parts[r]||pos[r]||v.length!=3||!v.every(Number.isFinite)||v[2]%90)throw Error('invalid or duplicate '+r);
 pos[r]=v;owner[r]=m
}
const rot=([x,y],a)=>[[x,y],[-y,x],[-x,-y],[y,-x]][((a/90)%4+4)%4];
function put(id,n,l,a,b,r,w=0,h=0,kind='line'){
 if((kind!='pad'&&!nets.has(n))||![...a,...b,r,w,h].every(Number.isFinite)||![1,2,3].includes(l))throw Error(id+' '+n);
 const box=[Math.min(a[0],b[0])-w/2-r,Math.min(a[1],b[1])-h/2-r,Math.max(a[0],b[0])+w/2+r,Math.max(a[1],b[1])+h/2+r];
 if(box[0]<0||box[1]<0||box[2]>100||box[3]>60)issues.push('outside '+id)
 obj.push({id,n,l,a,b,r,w,h,kind,box,root:obj.length})
}
for(let [ref,[x,y,t]] of Object.entries(pos))for(let [pin,n,u,v,w,h,d,l,s] of parts[ref].pads){
 let [dx,dy]=rot([u,v],t),a=[x+dx,y+dy],b=a,rad=0;
 if((t+d)%180)[w,h]=[h,w];
 if(s!='RECT'){rad=Math.min(w,h)/2;let p=w/2-rad,q=h/2-rad;a=[a[0]-p,a[1]-q];b=[b[0]+p,b[1]+q];w=h=0}
 put(ref+'.'+pin,n,l==12?3:l,a,b,rad,w,h,'pad')
}
for(let [m,d] of Object.entries(mods)){
 d.routes.forEach(([n,l,...points],i)=>{
 if(points.length<2||![1,2].includes(l))throw Error(m+i);
 for(let j=1;j<points.length;j++){let a=points[j-1],b=points[j],id=m+'#'+i+'.'+j,dx=Math.abs(a[0]-b[0]),dy=Math.abs(a[1]-b[1]);
 if(dx+dy<1e-6||Math.min(dx,dy,Math.abs(dx-dy))>0.001)issues.push('angle '+id+' '+n+' '+a+' '+b);
 lengths[n]=(lengths[n]||0)+Math.hypot(dx,dy);
 put(id,n,l,a,b,(spec.widths_mil[n]||spec.default_width_mil)*.0127)
 }});
 d.vias.forEach(([n,x,y],i)=>put(m+'@'+i,n,3,[x,y],[x,y],.3175,0,0,'via'))
}
function pt([x,y],[a,b],[c,d]){
 let u=c-a,v=d-b,t=Math.max(0,Math.min(1,((x-a)*u+(y-b)*v)/(u*u+v*v||1)));
 return Math.hypot(x-a-u*t,y-b-v*t)
}
const cross=([x,y],[u,v],[a,b])=>(u-x)*(b-y)-(v-y)*(a-x);
function dist(a,b,c,d){
 if(cross(a,b,c)*cross(a,b,d)<=0&&cross(c,d,a)*cross(c,d,b)<=0&&Math.max(Math.min(a[0],b[0]),Math.min(c[0],d[0]))<=Math.min(Math.max(a[0],b[0]),Math.max(c[0],d[0]))&&Math.max(Math.min(a[1],b[1]),Math.min(c[1],d[1]))<=Math.min(Math.max(a[1],b[1]),Math.max(c[1],d[1])))return 0;
 return Math.min(pt(a,c,d),pt(b,c,d),pt(c,a,b),pt(d,a,b))
}
function gap(p,q){
 if(!p.w&&!q.w)return dist(p.a,p.b,q.a,q.b)-p.r-q.r;
 if(!p.w)return gap(q,p);
 let [x,y,X,Y]=p.box,[u,v,U,V]=q.box;
 if(q.w)return Math.hypot(Math.max(0,u-X,x-U),Math.max(0,v-Y,y-V));
 if(q.a[0]>=x&&q.a[0]<=X&&q.a[1]>=y&&q.a[1]<=Y)return -q.r;
 let c=[[x,y],[x,Y],[X,Y],[X,y]];
 return Math.min(...c.map((a,i)=>dist(a,c[(i+1)%4],q.a,q.b)))-q.r
}
const root=i=>obj[i].root==i?i:(obj[i].root=root(obj[i].root));
for(let i=0;i<obj.length;i++)for(let j=0;j<i;j++){
 let p=obj[i],q=obj[j];if(!(p.l&q.l))continue;
 let [x,y,X,Y]=p.box,[u,v,U,V]=q.box;if(Math.max(u-X,x-U,v-Y,y-V)>.204)continue;
 let g=gap(p,q);
 if(p.n&&p.n==q.n){if(g<=1e-6)obj[root(i)].root=root(j);continue}
 if(g<(p.kind=='via'||q.kind=='via'?.2032:.1778)-.00001)issues.push([g.toFixed(4),p.id,p.n,p.a,q.id,q.n,q.a].join(' '))
}
let report={};for(let n of nets){
 let groups={};obj.forEach((o,i)=>{if(o.n==n){let a=groups[root(i)]??=[];if(o.kind=='pad')a.push(o.id)}});
 let islands=Object.values(groups),pins=islands.flat().length,total=Object.values(parts).flatMap(p=>p.pads).filter(a=>a[1]==n).length;
 report[n]={pins,total,islands,complete:pins==total&&islands.length==1&&total>1,mm:+(lengths[n]||0).toFixed(5)}
}
let pairs=spec.match_groups.map(({nets:[a,b]})=>({a,b,connected:report[a].complete&&report[b].complete,skewMil:lengths[a]&&lengths[b]?+(Math.abs(lengths[a]-lengths[b])/.0254).toFixed(4):null}));
const summary={placed:Object.keys(pos).length,missing:Object.keys(parts).filter(r=>!pos[r]),segments:obj.filter(o=>o.kind=='line').length,vias:obj.filter(o=>o.kind=='via').length,nets:nets.size,connected:Object.values(report).filter(t=>t.complete).length,remaining:Object.values(report).reduce((s,t)=>s+Math.max(0,t.islands.filter(a=>a.length).length-1+t.total-t.pins),0),issues:issues.length,pairs};
if(require.main==module){console.log(summary);console.log(issues.join('\n'));console.log('Open nets with tracks',Object.keys(report).filter(n=>!report[n].complete&&report[n].mm));}
module.exports={summary,issues,report,obj,mods,pos,owner,rot,parts,spec}


