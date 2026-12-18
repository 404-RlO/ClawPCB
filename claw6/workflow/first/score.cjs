'use strict';
const fs=require('fs'),p=require('path'),assert=require('assert/strict');
const {read,hash,manifest,taskGraph}=require('./first.cjs');
function tally(r){
  assert.deepEqual(r.included_severities.slice().sort(),['error','exclusion','warning']);
  assert(!r.ignored_checks.some(x=>x.key==='unconnected_items'));
  const errors=r.violations.filter(x=>x.severity==='error').length,warnings=r.violations.filter(x=>x.severity==='warning').length;
  return {errors,warnings,excluded:r.violations.length-errors-warnings,opens:r.unconnected_items.length,parity:r.schematic_parity.length};
}
function score(id,tag,first){
  assert(/^[a-z][a-z0-9_]{0,30}$/.test(tag));
  const file=f=>p.join(tag,f),load=f=>read(file(f+'.json'));
  const grade=load('grade'),run=load('run'),native=load('candidate/checks'),m=load('connectivity');
  const task=read('first/input/task.json'),s=read('first/commit.json'),d=read('first/dispatch.json');
  assert.deepEqual([run.names,grade.case,grade.submission],[[id],id,first.pcb]);
  assert.deepEqual(run.source[id],s.inputs);
  for(const [f,h]of Object.entries(s.inputs))assert.equal(hash(file('input/'+f)),h);
  for(const [f,h] of Object.entries(native.artifacts))if(!f.endsWith('.kicad_prl'))assert.equal(hash(file('candidate/'+f)),h,'native evidence drift '+f);
  assert.deepEqual(taskGraph(task),d.graph);
  assert.equal(native.project_exclusions,0);
  const warnings={};
  for(const k of ['refill','reopen']){
    const report=load('candidate/'+k);
    assert.deepEqual(tally(report),native[k]);
    if(k==='reopen')for(const r of report.violations)if(r.severity==='warning')warnings[r.type]=(warnings[r.type]||0)+1;
  }
  const stats=load('candidate/metrics');
  for(const [k,v]of Object.entries(stats))assert.deepEqual(m[k],v,'reopened '+k);
  assert.equal(m.parts,Object.keys(task.parts).length);
  assert.equal(m.pads,Object.values(task.parts).reduce((sum,d)=>sum+d.pads.length,0));
  const pcb=native.artifacts['board.kicad_pcb'];
  let cam=null;
  if(grade.cam){
    const c=load('cam/cam');
    assert.equal(c.source,pcb);assert.equal(c.status,grade.cam);
    for(const [f,h]of Object.entries(c.artifacts))assert.equal(hash(file('cam/'+f)),h);
    const required=['board-F_Cu.gbr','board-B_Cu.gbr','board-PTH.drl'];
    if(task.layers===4)required.push('board-In1_Cu.gbr','board-In2_Cu.gbr');
    assert(required.every(f=>c.artifacts[f]));
    cam={probes:c.probes,drills:c.plated_drills,missing:c.missing,opens:c.opens,shorts:c.shorts,sha256:hash(file('cam/cam.json'))};
  }
  const duration=(Date.parse(s.at)-Date.parse(d.issued))/1000;
  assert(duration>=0&&Number.isInteger(m.unconnected)&&m.unconnected>=0);
  const both=['refill','reopen'].every(k=>['errors','opens','parity','excluded'].every(i=>!native[k][i]));
  const clean=!!(both&&grade.status==='REVIEW'&&!grade.mechanical.length&&grade.cam==='REVIEW'&&
    m.unconnected===0&&cam&&![...cam.missing,...cam.opens,...cam.shorts].length);
  const total=d.graph.theoretical,ratio=total?Math.max(0,1-m.unconnected/total):null;
  return {id,title:task.name,tag,commit:first.commit,submission:first.pcb,pcb,layers:task.layers,
    version:run.kicad,evidence:Object.fromEntries(['run','grade','connectivity','candidate/checks'].map(f=>[f,hash(file(f+'.json'))])),
    issued:d.issued,frozen:s.at,elapsed_seconds:duration,tool_drc_seconds:native.elapsed_s,cost:null,
    summary:clean?'CONNECTED_REVIEW':'BLOCK',mechanical:grade.mechanical,local_flags:first.pre,
    refill:native.refill,reopen:native.reopen,warnings,metrics:m,theoretical:total,
    connectivity_ratio:ratio,cam,release:false};
}
module.exports={score,tally};

