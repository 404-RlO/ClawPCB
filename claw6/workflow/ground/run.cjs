'use strict';
// Additional, read-only stage after workflow/flow.cjs review. No route generation.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {receipt,baseline,child}=require('../flow.cjs');
const {read,save,hash,list}=require('../proof.cjs');
const {join}=path,root=path.resolve(__dirname,'../..');
const v5=path.resolve(process.env.CLAW5_HOME||join(root,'../claw5'));
const python=join(v5,'.venv/Scripts/python.exe');
const models={normal:[.05,true],fine:[.025,true],no_shells:[.05,false]};
const labels={original:'第二轮复跑',core01:'主控两孔',combined01:'分区补孔',bridge01:'同步线局部调整'};
function runPython(script,...args){
  execFileSync(python,['-B',join(__dirname,script),...args],{windowsHide:true,stdio:'inherit',env:{...process.env,CLAW5_HOME:v5}});
}
function confirmed(dir) {
  const report=receipt(dir);
  assert.deepEqual(report,read(join(dir,'result.json')));
  assert.equal(report.cam.connectivity,'PASS');
  assert.equal(read(join(dir,'cam/ink.json')).viaSubset,report.native.counts.vias);
  return report;
}
function viaList(dir) {
  return list(join(dir,'modules')).flatMap(f=>read(join(dir,'modules',f)).vias);
}
const files=['access.json','measurements.json','pair.json','plane.png',...Object.keys(models).map(m=>'access-'+m+'.json')];
function manifest(folder) {
  return Object.fromEntries(files.map(name=>[name,hash(join(folder,name))]));
}
function summary(dir,out,tag) {
  const native=confirmed(dir), info=read(join(out,'access.json')),local=read(join(out,'measurements.json'));
  assert.equal(info.board,native.native.pcb);
  assert.equal(local.source,info.board);
  assert.equal(info.gerber,native.cam.gerber);
  assert(info.placement_fixed);
  const ground=viaList(dir).filter(v=>v[0]==='GND'),old=viaList(join(root,'round2')).map(x=>JSON.stringify(x));
  const added=ground.filter(v=>!old.includes(JSON.stringify(v))).map(v=>v.slice(1));
  assert.equal(ground.length,info.ground_vias);
  const maps={};
  for(const [model,[step,shells]] of Object.entries(models)){
    const a=read(join(out,'access-'+model+'.json')),v=Object.values(a.pins).map(x=>x.mm).sort((x,y)=>x-y);
    assert.deepEqual([a.board,a.gerber,a.smd,v.length,a.step,a.erosion,a.shells],[info.board,info.gerber,68,68,step,.04,shells]);
    assert(v.every(x=>Number.isFinite(x)&&x>=0));
    assert(Math.abs(a.p90-(.7*v[60]+.3*v[61]))<1e-6);
    assert.equal(a.worst,v[67]);
    assert.deepEqual([a.p90,a.worst],[info.models[model].p90,info.models[model].worst]);
    const ref=read(join(root,'workflow/evidence/export02/access-'+model+'.json')).pins;
    const delta=Object.entries(a.pins).map(([k,x])=>x.mm-ref[k].mm);
    assert.equal(delta.filter(d=>d<0).length,info.models[model].better);
    assert.equal(delta.filter(d=>d>0).length,Object.keys(info.models[model].worse).length);
    if(native.mode==='round2'&&read(join(dir,'preflight.json')).sha256===read(join(root,'round2/preflight.json')).sha256)
      assert(delta.every(x=>x===0),'baseline distances differ');
    maps[model]=a.pins;
  }
  const pair=read(join(out,'pair.json'))['U17.18'];
  assert.deepEqual(pair.path[0],[0,49.75,29]);assert.deepEqual(pair.path.at(-1),[0,49.75,35.5]);
  const result={tag,label:labels[tag]||tag,info,native,local,added,pair,maps};
  result.map='data:image/png;base64,'+fs.readFileSync(join(out,'plane.png')).toString('base64');
  return result;
}
function main([cmd,id,...tags]) {
  baseline();
  const work=child(child(root,'runs'),id),attempts=child(work,'attempts'),report=child(work,'report');
  const dirs=tag=>[child(attempts,tag),child(report,tag)];
  if(cmd==='measure'){
    const [tag,scope]=tags;
    assert(tags.length===1||tags.length===2&&scope==='C_HSYNC','measure ID TAG [C_HSYNC]');
    const [d,o]=dirs(tag);
    confirmed(d);
    assert(!fs.existsSync(o),'measurement already exists, preserve original evidence');
    runPython('measure.py',d,o,...tags.slice(1));
    runPython('map.py',join(d,'cam'),o);
    const data=summary(d,o,tag);
    save(join(o,'checksums.json'),manifest(o));
    console.log(data.info);
    return;
  }
  assert(['audit','compare'].includes(cmd)&&tags.length>0,'measure ID TAG [C_HSYNC] | audit ID TAG... | compare ID TAG...');
  const data=tags.map(tag=>{
    const [d,o]=dirs(tag);
    assert.deepEqual(read(join(o,'checksums.json')),manifest(o),'changed report '+tag);
    return summary(d,o,tag);
  });
  if(cmd==='compare'){
    const text=fs.readFileSync(join(__dirname,'template.html'),'utf8').replace('/*DATA*/null',()=>JSON.stringify(data).replaceAll('<','\\u003c'));
    const out=join(report,tags.join('-')+'.html');
    fs.writeFileSync(out,text,{flag:'wx'});
    console.log(out);
  }
  console.table(data.map(({tag,info,pair,native})=>({tag,GND:info.ground_vias,p90:info.models.normal.p90.toFixed(3),
    worst:info.models.normal.worst,pair:pair.mm,ink:native.cam.ink,release:native.release})));
}
if(require.main===module)main(process.argv.slice(2));
module.exports={manifest,summary};
