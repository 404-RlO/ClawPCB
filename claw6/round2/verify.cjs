const fs=require('fs'),assert=require('assert'),{hash,rows:source}=require('./read.cjs');
const parse=f=>{let raw=fs.readFileSync(f,'utf8');return raw.slice(raw.lastIndexOf('{"type":"DOCHEAD"')).trim().split(/\r?\n/).map(l=>{let k=l.indexOf('||');return [JSON.parse(l.slice(0,k)),JSON.parse(l.slice(k+2).replace(/\|$/,''))]})};
const table=(rows,kind,fn)=>rows.filter(([h])=>h.type===kind).map(([h,p])=>JSON.stringify(fn(h,p))).sort();
const signatures={
 COMPONENT:(h,p)=>[h.id,p.x,p.y,p.angle,p.layerId,p.locked],
 PAD_NET:(h,p)=>[h.id,p.padNet],
 ATTR:(h,p)=>[h.id,p.parentId,p.key,p.value],
 LINE:(h,p)=>[p.netName,p.startX,p.startY,p.endX,p.endY,p.layerId,p.width],
 VIA:(h,p)=>[p.netName,p.centerX,p.centerY,p.holeDiameter,p.viaDiameter],
 POLY:(h,p)=>[p.layerId,p.path,p.width],
 NET:(h,p)=>[h.id,p.differentialName,p.isPositiveNet]
};
const dir=process.env.REVIEW||'review',path=dir+'/board/pcb/PCB.epcb2',draft=parse('draft/pcb/PCB.epcb2'),actual=parse(path);
const proof={sha256:hash(fs.readFileSync(path)),source_sha256:hash(fs.readFileSync('input/pcb/PCB.epcb2')),checks:{}};
for(let [k,fn] of Object.entries(signatures)){
 let t=table(actual,k,fn),u=table(draft,k,fn);proof.checks[k]={count:t.length,match:JSON.stringify(t)===JSON.stringify(u)};
 if(!['LINE','VIA','COMPONENT'].includes(k))proof.checks[k].sourceMatch=JSON.stringify(t)===JSON.stringify(table(source,k,fn));
}
const locks=l=>table(l.filter(([,p])=>p?.locked),'COMPONENT',signatures.COMPONENT);
proof.locks={count:locks(actual).length,match:JSON.stringify(locks(source))===JSON.stringify(locks(actual))};
proof.savedQualityHash=require('./reopened-quality.json').board_sha256===proof.sha256;
console.log(proof);fs.writeFileSync('identity.json',JSON.stringify(proof,null,2));assert(proof.savedQualityHash&&proof.locks.match&&proof.locks.count==10&&Object.values(proof.checks).every(a=>a.match&&a.sourceMatch!==false))

