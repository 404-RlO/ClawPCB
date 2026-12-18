'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {join}=require('node:path');
const {hash,read,copper,nativeReport}=require('./proof.cjs');
const {baseline,child}=require('./flow.cjs');
const base=join(__dirname,'../round2'),replay=join(__dirname,'replay');
test('R1, R2 and two distinct exports are bound to their respective evidence',()=>{
  const report=baseline();
  assert.notEqual(report.archives[0].gerber,report.archives[1].gerber);
  assert.equal(report.release,false);
});
test('R2 replay reproduces the same input modules and draft',()=>{
  const a=read(join(base,'preflight.json')),b=read(join(replay,'preflight.json'));
  assert.deepEqual(a.modules,b.modules);
  assert.equal(a.sha256,b.sha256);
  assert.equal(read(join(replay,'draft-quality.json')).board_sha256,b.sha256);
});
test('R2 replay matches all records including copper paths except document metadata and pour fill identifiers',()=>{
  const lines=f=>fs.readFileSync(f,'utf8').trim().split(/\r?\n/);
  const a=lines(join(base,'review/board/pcb/PCB.epcb2')),b=lines(join(replay,'review/PCB.epcb2'));
  assert.equal(a.length,b.length);
  function normalize(s){
    const [h,p]=s.replace(/\|$/,'').split('||').map(JSON.parse);
    if(h.type==='DOCHEAD'&&p.docType==='PCB'){
      delete p.client; delete p.updateTime; delete p.version;
    }
    if(h.type==='POURED')for(const fill of p.pourFill)delete fill.id;
    return [h,p];
  }
  for(let i=0;i<a.length;i++)if(a[i]!==b[i])assert.deepEqual(normalize(a[i]),normalize(b[i]),'record '+i);
});
test('live replay saved and reopened the same PCB and independently checked exported copper',()=>{
  const board=hash(join(replay,'review/PCB.epcb2'));
  const result=read(join(replay,'result.json'));
  const a=read(join(replay,'review/save.json')),b=read(join(replay,'review/reopen.json'));
  assert.deepEqual([a.initial,a.saved,a.rebuilt],[read(join(replay,'preflight.json')).sha256,true,2]);
  assert.deepEqual([a.after,b.before,b.after,result.native.pcb],[board,board,board,board]);
  for(const r of [a,b])assert.deepEqual(nativeReport(r),{air:0,drc:0,nets:[]});
  assert.deepEqual(copper(join(replay,'cam'),board,true),result.cam);
  assert.equal(result.cam.ink,'BLOCK');
  assert.equal(result.release,false);
});
test('truncated ratlines, failed checks and mismatched export boards stop acceptance',()=>{
  const r=read(join(base,'review/reopen.json'));
  r.second.hasMore=true;
  assert.throws(()=>nativeReport(r),/incomplete/);
  r.second.hasMore=false;
  r.drc.failedItems=1;
  assert.throws(()=>nativeReport(r),/execution failed/);
  assert.throws(()=>copper(join(base,'cam'),'stale',true),/CAM version/);
});
test('run and snapshot names stay local',()=>{
  for(const name of ['..','a/b','..\\outside','C:','COM1','a.b',''])assert.throws(()=>child(__dirname,name));
});
