const fs=require('fs'),crypto=require('crypto'),src='input/pcb/PCB.epcb2',bytes=fs.readFileSync(src),hash=b=>crypto.createHash('sha256').update(b).digest('hex');
if(hash(bytes)!=='dc41162d71408e0f20d4f413e051df8747efe96a7fd386a43185fe5c8be5cdf8')throw Error('input changed');
const raw=bytes.toString().trim().split(/\r?\n/), docs=[];for(let l of raw){let i=l.indexOf('||'),h=JSON.parse(l.slice(0,i)),p=JSON.parse(l.slice(i+2,l.endsWith('|')?-1:undefined));if(h.type=='DOCHEAD')docs.push({head:p,rows:[]});docs.at(-1).rows.push([h,p])};const pcb=docs.find(d=>d.head.docType=='PCB'),rows=pcb.rows;
const parts={};for(const [h,p] of rows)if(h.type=='COMPONENT'){const attrs=Object.fromEntries(rows.filter(([k,q])=>k.type=='ATTR'&&q.parentId==h.id).map(([,q])=>[q.key,q.value])),fp=docs.find(d=>d.head.uuid===attrs.Footprint),pads=fp.rows.filter(([k,q])=>k.type=='PAD').map(([k,q])=>{const net=rows.find(([m,n])=>m.type=='PAD_NET'&&JSON.parse(m.id)[1]==h.id&&JSON.parse(m.id)[3]==k.id)?.[1].padNet;return {...q,net}});parts[attrs.Designator]={p,pads,fp,id:h.id}};const mm=v=>+(v*.0254).toFixed(4);
const componentInfo={};for(let [r,{p,pads,fp}] of Object.entries(parts)){
let {originX:ox,originY:oy}=fp.rows.find(([h])=>h.type=='CANVAS')[1];
let silk=fp.rows.filter(([h,q])=>h.type=='POLY'&&q.layerId==3).flatMap(([,q])=>q.path?.includes('L')?[[q.path[0],q.path[1]],[q.path.at(-2),q.path.at(-1)]]:[]).filter(a=>a.every(Number.isFinite));
const range=i=>silk.map(t=>mm(t[i]-(i?oy:ox)));
componentInfo[r]={value:p.attrs.Value,fixed:p.x<4000?[+(mm(p.x)+10).toFixed(4),+(mm(p.y)-10).toFixed(4),p.angle]:null,silkApprox:silk.length?[Math.min(...range(0)),Math.min(...range(1)),Math.max(...range(0)),Math.max(...range(1))]:null,pads:pads.map(q=>[q.num,q.net,mm(q.centerX-ox),mm(q.centerY-oy),mm(q.defaultPad.width),mm(q.defaultPad.height),q.padAngle,q.layerId,q.defaultPad.padType])}}
fs.writeFileSync('parts.json','{\n'+Object.entries(componentInfo).map(([r,t])=>JSON.stringify(r)+':'+JSON.stringify(t)).join(',\n')+'\n}\n');
module.exports={parts,componentInfo,raw,rows,hash,mm,pcb}

