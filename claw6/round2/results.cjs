const fs=require('fs'),assert=require('assert'),{hash}=require('./read.cjs'),{summary,issues,report,mods,obj,pos}=require('./check.cjs'),{flags,has}=require('./space.cjs');
const proof=require('./identity.json'),q=require('./reopened-quality.json'),pre=require('./preflight.json'),before=require('../reopened-quality.json');
const stages=[['../review','第一轮'],['roundA','修正外形'],['roundB','I²C 与同步'],['roundC','数据与显示'],['review','最终复核']];
let runs=stages.map(([dir,name])=>{
 let [a,b]=['save','reopen'].map(k=>require('./'+dir+'/'+k+'.json'));
 assert(a.saved&&a.rebuilt===2&&a.after===b.before&&b.before===b.after&&a.initial===b.initial);
 assert(b.after===hash(fs.readFileSync(dir+'/board/pcb/PCB.epcb2')));
 for(let r of [a,b]){
  assert(r.count===125&&r.drc.violations.length===r.drc.totalCount&&r.drc.totalCount===b.drc.totalCount);
  for(let l of [r.ratlines,r.second]){
   assert(l.hasMore===false&&l.total===l.items.length&&l.total===b.ratlines.total);
   assert.deepStrictEqual(l.items.map(i=>i.net).sort(),b.ratlines.items.map(i=>i.net).sort());
  }
 }
 return {name,sha256:b.after,state:b.drc.state,total:b.drc.totalCount,spacing:b.drc.violations.filter(v=>v.errorType=='Other Spacing').length,air:b.ratlines.total,nets:b.ratlines.items.map(i=>i.net)}
});
const final=runs.at(-1);assert(final.sha256===proof.sha256&&proof.sha256===q.board_sha256&&q.geometry==='PASS');
const beforePlaces=(()=>{let cwd=process.cwd();try{process.chdir('..');return require('../check.cjs').pos}finally{process.chdir(cwd)}})();
let moved=Object.keys(pos).filter(k=>String(beforePlaces[k])!==String(pos[k]));
assert(summary.placed===125&&summary.nets===108&&!issues.length&&!flags.length);
let near=[];for(let v of obj.filter(o=>o.kind==='via'))for(let p of obj.filter(o=>o.kind==='pad')){
 let [x,y,X,Y]=p.box,d=Math.hypot(Math.max(0,x-v.a[0],v.a[0]-X),Math.max(0,y-v.a[1],v.a[1]-Y));
 if(d<.2405)near.push([v.id,p.id,v.n,d])
}
let critical={};for(let [n,t] of Object.entries(report))if(/^(M_[LH]X|CIN_|COUT_|USB_D|C_PCLK|D_DATA|C_(?:H|V)SYNC|LCD_|M_SC|M_SDA)/.test(n)){
 const copper=obj.filter(x=>x.kind!=='pad'&&x.n===n);
 critical[n]={pads:t.total,completeWithoutPours:t.complete,mm:t.mm,vias:copper.filter(x=>x.kind==='via').length,layers:[...new Set(copper.filter(x=>x.kind==='line').map(x=>x.l))]};
}
const quality=x=>({...x.counts,hv_pct:x.direction.hv_pct,stairs:x.stairs.count,via_short:x.stairs.via_short,skew:x.match_groups.map(g=>g.skew_mil)});
const result={runs,moved,baseline:quality(before),current:quality(q),screen:summary,spacing:flags,drillNearPadBox:near,critical,release:false};
fs.writeFileSync('results.json',JSON.stringify(result,null,2));console.log(runs,moved.length,quality(q),near);

