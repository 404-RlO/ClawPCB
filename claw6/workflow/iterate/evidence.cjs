'use strict';
// Read measurements from native output. Don't accept a handwritten pass flag.
const {fs,j,assert,read,hash,manifest,evidence,exists}=require('./lib.cjs');
const {tally}=require('../first/score.cjs');
const clean=q=>['opens','errors','parity','excluded'].every(k=>q[k]===0);
function artifacts(d,a){
 for(const [name,h] of Object.entries(a)){
  assert(!/[\\/]/.test(name)&&!name.includes('..'));
  if(!name.endsWith('.kicad_prl'))assert.equal(hash(j(d,name)),h,name);
 }
}
function plane(s,work){
 const q=read(j(work,'plane-final.json'));
 assert.equal(q.dispatch,hash(j(work,'first/dispatch.json')));
 assert.equal(q.geometry,hash(j(work,'first/geometry.json')));
 const issues=Object.keys(q.planes).filter(n=>q.planes[n].missing.length||q.planes[n].groups.length!==1);
 assert.deepEqual(q.issues,issues);return issues;
}
function original(work,spec,tag){
 const {dir,copy,exec,cli,write}=require('./lib.cjs');
 const folder=j(work,'rule-check'),d=j(work,tag),src=j(d,'candidate/board.kicad_pcb'),board=j(folder,'board.kicad_pcb');
 dir(folder);copy(src,board);
 const r={pcb:hash(src),rules:{},results:{}};
 for(const file of ['board.kicad_pro','board.kicad_dru']){
  if(!spec.inputs[file])continue;
  const f=j(folder,file);copy(j(d,'input',file),f);
  assert.equal(hash(f),spec.inputs[file]);r.rules[file]=hash(f);
 }
 for(const k of ['refill','reopen']){
  const f=j(folder,k+'.json');
  exec(work,cli,['pcb','drc','--format','json','--severity-all','--all-track-errors',...(k==='refill'?['--refill-zones']:[]),'-o',f,board]);
  assert.equal(hash(board),r.pcb);
  r.results[k]={sha256:hash(f),counts:tally(read(f))};
 }
 write(j(folder,'review.json'),r);
}
function rules(work,spec,pcb){
 if(spec.mode==='R'&&!spec.inputs['board.kicad_dru'])return true;
 const folder=j(work,'rule-check'),r=read(j(folder,'review.json'));
 assert.equal(r.pcb,pcb);assert.equal(hash(j(folder,'board.kicad_pcb')),pcb);
 for(const ext of ['pro','dru']){
  const name='board.kicad_'+ext;if(!spec.inputs[name])continue;
  assert.equal(hash(j(folder,name)),spec.inputs[name]);assert.equal(r.rules[name],spec.inputs[name]);
 }
 return ['refill','reopen'].map(mode=>{
  const f=j(folder,mode+'.json'),c=tally(read(f));
  assert.equal(hash(f),r.results[mode].sha256);assert.deepEqual(c,r.results[mode].counts);
  return clean(c);
 }).every(Boolean);
}
function guards(spec,base,details,request){
 if(!base)return;
 const {mode,roles}=request;
 if(mode==='silk')return;
 const prev=base.modules,next=details.modules;
 const changed=[...new Set([...Object.keys(prev),...Object.keys(next)])].filter(k=>prev[k]!==next[k]).map(k=>k.slice(0,-5));
 assert(changed.every(k=>roles.includes(k)),'unassigned module changed: '+changed);
 if(mode==='local')assert.equal(details.plan,base.plan,'local repair cannot change the plan');
 if(mode==='interface')for(const key of Object.keys(base.roles))if(!roles.includes(key)){
  assert.deepEqual(details.roles[key],base.roles[key],'out-of-scope interface change '+key);
 }
 if(mode!=='replan'){
  assert.deepEqual(Object.keys(prev).sort(),Object.keys(next).sort(),'role roster changed');
  assert.equal(details.frames,base.frames,'orientation change needs a replan');
  assert.deepEqual(details.anchor,base.anchor,'anchor change needs a replan');
 }
 if(mode==='interface')assert(roles.includes('lead')&&roles.length>=2);
 if(mode==='replan')assert(roles.includes('lead'));
 assert(details.geometry!==base.geometry,'no geometry change');
 return changed;
}
function details(work,spec){
 const f=n=>j(work,'first',n),c=read(f('commit.json')),sub=read(f('submission.json')),plan=read(f('plan.json')),owners=read(f('owners.json'));
 assert.equal(hash(f('commit.json')),sub.commit);
 assert.equal(c.plan,hash(f('plan.json')));assert.equal(c.owners,hash(f('owners.json')));
 assert.deepEqual(c.modules,manifest(f('modules')));
 const keys=Object.keys(c.modules).map(k=>k.slice(0,-5));
 assert.deepEqual(keys.sort(),Object.keys(owners).sort());
 assert(Object.values(owners).every(s=>typeof s==='string'&&s.trim()));
 const local={};
 for(const key of keys){
  if(spec.mode==='R')local[key]=Object.keys(c.history).filter(x=>x.startsWith(key+'-')).length;
  if(spec.mode==='A')local[key]=fs.readdirSync(j(work,'checks',key)).length;
  if(spec.mode==='B')local[key]=null;
 }
 const geometry=spec.mode==='B'?hash(f('board.kicad_pcb')):hash(f('geometry.json'));
 assert.equal(geometry,spec.mode==='B'?sub.pcb:sub.geometry);
 return {roles:plan.roles,modules:c.modules,plan:c.plan,frames:c.frames||null,anchor:plan.anchor||{},geometry,owners,local,commit:sub.commit};
}
function measure(work,spec,opts={}){
 const {mode,id,inputs}=spec,silk=!!opts.electrical;
 const s=mode==='A'||silk?null:read(j(work,'score.json'));
 const tag=s?.tag||'grade';assert(/^[a-z][a-z0-9_]*$/.test(tag));
 const d=j(work,tag),c=j(d,'candidate'),pcb=hash(j(c,'board.kicad_pcb'));
 if(mode==='R')assert.equal(hash(j(c,'board.kicad_pro')),inputs['board.kicad_pro']);
 const m=read(j(d,'connectivity.json'));
 for(const k of ['vias','unconnected','length_mm'])assert(Number.isFinite(m[k])&&m[k]>=0,k);
 assert(Number.isInteger(m.unconnected));
 let native=null,prior=true,raw=null,extra=true,issues=[],interfaces=[],comparison=null,ports=null;
 if(!silk){
  native=read(j(c,'checks.json'));artifacts(c,native.artifacts);
  assert.equal(native.artifacts['board.kicad_pcb'],pcb);
  const sub=read(j(work,'first/submission.json'));
  if(s){assert.equal(s.pcb,pcb);assert.equal(s.commit,sub.commit);assert.deepEqual(m,s.metrics);assert.equal(s.release,false)}
  if(mode==='R'){
   assert.equal(s.id,id+'R');assert.deepEqual(read(j(work,'first/input/task.json')).source,inputs);
   const intake=read(j(work,'../../intake.json'));
   assert.equal(intake.status,'CLEAR');assert.equal(intake.id,id);assert.deepEqual(intake.inputs,inputs);
   issues=plane(s,work);extra=rules(work,spec,pcb);
   raw=s.status;prior=raw==='CONNECTED_REVIEW';
  }else{
   extra=rules(work,spec,pcb);
   const a=read(j(d,'run.json')),g=read(j(d,'grade.json'));
   assert.deepEqual(a.names,[id]);assert.deepEqual(a.source[id],inputs);
   assert.equal(g.case,id);assert.equal(g.submission,hash(j(work,'first/board.kicad_pcb')));
   const files=evidence(j(d,'input'));delete files['native.log'];assert.deepEqual(files,inputs);
   if(inputs['board.kicad_dru'])assert.equal(hash(j(c,'board.kicad_dru')),inputs['board.kicad_dru']);
   if(g.metrics)assert.deepEqual(g.metrics,m);
   comparison=g.comparison?.status||null;
   raw=s?s.summary:g.status;prior=g.status==='REVIEW'&&(!s||s.summary==='CONNECTED_REVIEW');
  }
  if(mode!=='A'){
   const plan=read(j(work,'first/plan.json'));
   ports=plan.ports.length;
   interfaces=Object.values(sub.interfaces).flat();
   if(sub.pre.length)prior=false;
  }
 }else{
  const q=read(j(d,'result.json')),prev=opts.electrical;
  assert(mode==='R'&&!inputs['board.kicad_dru']);
  assert.equal(q.base,opts.parent.pcb);assert.equal(q.board,pcb);
  assert.equal(q.moves,hash(j(work,'moves.json')));assert.equal(q.rules,inputs['board.kicad_pro']);
  assert(q.unchanged&&Object.keys(q.streams).length>=5&&Object.values(q.streams).every(([a,b])=>a===b));
  assert.deepEqual(m,read(j(opts.source,prev.tag,'connectivity.json')));
  assert.notEqual(pcb,q.base);
  prior=prev.pass;raw=prev.raw;ports=prev.ports;issues=prev.planeIssues;extra=prev.rulesOK;
 }
 const counts={},warnings={};
 for(const kind of ['refill','reopen']){
  const report=read(j(c,kind+'.json'));counts[kind]=tally(report);
  if(native)assert.deepEqual(counts[kind],native[kind]);
  if(s)assert.deepEqual(counts[kind],s[kind]);
  if(kind==='reopen')for(const x of report.violations)if(x.severity==='warning')warnings[x.type]=(warnings[x.type]||0)+1;
 }
 const file=j(d,'cam/cam.json');let cam=null;
 if(exists(file)){
  const g=read(file);
  assert.equal(g.source,pcb);artifacts(j(d,'cam'),g.artifacts);
  assert(g.probes>0);
  if(mode==='A'){
   const list=read(j(d,'cam/board-job.gbrjob')).FilesAttributes.filter(a=>a.FileFunction.startsWith('Copper,'));
   assert.equal(list.length,spec.layers);assert.equal(new Set(g.copper).size,spec.layers);
   for(let i=0;i<spec.layers;i++)assert(list.some(a=>a.FileFunction.split(',')[1]==='L'+(i+1)&&a.Path===g.copper[i]&&g.artifacts[a.Path]));
  }else{
   assert(g.artifacts['board-F_Cu.gbr']&&g.artifacts['board-B_Cu.gbr']);
   if(spec.layers===4)assert(g.artifacts['board-In1_Cu.gbr']&&g.artifacts['board-In2_Cu.gbr']);
  }
  if(g.plated_drills)assert(g.artifacts['board-PTH.drl']);
  if(s)assert.equal(hash(file),s.cam.sha256);
  if(mode!=='B'){
   const verified=read(j(d,'verified.json'));
   assert.equal(verified.pcb,pcb);assert.equal(verified.probes.length,g.probes);
   assert.equal(verified.expected_pth,g.plated_drills);
  }
  cam={opens:g.opens,shorts:g.shorts,missing:g.missing,probes:g.probes,drills:g.plated_drills};
  if(silk)assert.deepEqual(cam,opts.electrical.cam);
 }else assert(mode==='B'&&!prior,'missing CAM');
 const nativeOK=(!native||(native.status==='REVIEW'&&!native.project_exclusions&&!native.ignored.includes('unconnected_items')))&&Object.values(counts).every(clean);
 const pass=!!(prior&&extra&&nativeOK&&!m.unconnected&&!interfaces.length&&!issues.length&&cam&&!cam.opens.length&&!cam.shorts.length&&!cam.missing.length);
 return {tag,pcb,raw,comparison,pass,release:false,opens:m.unconnected,refill:counts.refill,reopen:counts.reopen,warnings,
  silk:Object.entries(warnings).reduce((n,[k,v])=>n+(k.startsWith('silk_')?v:0),0),
  cam,planeIssues:issues,rulesOK:extra,ports,interfaceIssues:interfaces.length,length_mm:m.length_mm,vias:m.vias};
}
module.exports={original,guards,measure,details};
