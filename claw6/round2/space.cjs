const {parts,mm}=require('./read.cjs'),{pos,rot,obj}=require('./check.cjs');
const boxes={},ref=require('./before.json').devicePairs;
function pts(path){
 if(Array.isArray(path[0]))return path.flatMap(pts);
 let a=[],[k,x,y,w,h,t]=path;
 if(k=='CIRCLE')return [[x-w,y-w],[x+w,y+w]];
 if(k=='R')return [[0,0],[w,0],[0,-h],[w,-h]].map(p=>rot(p,t||0)).map(([u,v])=>[x+u,y+v]);
 for(let i=0;i<path.length;){
 if(path[i]=='L'){i++;continue}
 if(path[i]=='ARC'){
 let [ax,ay]=a.at(-1),theta=path[i+1]*Math.PI/180,X=path[i+2],Y=path[i+3],b=0.5/Math.tan(theta/2),cx=(ax+X)/2-(Y-ay)*b,cy=(ay+Y)/2+(X-ax)*b;
 for(let j=1;j<60;j++){let q=j*theta/60;a.push([cx+(ax-cx)*Math.cos(q)-(ay-cy)*Math.sin(q),cy+(ax-cx)*Math.sin(q)+(ay-cy)*Math.cos(q)])}
 i+=2;
 }
 if(!Number.isFinite(path[i])||!Number.isFinite(path[i+1]))break;
 a.push(path.slice(i,i+2));i+=2
 }return a
}
for(let [r,[x,y,t]] of Object.entries(pos)){
 let rows=parts[r].fp.rows,c=rows.find(([h])=>h.type=='CANVAS')[1],ps=[];
 for(let [h,p] of rows)if((h.type=='POLY'&&[3,4,13,14,48].includes(p.layerId))||(h.type=='FILL'&&([3,12,13].includes(p.layerId)||r=='U19'&&[49,50,51].includes(p.layerId)))){
 let radius=p.layerId==48?0:(p.width||0)/2;
 for(let [u,v] of pts(p.path))for(let d of [-radius,radius]){
 let [dx,dy]=rot([mm(u+d-c.originX),mm(v+d-c.originY)],t);ps.push([x+dx,y+dy])
 }}
 for(let p of obj)if(p.kind=='pad'&&p.id.startsWith(r+'.'))ps.push(p.box.slice(0,2),p.box.slice(2));
 let xx=ps.map(a=>a[0]),yy=ps.map(a=>a[1]);
 boxes[r]=[Math.min(...xx),Math.min(...yy),Math.max(...xx),Math.max(...yy)].map(v=>+v.toFixed(4));
}
let flags=[],keys=Object.keys(boxes);
for(let [i,r] of keys.entries())for(let s of keys.slice(i+1)){
 let [x,y,X,Y]=boxes[r],[u,v,U,V]=boxes[s],dx=Math.max(x-U,u-X),dy=Math.max(y-V,v-Y);
 if(Math.hypot(Math.max(0,dx),Math.max(0,dy))<.2032)flags.push([r,s,+dx.toFixed(3),+dy.toFixed(3)])
}
const has=(arr,r,s)=>arr.some(([a,b])=>a==r&&b==s||a==s&&b==r);
if(require.main===module){console.log(flags.length,'spacing risks; dx,dy = axis gaps in mm, negative means overlap');console.log(flags.map(a=>a.join(' ')).join('\n'));console.log('new vs original',flags.filter(([a,b])=>!has(ref,a,b)).map(a=>a.slice(0,2).join('-')))}
module.exports={boxes,flags,has};


