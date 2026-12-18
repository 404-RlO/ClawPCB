'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const digest = data => createHash('sha256').update(data).digest('hex');
const hash = file => digest(fs.readFileSync(file));
const read = file => JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''));
const save = (file,data) => fs.writeFileSync(file,JSON.stringify(data,null,2)+'\n',{flag:'wx'});
const list = dir => fs.readdirSync(dir).sort();
const equals = (a,b,k) => assert.deepEqual(a,b,k);
const pcb = 'pcb/PCB.epcb2';

function validateModules(dir,plan) {
  const files = path.join(dir,'modules');
  equals(list(files),Object.keys(plan.parts).map(n=>n+'.json').sort(),'module set changed');
  const point = p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite);
  for(const [name,refs] of Object.entries(plan.parts)) {
    const d=read(path.join(files,name+'.json'));
    assert(d.place && typeof d.place==='object' && !Array.isArray(d.place) &&
      Array.isArray(d.routes) && Array.isArray(d.vias),name+' invalid module');
    for(const [ref,v] of Object.entries(d.place))
      assert(refs.includes(ref)&&Array.isArray(v)&&v.length===3&&v.every(Number.isFinite)&&v[2]%90===0,name+' invalid placement or owner '+ref);
    for(const r of d.routes)
      assert(Array.isArray(r)&&r.length>=4&&typeof r[0]==='string'&&[1,2].includes(r[1])&&r.slice(2).every(point),name+' invalid route');
    for(const v of d.vias)
      assert(Array.isArray(v)&&typeof v[0]==='string'&&point(v.slice(1)),name+' invalid via');
  }
}
function bindDraft(dir) {
  const pre=read(path.join(dir,'preflight.json'));
  equals(hash(path.join(dir,'draft',pcb)),pre.sha256,'stale draft');
  const files=path.join(dir,'modules');
  equals(list(files),Object.keys(pre.modules).map(k=>k+'.json').sort(),'draft modules differ');
  for(const [m,p] of Object.entries(pre.modules))
    equals(hash(path.join(files,m+'.json')),p.sha256,'stale module '+m);
  equals([pre.summary.placed,pre.summary.nets,pre.summary.missing,pre.summary.issues,pre.issues],[125,108,[],0,[]],'preflight');
  return pre;
}
function nativeReport(r) {
  equals(r.count,125,'component count');
  const d=r.drc;
  equals(d.failedItems,0,'DRC check execution failed');
  assert(Array.isArray(d.violations)&&d.totalCount===d.violations.length,'incomplete DRC');
  equals(d.state,d.totalCount?'failed':'passed','DRC state');
  for(const x of [r.ratlines,r.second])
    assert(x.hasMore===false && Array.isArray(x.items) && x.items.length===x.total,'incomplete ratlines');
  const names=x=>x.items.map(a=>a.net).sort();
  equals(names(r.ratlines),names(r.second),'unstable ratlines');
  return {drc:d.totalCount,air:r.ratlines.total,nets:names(r.ratlines)};
}
function native(dir) {
  const pre=bindDraft(dir), get=file=>read(path.join(dir,file+'.json'));
  const a=get('review/save'),b=get('review/reopen'),q=get('reopened-quality'),id=get('identity');
  const stage=hash(path.join(dir,'review/board',pcb));
  equals([a.initial,a.before,b.initial],[pre.sha256,pre.sha256,pre.sha256],'different draft');
  equals([a.saved,a.rebuilt,a.after,b.before,b.after,q.board_sha256,id.sha256],[true,2,stage,stage,stage,stage,stage],'reopen mismatch');
  equals(id.source_sha256,hash(path.join(dir,'input',pcb)),'source mismatch');
  equals([id.locks.count,id.locks.match,id.savedQualityHash],[10,true,true],'locks');
  for(const [key,n] of Object.entries({COMPONENT:125,PAD_NET:444,NET:109,ATTR:375,POLY:1,LINE:pre.summary.segments,VIA:pre.summary.vias})){
    const row=id.checks[key];
    assert(row.count===n&&row.match===true&&(['COMPONENT','LINE','VIA'].includes(key)||row.sourceMatch===true),'identity '+key);
  }
  equals(q.rules_sha256,hash(path.join(dir,'rules/LQ14F-B10-routing.json')),'quality rules');
  equals(q.geometry,'PASS','geometry');
  assert(q.match_groups.length===2 && q.match_groups.every(m=>m.within_limit===true),'pair skew');
  const report=nativeReport(b);
  equals(nativeReport(a),report,'save/reopen results differ');
  const format=get('review/format').summary;
  equals(format.error,0,'format errors');
  return {pcb:stage,...report,formatWarnings:format.warning,counts:q.counts,stairs:q.stairs.count,
    skewMil:q.match_groups.map(g=>g.skew_mil)};
}
function copper(dir,board,archive=false) {
  const get=name=>read(path.join(dir,name+'.json'));
  const a=get('native'),c=get('cam'),i=get('ink');
  equals(nativeReport(a),{drc:0,air:0,nets:[]},'native export');
  equals(a.reopen.sha,board,'CAM version');
  assert(/^[a-f0-9]{64}$/.test(a.gerber),'missing gerber hash');
  equals([c.gerber,i.sha256],[a.gerber,a.gerber],'mixed Gerbers');
  if(!archive) {
    equals(hash(path.join(dir,'gerber.zip')),a.gerber,'gerber changed');
    equals(hash(path.join(dir,'project',pcb)),board,'export board changed');
  }
  equals([c.nets,c.missing,c.opens,c.shorts,c.ground_components],[108,[],{},[],1],'CAM topology');
  assert(['PASS','BLOCK'].includes(i.status) && Array.isArray(i.blocking),'unknown ink');
  if(i.status==='PASS') equals(i.blocking,[],'ink inconsistent');
  return {connectivity:'PASS',gerber:a.gerber,nets:c.nets,groundComponents:c.ground_components,ink:i.status,blocking:i.blocking};
}
module.exports={digest,hash,read,save,list,equals,pcb,validateModules,bindDraft,nativeReport,native,copper};
