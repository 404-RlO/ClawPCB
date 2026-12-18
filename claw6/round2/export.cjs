// Mechanical translation only. All trace vertices and via positions come from modules/.
const fs=require('fs'),{parts,raw,rows,hash}=require('./read.cjs'),{summary,issues,report,obj,pos,owner,mods,spec}=require('./check.cjs');
if(require('./space.cjs').flags.length)throw Error('Check device spacing with node space.cjs');
if(summary.missing.length||summary.issues)throw Error(JSON.stringify({issues,missing:summary.missing}));
const byId=Object.fromEntries(Object.entries(parts).map(([r,{id}])=>[id,r]));
const [ox,oy]=[rows[1][1].originX,rows[1][1].originY],X=x=>+(ox+x/.0254).toFixed(5),Y=y=>+(oy+y/.0254).toFixed(5);
let out=raw.slice(0,raw.length-rows.length),ticket=Math.max(...rows.map(([h])=>h.ticket));
const add=(h,p)=>out.push(JSON.stringify(h)+'||'+JSON.stringify(p));
for(let [h,p] of rows.slice(0,-1)){
 if(h.type=='COMPONENT'&&!p.locked){let [x,y,angle]=pos[byId[h.id]];p={...p,x:X(x),y:Y(y),angle}}
 if(h.type=='ATTR'&&owner[byId[p.parentId]]!='fixed'){let [x,y]=pos[byId[p.parentId]];p={...p,x:X(x),y:Y(y),angle:0}}
 add(h,p)
}
function primitive(type,netName,props){
 ticket++;add({type,ticket,id:hash('claw6-'+ticket+type).slice(0,16)},{partitionId:'',groupId:0,netName,locked:false,zIndex:ticket,...props})
}
for(let {kind,n,l,a,b} of obj){
 if(kind=='line')primitive('LINE',n,{layerId:l,startX:X(a[0]),startY:Y(a[1]),endX:X(b[0]),endY:Y(b[1]),width:spec.widths_mil[n]||spec.default_width_mil});
 if(kind=='via')primitive('VIA',n,{centerX:X(a[0]),centerY:Y(a[1]),ruleName:'',holeDiameter:15,viaDiameter:25,viaType:'NORMAL',topSolderExpansion:-3937,bottomSolderExpansion:-3937,unusedInnerLayers:[],propagationDelay:0})
}
for(let layerId of [1,2])primitive('POUR','GND',{layerId,width:.2,name:'GND_'+layerId,order:layerId,path:[[X(-.5),Y(-.5),'L',X(100.5),Y(-.5),X(100.5),Y(60.5),X(-.5),Y(60.5),X(-.5),Y(-.5)]],pourType:{pourType:'SOLID',fineness:8},keepIsland:false});
add(...rows.at(-1));
const path='draft/pcb/PCB.epcb2',data=out.map(l=>l.replace(/\|$/,'')).join('|\n');
fs.mkdirSync('draft/pcb',{recursive:true});
fs.copyFileSync('input/LQ14F-B10.eprj3','draft/LQ14F-B10.eprj3');fs.writeFileSync(path,data);
fs.writeFileSync('preflight.json',JSON.stringify({sha256:hash(data),summary,issues,report,modules:Object.fromEntries(Object.entries(mods).map(([m,d])=>[m,{sha256:hash(fs.readFileSync('modules/'+m+'.json')),parts:Object.keys(d.place).length,paths:d.routes.length,vias:d.vias.length}]))},null,2));
console.log(summary,hash(data))


