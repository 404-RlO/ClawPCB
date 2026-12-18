'use strict';
const copySnapshot=require('../first/copy.cjs');
// Fixed placement. One owner per net. Only the lead and the current role are visible locally.
const {fs,assert,j,read,write,hash,manifest,dir,exists,exec,py,kpy,cli,ev,member,text,copy}=require('./lib.cjs');
const wd=()=>process.cwd(),io=(...args)=>exec(wd(),kpy,['-B',j(__dirname,'fixed.py'),...args]);
function view(src,out,layers){
 exec(wd(),cli,['pcb','export','svg','--mode-single','--exclude-drawing-sheet','--page-size-mode','2','--layers',layers.concat('Edge.Cuts').join(','),'-o',out,src]);
 assert(fs.statSync(out).size>0);
}
const board='inspect/board.kicad_pcb';
function init(spec){
 exec(wd(),py,['-B',j(ev,'bench.py'),'pack','pack',spec.id],undefined,true);
 fs.renameSync('pack/'+spec.id,'input');
 assert.deepEqual(manifest('input'),spec.inputs);
 copySnapshot('input','inspect');io('survey',board);const s=read('survey.json');
 assert.equal(s.layers.length,spec.layers);
 for(const n of ['modules','tasks','checks','receipts'])dir(n);
 view(board,'before.svg',s.layers);
 write('plan.template.json',{purpose:'',risks:[],roles:{lead:{nets:[],task:''},module:{nets:[],task:''}},netsToAssign:s.nets});
}
function roles(){
 const s=read('survey.json'),p=read('plan.json'),keys=Object.keys(p.roles);
 assert(text(p.purpose)&&Array.isArray(p.risks)&&keys.includes('lead')&&keys.length>=2);
 const nets=[];
 for(const [key,r] of Object.entries(p.roles)){
  assert(member(key)&&text(r.task)&&Array.isArray(r.nets)&&(key==='lead'||r.nets.length));
  nets.push(...r.nets);
 }
 assert.deepEqual(nets.sort(),s.nets,'assign every named net once, including plane and single-pad nets');
 return keys;
}
function brief(){
 assert(!exists('dispatch.json'));
 const p=read('plan.json');
 for(const k of roles()){
  const role=p.roles[k];
  write('tasks/'+k+'.md',require('../first/experience.cjs')()+fs.readFileSync(j(__dirname,'agent.md'),'utf8')+'\n\n'+p.purpose+'\n\n'+k+' · '+role.task+'\n\n'+JSON.stringify(role.nets));
 }
 write('dispatch.json',{inputs:manifest('input'),survey:hash('survey.json'),plan:hash('plan.json'),tasks:manifest('tasks'),issued:new Date().toISOString()});
}
function verify(spec){
 const d=read('dispatch.json');
 assert.deepEqual(d.inputs,spec.inputs);assert.deepEqual(manifest('input'),d.inputs);assert.deepEqual(require('./lib.cjs').evidence('inspect'),d.inputs);
 assert.deepEqual(manifest('tasks'),d.tasks);assert.equal(hash('survey.json'),d.survey);
 assert.equal(hash('plan.json'),d.plan);
}
function combine(keys){
 const p=read('plan.json'),data={routes:[],vias:[]};
 for(const key of keys){
  const m=read('modules/'+key+'.json'),nets=p.roles[key].nets;
  assert.deepEqual(Object.keys(m).sort(),['routes','vias']);
  for(const k of ['routes','vias']){
   assert(Array.isArray(m[k]));
   for(const a of m[k]){assert(Array.isArray(a)&&nets.includes(a[0]),'wrong net owner');data[k].push(a)}
  }
 }
 return data;
}
function stamp(k){
 const f='modules/'+k+'.json',h=hash(f),root='checks/'+k+'/'+h;
 const lead=k==='lead'?null:hash('public.json');
 if(lead)assert.equal(lead,read('receipts/lead.json').module);
 return {root,module:h,lead,dispatch:hash('dispatch.json')};
}
function check(spec,k,seal){
 verify(spec);assert(roles().includes(k));
 const r='receipts/'+k+'.json';assert(!exists(r));
 const c=stamp(k),d=c.root;
 if(!seal&&!exists(d)){
  fs.mkdirSync(d,{recursive:true});
  write(d+'/geometry.json',combine(k==='lead'?[k]:['lead',k]));
  io('emit',board,d+'/geometry.json',d+'/board.kicad_pcb');
  for(const file of Object.keys(spec.inputs))if(!file.endsWith('_pcb'))copy('input/'+file,d+'/'+file);
  exec(wd(),cli,['pcb','drc','--format','json','--refill-zones','--severity-all','--all-track-errors','-o',d+'/drc.json',d+'/board.kicad_pcb']);
  view(d+'/board.kicad_pcb',d+'/after.svg',read('survey.json').layers);
  assert.deepEqual(stamp(k),c);
  write(d+'/stamp.json',{...c,drc:hash(d+'/drc.json'),image:hash(d+'/after.svg')});
 }
 const saved=read(d+'/stamp.json');
 assert.deepEqual(saved,{...c,drc:hash(d+'/drc.json'),image:hash(d+'/after.svg')});
 const q=read(d+'/drc.json'),errors=q.violations.filter(v=>v.severity==='error');
 if(seal){
  if(k==='lead')copy('modules/lead.json','public.json');
  write(r,{...saved,localErrors:errors.length});
 }
 console.log(k,d,'local violations',errors.length,'unmerged opens excluded from local decisions');
}
function freeze(spec){
 verify(spec);const keys=roles(),owners=read('owners.json');
 assert.deepEqual(Object.keys(owners).sort(),[...keys].sort());
 assert.deepEqual(fs.readdirSync('modules').sort(),keys.map(k=>k+'.json').sort());
 for(const k of keys){
  assert(text(owners[k]));
  const r=read('receipts/'+k+'.json'),c=stamp(k);
  assert.equal(r.drc,hash(c.root+'/drc.json'));
  assert.equal(r.image,hash(c.root+'/after.svg'));
  for(const [n,h] of Object.entries(c))assert.equal(r[n],h);
  assert.deepEqual(read(c.root+'/geometry.json'),combine(k==='lead'?[k]:['lead',k]));
 }
 assert.equal(hash('modules/lead.json'),hash('public.json'));
 dir('first');
 for(const f of ['modules','tasks','owners.json','receipts','dispatch.json','plan.json'])copySnapshot(f,'first/'+f);
 write('first/commit.json',{inputs:spec.inputs,modules:manifest('first/modules'),owners:hash('first/owners.json'),plan:hash('first/plan.json'),dispatch:hash('first/dispatch.json'),receipts:manifest('first/receipts'),at:new Date().toISOString()});
 write('first/geometry.json',combine(keys));
 io('emit',board,'first/geometry.json','first/board.kicad_pcb');
 view('first/board.kicad_pcb','first/board.svg',read('survey.json').layers);
 write('first/submission.json',{commit:hash('first/commit.json'),pcb:hash('first/board.kicad_pcb'),geometry:hash('first/geometry.json')});
}
function grade(spec){
 const s=read('first/submission.json');
 assert.equal(s.pcb,hash('first/board.kicad_pcb'));
 // The evaluator can include reference summaries. Never print its stdout in the design context.
 exec(wd(),py,['-B',j(ev,'bench.py'),'grade','grade',spec.id,'--candidate','first/board.kicad_pcb'],[0],true);
 io('verify','grade/candidate/board.kicad_pcb');
 exec(wd(),py,['-B',j(__dirname,'cam.py')]);
}
module.exports={init,brief,check,freeze,grade,view};
