'use strict';
// Read the input and validate the agent's choices. No coordinate search.
const assert=require('assert/strict'),envelope=require('./envelope.cjs');
const sorted=xs=>[...xs].sort(),text=x=>typeof x==='string'&&!!x.trim();
const known=(o,k)=>Object.hasOwn(o,k),same=(a,b)=>Math.abs(a-b)<.001;
const inside=([x,y],[l,t,r,b],m=0)=>x>=l+m&&x<=r-m&&y>=t+m&&y<=b-m;
function survey(t){
 const [w,h,r]=t.size_mil;
 const pins={},parts={},fixed={},nets={},empty=[];
 for(const [ref,d]of Object.entries(t.parts)){
   parts[ref]={value:d.value,footprint:d.footprint,half:envelope(d)};
   for(const [k,n,x,y,angle,hole] of d.pads){
     const id=ref+'.'+k;
     if(!n){empty.push(id);continue}
     assert(!known(pins,id),'repeated pin number unsupported '+id);
     pins[id]={ref,n,x,y,hole};(nets[n]??=[]).push(id);
   }
   // The fixture's declared TP rule, not a placement heuristic.
   if(/^TP[1-4]$/.test(ref)){
     const k=Number(ref.slice(2))-1;
     fixed[ref]=[k<2?140:w-140,k%2?140:h-140,0];
   }
 }
 return {board:t.name,unit:t.unit,outline:[w,h,r],layers:t.layers,parts,pins,nets,fixed,empty,
    singleton:Object.keys(nets).filter(n=>nets[n].length===1)};
}
// Only guaranteed inputs are prefilled. A draft must fail validation until the lead makes the decisions.
function draft(s){
 return {method:'lead-v1',purpose:'',strategy:'',anchor:{...s.fixed},terminals:{},
   stack:Array(s.layers).fill(''),risks:[''],nets:Object.fromEntries(Object.keys(s.nets).map(n=>[n,['','']])),
   flows:[{name:'',path:[],return:[],rule:''}],roles:{},ports:[],corridors:[]};
}
function check(t,p){
 assert.equal(p.method,'lead-v1');const s=survey(t),[w,h]=s.outline;
 const who={},pads={},links={},boxes=[],areas=[];
 const {roles,anchor,terminals,nets,flows,ports,stack,risks}=p;
 assert(Object.keys(roles).length,'no modules');
 assert(text(p.purpose)&&text(p.strategy)&&risks.length&&risks.every(text),'missing purpose, strategy or uncertainty');
 assert(stack.length===t.layers&&stack.every(text),'layer plan');
 assert.deepEqual(sorted(Object.keys(nets)),sorted(Object.keys(s.nets)),'classify every net');
 for(const [n,v]of Object.entries(nets)){
   assert(Array.isArray(v)&&v.length===2&&v.every(text),'net purpose and rule '+n);links[n]=new Set();
 }
 assert(flows.length,'missing circuit paths');
 for(const f of flows){
   assert(text(f.name)&&text(f.rule)&&f.path.length>=2&&f.return.length>=1,'path and return');
   for(const id of [...f.path,...f.return])assert(known(s.pins,id),'unknown flow pin '+id);
   for(let i=1;i<f.path.length;i++){
     const a=s.pins[f.path[i-1]],b=s.pins[f.path[i]];
     assert(a.n===b.n||a.ref===b.ref,'path jumps across unrelated pins '+f.path[i-1]+' / '+f.path[i]);
   }
 }
 const validBox=b=>b.length===4&&b.every(Number.isFinite)&&b[0]>=0&&b[1]>=0&&b[2]<=w&&b[3]<=h&&b[0]<b[2]&&b[1]<b[3];
 for(const [role,v]of Object.entries(roles)){
   assert(/^[a-z][a-z0-9_]*$/.test(role)&&role!=='lead'&&v.refs.length,'bad role '+role);
   assert(v.boxes.length&&v.boxes.every(validBox)&&text(v.task),'invalid zone '+role);
   for(const ref of v.refs){assert(known(s.parts,ref)&&!known(who,ref),'bad owner '+ref);who[ref]=role}
   for(const b of v.boxes){
     for(const [other,q]of areas)if(other!==role)
       assert(b[0]>=q[2]+10||q[0]>=b[2]+10||b[1]>=q[3]+10||q[1]>=b[3]+10,'zones need 10 mil gap '+role+' / '+other);
     areas.push([role,b]);
   }
 }
 for(const [ref,v]of Object.entries(s.fixed)){
   assert(anchor[ref]?.length===3&&v.every((a,i)=>Math.abs(a-anchor[ref][i])<=(i===2?0:.5)),'fixed hole '+ref);
 }
 for(const [ref,pose]of Object.entries(anchor)){
   assert(known(s.parts,ref)&&!known(who,ref)&&pose.length===3&&pose.every(Number.isFinite)&&[0,180].includes(pose[2]),'bad anchor '+ref);
   who[ref]='lead';
   const [x,y]=pose,[u,v]=s.parts[ref].half;
   assert(Math.min(x-u,y-v,w-x-u,h-y-v)>=15,'edge '+ref);
   for(const [other,l,r,a,b]of boxes)assert(Math.abs(x-l)>=u+a+10||Math.abs(y-r)>=v+b+10,'colliding anchors '+ref+'/'+other);
   boxes.push([ref,x,y,u,v]);
 }
 assert.deepEqual(sorted(Object.keys(who)),sorted(Object.keys(s.parts)),'unassigned component');
 assert.deepEqual(sorted(Object.keys(terminals)),sorted(Object.keys(s.pins).filter(k=>who[s.pins[k].ref]==='lead')),'assign every anchor terminal');
 for(const [id,q]of Object.entries(s.pins)){
   let owner=who[q.ref],at=null;
   if(owner==='lead'){
      owner=terminals[id];
      assert(owner==='lead'||known(roles,owner),'anchor terminal owner '+id);
      const [x,y,a]=anchor[q.ref],sign=a? -1:1;
      at=[+(x+sign*q.x).toFixed(5),+(y+sign*q.y).toFixed(5)];
   }
   pads[id]={owner,net:q.n,at};links[q.n].add(owner);
 }
 const seen=[];
 for(const port of ports){
   const [n,a,b,l,x,y,width]=port;
   assert(port.length===7&&known(links,n)&&a!==b&&[a,b].every(k=>k==='lead'||known(roles,k)),'unknown port owner or net');
   assert(Number.isInteger(l)&&l>=1&&l<=t.layers&&Number.isFinite(width)&&width>=8&&[x,y].every(Number.isFinite)&&inside([x,y],[0,0,w,h],width/2+8),'bad port geometry '+n);
   for(const [m,,,z,u,v,d]of seen)if(l===z&&n!==m)assert(Math.hypot(x-u,y-v)>=(d+width)/2+8,'port conflict '+n+'/'+m);
   assert(!seen.some(([m,,,z,u,v])=>n===m&&z===l&&same(u,x)&&same(v,y)),'duplicate port '+n);
   seen.push(port);links[n].add(a);links[n].add(b);
 }
 for(const [role,v]of Object.entries(roles))assert.deepEqual(sorted(v.nets),sorted(Object.keys(links).filter(n=>links[n].has(role))),'routed net ownership '+role);
 const cross={};
 for(const [n,group]of Object.entries(links)){
   if(group.size<2)continue;
   const reached=new Set([[...group][0]]);
   for(let i=1;i<group.size;i++)for(const [net,a,b]of ports)
     if(net===n&&(reached.has(a)||reached.has(b))){reached.add(a);reached.add(b)}
   assert.equal(reached.size,group.size,'missing handoff '+n);
   cross[n]=sorted(group);
 }
 assert(p.corridors.length,'reserve shared corridors');
 for(const [n,l,rect,width,note] of p.corridors){
   assert(known(nets,n)&&validBox(rect)&&Number.isInteger(l)&&l>=1&&l<=t.layers&&Number.isFinite(width)&&width>=8&&Math.min(rect[2]-rect[0],rect[3]-rect[1])>=width&&text(note),'invalid corridor '+n);
 }
 return {pads,cross,empty:s.empty,singleton:s.singleton,fixed:s.fixed};
}
function brief(plan,g,role){
 const r=plan.roles[role],pins=Object.entries(g.pads).filter(([k,p])=>p.owner===role&&p.at);
 return ['全板策略　'+plan.strategy,'层分工　'+plan.stack.join(' / '),
 '本区包络范围 [左,上,右,下]　'+JSON.stringify(r.boxes),
 '负责的主件焊盘　'+pins.map(([id,v])=>id+' '+v.net+' '+v.at).join('，'),
 '必须命中的交接点 [网,两端负责人,层,x,y,最小线宽]，在此处放折线顶点或过孔　'+JSON.stringify(plan.ports.filter(a=>a[1]===role||a[2]===role)),
 '共享通道 [网,层,范围,保留宽度,用途]　'+JSON.stringify(plan.corridors),
 ...r.nets.map(n=>n+'　'+plan.nets[n].join(' · ')),
 ...plan.flows.map(f=>f.name+'　'+f.path.join(' → ')+'　回流 '+f.return.join('、')+'　'+f.rule),
 ...plan.risks].join('\n');
}
function review(t,p,role,m){
 const issues=[];
 const owned=Object.entries(p.terminals).filter(([,who])=>who===role).map(([pin])=>pin);
 const permitted=role==='lead'?new Set([...owned.map(id=>{const [r,k]=id.split('.');return t.parts[r].pads.find(v=>String(v[0])===k)[1]}),...p.ports.filter(v=>v[1]===role||v[2]===role).map(v=>v[0])]):new Set(p.roles[role].nets);
 for(const [net] of [...m.routes,...m.vias])if(!permitted.has(net))issues.push('net owner '+net);
 for(const [ref,[x,y]]of Object.entries(m.place)){
   const [a,b]=envelope(t.parts[ref]);
   if(!p.roles[role]?.boxes.some(r=>inside([x-a,y-b],r)&&inside([x+a,y+b],r)))issues.push('zone '+ref);
 }
 for(const [n,a,b,l,x,y,width]of p.ports){
   if(role!==a&&role!==b)continue;
   const hit=(u,v)=>same(u,x)&&same(v,y);
   const ok=m.routes.some(([k,z,d,...pts])=>k===n&&z===l&&d>=width&&pts.some(([u,v])=>hit(u,v)));
   const via=m.vias.some(([k,u,v])=>k===n&&hit(u,v))&&m.routes.some(([k,z,d,...pts])=>k===n&&d>=width&&pts.some(([u,v])=>hit(u,v)));
   if(!ok&&!via)issues.push('handoff '+[n,l,x,y,width]);
 }
 return issues;
}
module.exports={check,survey,brief,review,draft};
