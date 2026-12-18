'use strict';
// Pure data controls. No actual board or external answer is read.
const assert=require('node:assert/strict'),p=require('./policy.cjs');
const {roster}=require('./lib.cjs');
const s={mode:'R',layers:2,id:'K01',split:'dev'};
const clean={pass:true,local:{x:1},planeIssues:[],interfaceIssues:0,reopen:{errors:0,opens:0},refill:{errors:0,opens:0},rulesOK:true,cam:{opens:[],shorts:[],missing:[]},silk:0,ports:0,opens:0};
const fault={...clean,pass:false,opens:3,planeIssues:['PRIVATE_NET_X']};
function fixture(measurements,id='K01'){
 const entry={...s,id,status:'CLOSED',reason:'PRIVATE_STOP',regressions:[],final:measurements.at(-1)?.pass,
  measurements:measurements.map((m,n)=>({n,base:n?n-1:null,mode:n?'local':'first',...m}))};
 return {spec:{...s,id},entry,types:measurements.map(()=>[])};
}
const original={},first=fixture([fault,clean]);
const a=p.summarize(original,[first,fixture([clean],'K02')]);
assert.deepEqual(original,{});
assert.equal(a.rows[1].offered.length,0);
assert.deepEqual(a.next['R-2L'].plane.repairs.local,{good:1,bad:0});
const note=p.advice(a.next,s);
assert.match(note,/地岛/);assert.match(note,/单一区域/);
assert(!/PRIVATE|K01|K02|\.json/.test(note));
for(const other of [{...s,layers:4},{...s,mode:'A'},{...s,mode:'B'}])assert.equal(p.advice(a.next,other),'');
const b=p.summarize(a.next,[fixture([clean],'K03'),fixture([clean],'K04')]);
assert.match(p.advice(b.next,s),/优先复核/);
const bad=p.summarize(a.next,[fixture([fault],'K05'),fixture([fault],'K06')]);
assert.equal(p.advice(bad.next,s),'');
const skip=fixture([fault]);skip.entry.status='INCOMPLETE';
assert.deepEqual(p.summarize({},[skip]).next,{});
const reg=fixture([fault,clean,fault]);reg.entry.regressions=[2];
assert.equal(p.summarize({},[reg]).next['R-2L'].plane.repairs.local.good,0);
const rollback=fixture([fault,{...clean,pass:false,opens:3},{...clean,base:0,mode:'replan'}]);
assert.equal(p.summarize({},[rollback]).next['R-2L'].plane.repairs.replan.good,1);
const unsafe=fixture([fault]);unsafe.spec.split='heldout';
assert.throws(()=>p.summarize({},[unsafe]));
const many=p.summarize({},[fixture([{...fault,silk:4,interfaceIssues:3,rulesOK:false}])]);
assert.equal(p.select(many.next,s).length,3);
assert.equal(roster('full').filter(r=>r.split==='dev').length,145);
console.log('OK: frozen cohort, scoped advice, no raw labels, positive and negative transfer, base selection, incomplete, heldout, limit.');
