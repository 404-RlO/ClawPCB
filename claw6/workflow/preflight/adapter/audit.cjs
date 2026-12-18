'use strict';
const fs=require('fs'),assert=require('node:assert/strict'),path=require('path');
const {read,hash}=require('../tool/first.cjs'),{tally}=require('../tool/score.cjs'),{inspect,verifyReceipt}=require('./check.cjs');
const {review}=require('../tool/planning.cjs');
function audit(){
 const {p,t,contract}=require('./dispatch.cjs').plan();
 const s=read('score.json'),dest=s.tag+'/',f=read('first/submission.json'),c=read('first/commit.json'),m=read('first/geometry.json'),source=read('first/source.json'),d=read('first/dispatch.json');
 assert.equal(s.id,t.id);assert.equal(s.release,false);
 assert.equal(hash('first/board.kicad_pcb'),source.pcb);assert.equal(hash('first/geometry.json'),source.geometry);
 assert.equal(hash('first/commit.json'),s.commit);assert.equal(hash('first/dispatch.json'),c.dispatch);
 assert.deepEqual(contract,d.contract);assert.equal(hash('first/plan.json'),d.plan);
 const pre=read('preflight.json');
 assert.deepEqual(inspect('@plan'),pre.pre);
 assert.deepEqual(inspect('lead'),pre.local);
 assert.equal(pre.issues.length+pre.anchors.errors.length+pre.pre.issues.length,0);
 const receipts=['lead',...Object.keys(p.roles)].map(k=>{
  const r=verifyReceipt(k);assert.equal(hash('first/receipts/'+k+'.json'),hash('receipts/'+k+'.json'));
  assert.equal(hash('first/modules/'+k+'.json'),r.stamp.module);
  assert.deepEqual(inspect(k),r.local);
  return r;
 });
 assert.deepEqual(receipts.map(r=>[r.role||r.stamp.role,r.status]),f.local);
 const ports=p.ports.map(port=>({port,ok:port.slice(1,3).every(k=>!review(t,{...p,ports:[port]},k,read('first/modules/'+k+'.json')).some(x=>x.startsWith('handoff ')))}));
 const v=read(dest+'verified.json'),native=read(dest+'candidate/checks.json'),cam=read(dest+'cam/cam.json');
 for(const [folder,report]of [['candidate',native],['cam',cam]])for(const [file,sha] of Object.entries(report.artifacts))if(!file.endsWith('.kicad_prl'))assert.equal(hash(dest+folder+'/'+file),sha,file);
 for(const k of ['refill','reopen'])assert.deepEqual(tally(read(dest+'candidate/'+k+'.json')),s[k]);
 assert.deepEqual(read(dest+'connectivity.json'),s.metrics);
 assert.deepEqual(source,read(dest+'input.json').submission);
 assert.equal(hash(dest+'candidate/board.kicad_pro'),t.source['board.kicad_pro']);
 assert.equal(hash(dest+'candidate/board.kicad_pcb'),s.pcb);
 assert.equal(v.pcb,s.pcb);assert.equal(cam.source,s.pcb);assert.equal(hash(dest+'cam/cam.json'),s.cam.sha256);
 assert.equal(v.probes.length,cam.probes);assert.equal(v.probes.filter(a=>a[4]===1).length,cam.back_probes);
 assert.equal(s.metrics.pads,Object.values(t.parts).reduce((n,x)=>n+x.pads.length+(x.paste_only||0),0)+Object.values(t.permanent).filter(o=>o.pad).length);
 assert.equal(s.metrics.parts,Object.keys(t.parts).length+Object.keys(t.permanent).length);
 assert(v.locked&&v.netlist&&v.zones&&v.tracks&&v.outline);
 for(const k of Object.keys(s.cam))if(k!=='sha256')assert.deepEqual(cam[k],s.cam[k]);
 const ok=native.status==='REVIEW'&&native.project_exclusions===0&&!native.ignored.includes('unconnected_items')&&!s.metrics.unconnected&&ports.every(q=>q.ok)&&receipts.every(r=>!r.errors.length)&&!f.pre.length&&!Object.values(f.interfaces).flat().length&&['refill','reopen'].every(k=>!s[k].errors&&!s[k].opens&&!s[k].excluded&&!s[k].parity)&&!['opens','shorts','missing'].some(k=>cam[k].length);
 assert.equal(s.status,ok?'CONNECTED_REVIEW':'BLOCK');
 return {s,t,p,m,ports,receipts};
}
module.exports={audit};
if(require.main===module){const {s,ports,receipts}=audit();console.log(s.id,s.status,s.reopen,'ports',ports.filter(q=>q.ok).length+'/'+ports.length,receipts.map(r=>r.status))}
