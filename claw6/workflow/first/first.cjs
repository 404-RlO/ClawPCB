'use strict';
const copySnapshot=require('./copy.cjs');
// Claw6 first-assembly protocol for the KiCad mil fixture format.
// The only geometry written below comes from the lead and module submissions.
const fs=require('node:fs'),p=require('node:path'),cp=require('node:child_process');
const assert=require('node:assert/strict'),crypto=require('node:crypto');
const {join}=p,read=f=>JSON.parse(fs.readFileSync(f,'utf8').replace(/^\uFEFF/,''));
const write=(f,v)=>fs.writeFileSync(f,typeof v==='string'?v:JSON.stringify(v,null,2)+'\n',{flag:'wx'});
const hash=f=>crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');
const manifest=d=>Object.fromEntries(fs.readdirSync(d,{withFileTypes:true}).filter(e=>e.isFile()).map(e=>[e.name,hash(join(d,e.name))]));
const home=p.resolve(process.env.CLAW5_HOME||join(__dirname,'../../../claw5'));
const ev=join(home,'benchmark/evaluator'),ki=join(home,'.local/kicad/bin');
const py=join(home,'.venv/Scripts/python.exe'),kpy=process.env.KICAD_PYTHON||join(ki,'python.exe');
const run=(exe,args)=>cp.execFileSync(exe,args,{stdio:'inherit',windowsHide:true,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1',KICAD_PYTHON:kpy,KICAD_CLI:process.env.KICAD_CLI||join(ki,'kicad-cli.exe')}});
function taskGraph(task){
  const nets={},parts={};
  for(const [ref,v] of Object.entries(task.parts)){
    const links=[];
    for(const [pin,n] of v.pads)if(n){(nets[n]??=[]).push(ref+'.'+pin);links.push(n)}
    parts[ref]={name:v.value,footprint:v.footprint,nets:[...new Set(links)],unused:v.pads.length-links.length};
  }
  const degree=Object.fromEntries(Object.entries(nets).map(([n,v])=>[n,v.length]));
  return {board:task.name,size:task.size_mil,layers:task.layers,parts,nets,degree,
    theoretical:Object.values(degree).reduce((s,x)=>s+x-1,0),
    single:Object.keys(nets).filter(n=>degree[n]===1)};
}
function planCheck(task,plan){
  const graph=taskGraph(task),refs=Object.keys(plan.anchor);
  assert(plan.purpose&&Object.keys(plan.roles).length>0);
  for(const [role,m] of Object.entries(plan.roles)){
    assert(/^[a-z][a-z0-9_]*$/.test(role)&&role!=='lead'&&m.task&&m.refs.length);
    refs.push(...m.refs);
    assert(m.nets.every(n=>Object.hasOwn(graph.nets,n)));
  }
  assert.deepEqual(refs.sort(),Object.keys(task.parts).sort(),'assign every part exactly once');
  return graph;
}
function collect(task,plan,dir){
  const graph=planCheck(task,plan),place={...plan.anchor},routes=[],vias=[];
  const roles=[...Object.keys(plan.roles),'lead'];
  assert.deepEqual(fs.readdirSync(dir).sort(),roles.map(k=>k+'.json').sort());
  for(const role of roles){
    const m=read(join(dir,role+'.json')),r=plan.roles[role];
    assert.deepEqual(Object.keys(m.place).sort(),[...(r?.refs||[])].sort(),role+' ownership');
    for(const [ref,pose] of Object.entries(m.place))place[ref]=pose;
    for(const [n,...rest] of [...m.routes,...m.vias])assert(Object.hasOwn(graph.nets,n)&&(!r||r.nets.includes(n)),role+' invalid net '+n);
    routes.push(...m.routes);vias.push(...m.vias);
  }
  for(const pose of Object.values(place))assert(pose.length===3&&pose.every(Number.isFinite)&&[0,180].includes(pose[2]));
  for(const [n,l,w,...pts]of routes)assert(Number.isInteger(l)&&l>0&&l<=task.layers&&Number.isFinite(w)&&w>=8&&pts.length>=2&&pts.every(a=>a.length===2&&a.every(Number.isFinite)));
  for(const v of vias)assert(v.length===3&&v.slice(1).every(Number.isFinite));
  return {place,routes,vias};
}
function project(task,text,m){
  assert(task.mode==='B'&&task.unit==='mil'&&[2,4].includes(task.layers));
  assert(!/\((?:segment|arc|via|zone)\s/.test(text),'input must be blank');
  const layers=task.layers===2?['F.Cu','B.Cu']:['F.Cu','In1.Cu','In2.Cu','B.Cu'];
  const nets=Object.fromEntries(Array.from(text.matchAll(/^\(net (\d+) "([^"]+)"\)/gm),a=>[a[2],Number(a[1])]));
  const mm=x=>+(x*.0254).toFixed(6);
  const xy=([x,y])=>[x,y].map((v,i)=>+(v*.0254+task.origin_mm[i]).toFixed(6)).join(' ');
  const seen=[];
  const lines=text.trimEnd().split(/\r?\n/);
  for(let i=0;i<lines.length;i++)if(lines[i].startsWith('(footprint ')){
    const ref=lines[i+1].match(/^\(property "Reference" "([^"]+)"/)?.[1];
    assert(ref&&m.place[ref]&&!seen.includes(ref),'unsupported fixture');
    seen.push(ref);
    const pose=m.place[ref],angle=pose[2];
    assert(/\(at [^)]+\)$/.test(lines[i]));
    lines[i]=lines[i].replace(/\(at [^)]+\)$/,'(at '+xy(pose)+' '+angle+')');
    // The J fixtures permit a half turn only. Pad shapes retain the same orientation modulo 180 degrees.
  }
  assert.deepEqual(seen.sort(),Object.keys(task.parts).sort());
  let out=lines.join('\n').slice(0,-1)+'\n';
  for(const [n,layer,w,...pts] of m.routes){
    assert(nets[n]);
    for(let i=1;i<pts.length;i++)out+='(segment (start '+xy(pts[i-1])+') (end '+xy(pts[i])+') (width '+mm(w)+') (layer "'+layers[layer-1]+'") (net '+nets[n]+'))\n';
  }
  for(const [n,x,y] of m.vias){
    assert(nets[n]);out+='(via (at '+xy([x,y])+') (size 0.6096) (drill 0.3048) (layers "F.Cu" "B.Cu") (net '+nets[n]+'))\n';
  }
  return out+')\n';
}
function verifyInput(id){
  const spec=read(join(home,'benchmark/constraints/J.lock.json'))[id];
  assert(spec?.mode==='B'&&spec.split==='dev','only unlocked development exercises');
  assert.deepEqual(manifest('input'),spec.inputs,'different input');
}
const planner=require('./planning.cjs');
function newSurvey(task){
  const facts=planner.survey(task);
  write('survey.json',facts);
  write('plan.template.json',planner.draft(facts));
}
function brief(id){
  assert(!fs.existsSync('dispatch.json'),'plan already dispatched');
  verifyInput(id);
  const task=read('input/task.json'),plan=read('plan.json');
  const graph=planCheck(task,plan);
  const contract=planner.check(task,plan);
  require('./map.cjs').output(task,plan,contract);
  const guide=fs.readFileSync(join(__dirname,'principles.md'),'utf8').replaceAll('../../tool/view.cjs',JSON.stringify(p.relative(process.cwd(),join(__dirname,'view.cjs')).split(p.sep).join('/')));
  for(const [name,r] of Object.entries(plan.roles)){
    write('tasks/'+name+'.md',[require('./experience.cjs')()+guide,plan.purpose,JSON.stringify(plan.anchor),name+' '+r.refs.join(' ')+' '+r.task,planner.brief(plan,contract,name)].join('\n\n'));
  }
  write('dispatch.json',{id,contract,inputs:manifest('input'),plan:hash('plan.json'),tasks:manifest('tasks'),issued:new Date().toISOString(),graph});
}
function freeze(id){
  assert(!fs.existsSync('first'),'EEXIST: first snapshot is frozen');
  verifyInput(id);
  const dispatch=read('dispatch.json');
  assert.deepEqual([dispatch.id,dispatch.inputs,dispatch.plan,dispatch.tasks],[id,manifest('input'),hash('plan.json'),manifest('tasks')]);
  assert.deepEqual(planner.check(read('input/task.json'),read('plan.json')),dispatch.contract);
  const owners=read('owners.json');
  const assigned=['lead',...Object.keys(read('plan.json').roles)];
  assert(assigned.every(k=>typeof owners[k]==='string'&&owners[k].trim()),'missing assignment');
  fs.mkdirSync('first');
  for(const f of ['dispatch.json','plan.json','owners.json'])fs.copyFileSync(f,'first/'+f);
  for(const f of ['modules','input','tasks'])copySnapshot(f,'first/'+f);
  const src=read('first/input/task.json'),plan=read('first/plan.json');
  const stamp={id,at:new Date().toISOString(),inputs:manifest('first/input'),modules:manifest('first/modules'),tasks:manifest('first/tasks'),plan:hash('first/plan.json'),dispatch:hash('first/dispatch.json'),owners:hash('first/owners.json')};
  write('first/commit.json',stamp);
  const m=collect(src,plan,'first/modules');
  write('first/board.kicad_pcb',project(src,fs.readFileSync('first/input/board.kicad_pcb','utf8'),m));
  fs.copyFileSync('first/input/board.kicad_pro','first/board.kicad_pro');
  const pre=require('./view.cjs').view(m,'first');
  const issues=reviewAll(src,plan);
  write('first/submission.json',{interfaces:issues,commit:hash('first/commit.json'),pcb:hash('first/board.kicad_pcb'),pre});
  console.log(stamp.id,stamp.at,hash('first/board.kicad_pcb'));
}
function reviewAll(t,p){return Object.fromEntries([...Object.keys(p.roles),'lead'].map(k=>[k,planner.review(t,p,k,read('first/modules/'+k+'.json'))]))}
function verify(id){
  const s=read('first/commit.json'),f=read('first/submission.json');
  assert.equal(hash('first/board.kicad_pro'),s.inputs['board.kicad_pro']);
  assert.deepEqual(s,{id,at:s.at,inputs:manifest('first/input'),modules:manifest('first/modules'),tasks:manifest('first/tasks'),plan:hash('first/plan.json'),dispatch:hash('first/dispatch.json'),owners:hash('first/owners.json')});
  const b=read('first/dispatch.json');
  assert.deepEqual([id,s.inputs,s.tasks,s.plan],[b.id,b.inputs,b.tasks,b.plan]);
  assert.equal(hash('first/commit.json'),f.commit);assert.equal(hash('first/board.kicad_pcb'),f.pcb);
  const task=read('first/input/task.json'),m=collect(task,read('first/plan.json'),'first/modules');
  if(b.contract||read('first/plan.json').method){
    const plan=read('first/plan.json');assert.deepEqual(planner.check(task,plan),b.contract);
    assert.deepEqual(reviewAll(task,plan),f.interfaces);
  }
  assert(project(task,fs.readFileSync('first/input/board.kicad_pcb','utf8'),m)===fs.readFileSync('first/board.kicad_pcb','utf8'));
  return f;
}
function grade(id,tag){
  verify(id);verifyInput(id);
  assert(/^[a-z][a-z0-9_]{0,30}$/.test(tag));
  const dest=p.resolve(tag);
  assert(!fs.existsSync(dest)&&!fs.existsSync('score.json'),'never replace a first score');
  run(py,['-B',join(ev,'bench.py'),'grade',dest,id,'--candidate',p.resolve('first/board.kicad_pcb')]);
  run(kpy,['-B',join(ev,'native.py'),'measure',join(dest,'candidate'),join(dest,'connectivity.json')]);
  write('score.json',require('./score.cjs').score(id,tag,verify(id)));
}
function main([cmd,id,arg]){
  if(cmd==='init'){
    assert(fs.readdirSync('.').length===0,'init needs a fresh empty case folder');
    const spec=read(join(home,'benchmark/constraints/J.lock.json'))[id];
    assert(spec?.mode==='B'&&spec.split==='dev');
    run(py,['-B',join(ev,'bench.py'),'pack',p.resolve('pack'),id]);
    fs.renameSync('pack/'+id,'input');
    for(const d of ['tasks','modules','panels'])fs.mkdirSync(d);
    write('graph.json',taskGraph(read('input/task.json')));newSurvey(read('input/task.json'));
    return;
  }
  if(cmd==='survey'){
    verifyInput(id);const task=read('input/task.json');newSurvey(task);return;
  }
  if(cmd==='plan'){
    assert(!fs.existsSync('dispatch.json'),'plan already dispatched');
    verifyInput(id);const task=read('input/task.json'),plan=read('plan.json');planCheck(task,plan);
    const contract=planner.check(task,plan);require('./map.cjs').output(task,plan,contract);console.log(contract.cross);return;
  }
  if(cmd==='brief')return brief(id);
  if(cmd==='freeze')return freeze(id);
  if(cmd==='grade')return grade(id,arg||'grade');
  assert(cmd==='audit');
  const result=read('score.json');
  assert.deepEqual(result,require('./score.cjs').score(id,result.tag,verify(id)));
  console.log(result);
}

module.exports={collect,taskGraph,planCheck,project,verify,manifest,read,hash,write};
if(require.main===module)main(process.argv.slice(2));
