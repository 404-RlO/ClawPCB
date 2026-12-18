'use strict';
// Read-only B10 centreline measurements. All changes to PCB geometry live in agent modules.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process');
const {baseline,child,receipt}=require('../flow.cjs');
const {manifest,summary}=require('../ground/run.cjs');
const {read,save,hash}=require('../proof.cjs');
const {join}=path,root=path.resolve(__dirname,'../..'),runs=join(root,'runs');
const v5=path.resolve(process.env.CLAW5_HOME||join(root,'../claw5'));
const before='bridge01',reference='8d79a1ff75ad1d078f7d532cff428c782a6cf5e9778a0a0d0280051743337292';
const names=['C_CLK','C_PCLK','C_HSYNC','C_VSYNC',...Array.from({length:8},(_,i)=>'D_DATA'+i)];
function py(script,...args) {
  execFileSync(join(v5,'.venv/Scripts/python.exe'),['-B',join(__dirname,script),...args],
    {stdio:'inherit',windowsHide:true,env:{...process.env,CLAW5_HOME:v5}});
}
function paths(id,tag){
  const run=child(runs,id),report=child(run,'report'),out=child(report,tag);
  const b=tag===before,src=b?child(runs,'gnd01'):run;
  assert(!b||id!=='gnd01','keep parent evidence intact');
  return {tag,dir:child(child(src,'attempts'),tag),local:b?join(src,'report',before):out,out};
}
function verify(s,local){
  assert.deepEqual(Object.keys(s.signals),names);
  let mm=0,missing=0,longest=0;
  const distance=([l,a,b])=>{
    assert(l===1||l===2);
    return Math.hypot(a[0]-b[0],a[1]-b[1]);
  };
  const close=(a,b,d=1e-6)=>assert(Math.abs(a-b)<d,'inconsistent geometry '+a+' vs '+b);
  for(const n of names){
    const t=s.signals[n],g=local.signals[n];
    close(t.mm,g.mm,.00051);close(t.missing,g.off_gnd_mm,.00051);close(t.pct,g.opp_gnd_pct,.051);
    assert.equal(t.holes.length,g.vias);
    close(t.path.reduce((sum,x)=>sum+distance(x),0),t.mm);
    close(t.off.reduce((sum,x)=>sum+distance(x),0),t.missing);
    let end=-1,total=0,largest=0;
    for(const [a,b] of t.gaps){
      assert(a>=0&&a>end&&b>a&&b<=t.mm+1e-6);
      end=b;total+=b-a;largest=Math.max(largest,b-a);
    }
    close(t.missing,total);close(t.longest,largest);close(t.pct,100*(1-t.missing/t.mm));
    mm+=t.mm;missing+=total;longest=Math.max(longest,largest);
  }
  close(mm,s.mm);close(missing,s.missing);close(longest,s.longest);close(100*(1-missing/mm),s.pct);
}
function checks(p){
  const a=manifest(p.local);
  if(p.tag===before)assert.deepEqual(a,read(join(p.local,'checksums.json')));
  return {...a,'spans.json':hash(join(p.out,'spans.json')),'cam/ink.json':hash(join(p.dir,'cam/ink.json'))};
}
function collect(p){
  const {tag,dir,local,out}=p,ground=summary(dir,local,tag);
  const s=read(join(out,'spans.json')),ink=read(join(dir,'cam/ink.json'));
  assert.equal(s.board,ground.info.board);assert.equal(s.gerber,ground.info.gerber);
  assert.equal(ground.info.ground_vias,29);
  if(tag===before){assert.equal(s.board,reference);assert.deepEqual(s.changed,[])}
  else assert.deepEqual(s.changed,ground.info.changed_signals);
  verify(s,ground.local);
  return {tag,s,native:ground.native,clock:ground.local.clock_via_nearest_ground,
    drill:ink.layers.drill.overlap_mm2,mask:ink.layers.mask.overlap_mm2,
    access:ground.info.models.normal,pair:ground.pair.mm,plane:ground.map};
}
// Use the original numerical gates on reviewed evidence, without simulating Claw5 solver history.
function quality(p,data,create){
  const {dir,out,local}=p,file=join(out,'thresholds.json');
  if(create){
    const q=JSON.parse(execFileSync(join(v5,'.venv/Scripts/python.exe'),
      ['-B',join(__dirname,'quality.py'),root,dir,local],
      {windowsHide:true,encoding:'utf8',env:{...process.env,CLAW5_HOME:v5}}));
    save(file,q);
  }
  const q=read(file),profile=join(root,'rules/LQ14F-B10-acceptance.json');
  assert.equal(q.profile,hash(profile));assert.equal(q.board,data.s.board);assert.equal(q.gerber,data.s.gerber);
  assert.equal(q.geometry,hash(join(dir,'reopened-quality.json')));
  assert.equal(q.transfer.base,reference);assert.equal(q.transfer.candidate,q.board);
  assert.equal(q.full_pipeline,'NOT_RUN');assert.equal(q.release,false);
  const g=read(join(dir,'reopened-quality.json')),rules=read(profile);
  const actual={...g.counts,stairs:g.stairs.count,via_short:g.stairs.via_short,
    p90_mm:data.access.p90,worst_mm:data.access.worst};
  for(const side of ['all','top','bottom']){
    const source=side==='all'?g.direction:g.direction[side];
    for(const [name,v] of Object.entries(source))actual[side+'.'+name]=v;
  }
  assert.equal(q.checks.length,28);
  assert.deepEqual(q.checks.map(r=>r.metric),Object.keys({...rules.goals,...rules.guard}));
  for(const r of q.checks){
    assert.equal(r.limit,rules[r.section][r.metric]);
    assert(Math.abs(actual[r.metric]-r.actual)<1e-6);
    const min=r.metric.endsWith('.hv_pct');
    assert.equal(r.op,min?'>=':'<=');
    assert.equal(r.passed,(min?r.limit-r.actual:r.actual-r.limit)<=1e-8);
  }
  assert.equal(q.passed,q.checks.filter(r=>r.passed).length);
  return q;
}

function audit(id,tag,create=false){
  const p=paths(id,tag);
  assert.deepEqual(read(join(p.out,'checksums.json')),checks(p),'modified evidence '+tag);
  const data=collect(p);
  data.quality=quality(p,data,create);
  return data;
}
function measure(id,tag){
  const p=paths(id,tag),{dir,out,local}=p;
  assert(!fs.existsSync(out),'measurement already exists');
  const v=receipt(dir);
  assert.deepEqual(v,read(join(dir,'result.json')));
  assert.equal(v.cam.connectivity,'PASS');
  if(tag!==before){
    py('../ground/measure.py',dir,out,'--camera');
    py('../ground/map.py',join(dir,'cam'),out);
  }
  py('spans.py',dir,out,local);
  collect(p);
  save(join(out,'checksums.json'),checks(p));
}
function render(data){
  return fs.readFileSync(join(__dirname,'template.html'),'utf8')
    .replace('/*DATA*/null',()=>JSON.stringify(data).replaceAll('<','\\u003c'));
}
function main([cmd,id,...tags]){
  baseline();
  assert(['measure','quality','audit','compare'].includes(cmd)&&tags.length>0,'measure ID TAG | quality ID TAG | audit ID TAG... | compare ID TAG...');
  assert.equal(new Set(tags).size,tags.length);
  if(cmd==='measure'){
    assert.equal(tags.length,1);
    return measure(id,tags[0]);
  }
  if(cmd==='quality'){
    for(const t of tags)console.log(t,audit(id,t,true).quality.passed+'/28');
    return;
  }
  assert(!tags.includes(before),'the parent is always included');
  const data=[before,...tags].map(t=>audit(id,t));
  if(cmd==='compare'){
    const dest=join(runs,id,'report',tags.join('-')+'.html');
    fs.writeFileSync(dest,render(data),{flag:'wx'});
    console.log(dest);
  }
  console.table(data.map(({tag,s,native,drill,access,quality})=>({tag,checks:quality.passed,covered_pct:s.pct.toFixed(2),off:s.missing.toFixed(3),
    gap:s.longest.toFixed(3),bends:native.native.counts.bends,p90:access.p90.toFixed(3),drill,ink:native.cam.ink,
    DRC:native.native.drc,air:native.native.air,release:native.release})));
}
if(require.main===module)main(process.argv.slice(2));
module.exports={audit,render,verify,names};

