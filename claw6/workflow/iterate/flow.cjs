'use strict';
const {j,fs,assert,home,exists,read,write,dir,hash,copy,manifest,evidence,exec,py,kpy,verify,roster,config}=require('./lib.cjs');
const learning=require('./learning.cjs'),policy=require('./policy.cjs');
const log=require('./ledger.cjs'),fixed=require('./fixed.cjs'),inspect=require('./evidence.cjs');
const first=j(home,'workflow/first/first.cjs'),intake=j(home,'workflow/intake');
const node=(cwd,file,...args)=>exec(cwd,process.execPath,[file,...args]);
function src(b,s,r){return log.paths(b,s,r.n).work}
function prepare(b,s,state){
 const {pending:h,rows}=state,t=h.ticket,{run,work,root}=log.paths(b,s,h.n);
 assert(!exists(root));
 const parent=rows[t.base],from=parent&&src(b,s,parent);
 if(t.mode==='silk'){
  fs.mkdirSync(work,{recursive:true});
  const c=j(from,parent.q.tag,'candidate');
  exec(work,kpy,['-B',j(__dirname,'labels.py'),c]);
  for(const side of ['F','B'])fixed.view(j(c,'board.kicad_pcb'),j(work,side+'-before.svg'),[side+'.Mask',side+'.Silkscreen']);
 }else{
  if(s.mode==='R'){
   const rd=j(state.root,'R'+h.n),params=t.board||rows[0]?.ticket.board;
   assert.equal(params.case,s.id);
   if(h.n)assert.deepEqual(params,rows[0].ticket.board);
   const frames=t.frames||h.n&&read(j(from,'frames.json'))||{};
   write(j(rd,'board.json'),params);write(j(rd,'frames.json'),frames);
   const output=exec(home,process.execPath,[j(intake,'start.cjs'),run,j(rd,'board.json'),j(rd,'frames.json')],[0,2]);
   if(!exists(j(root,'intake.json'))){write(j(rd,'blocked.txt'),output);throw Error('input blocked; record a stop with reason')}
  }else{
   fs.mkdirSync(work,{recursive:true});
   if(s.mode==='B')node(work,first,'init',s.id);
   else inDir(work,()=>fixed.init(s));
  }
  if(parent){
   copy(j(from,'first/plan.json'),j(work,'plan.json'));
   for(const file of Object.keys(parent.info.modules))copy(j(from,'first/modules',file),j(work,'modules',file));
   copy(j(from,'first/owners.json'),j(work,'owners.previous.json'));
  }
 }
 const note=b.suite==='learn'&&t.mode!=='silk'?policy.advice(b.pool,s):'';
 if(note)write(j(work,'experience.md'),note);
 const locked=initial(s,root,work,t);
 if(note)locked.experience=hash(j(work,'experience.md'));
 write(j(state.root,'R'+h.n,'setup.json'),{opened:hash(j(state.root,'R'+h.n,'open.json')),locked});
 console.log('R'+h.n,t.mode,work);
 if(note)console.log(note);
}
function initial(s,root,work,t){
 if(t.mode==='silk')return {labels:hash(j(work,'labels.json'))};
 if(s.mode==='R'){
  const inputs=manifest(j(work,'input'));delete inputs['profile.json'];
  return {tools:evidence(j(root,'tool')),adapter:evidence(j(root,'adapter')),protocol:hash(j(root,'protocol.sha256')),
   intake:hash(j(root,'intake.json')),board:hash(j(work,'case.json')),frames:hash(j(work,'frames.json')),inputs};
 }
 return {inputs:evidence(j(work,'input')),survey:hash(j(work,'survey.json'))};
}
function verifyStart(b,state,s,root,work){
 const h=state.pending,d=j(state.root,'R'+h.n),v=read(j(d,'setup.json'));
 assert.equal(v.opened,hash(j(d,'open.json')));
 const expected=initial(s,root,work,h.ticket);
 const note=b.suite==='learn'&&h.ticket.mode!=='silk'?policy.advice(b.pool,s):'';
 const file=j(work,'experience.md');
 assert.equal(exists(file),!!note,'missing or unexpected experience');
 if(note){
  assert.equal(fs.readFileSync(file,'utf8'),note,'changed experience');
  expected.experience=hash(file);
  if(exists(j(work,'dispatch.json'))){
   const roles=Object.keys(read(j(work,'plan.json')).roles);
   for(const k of roles)assert(fs.readFileSync(j(work,'tasks',k+'.md'),'utf8').startsWith(note),'missing task experience');
  }
 }
 assert.deepEqual(v.locked,expected,'input, context or adapter changed after begin');
}
function inDir(d,fn){
 const old=process.cwd();process.chdir(d);try{return fn()}finally{process.chdir(old)}
}
function submit(b,s,state){
 const {pending:h,rows}=state,{work,root}=log.paths(b,s,h.n),t=h.ticket;
 const parent=rows[t.base],firstRound=h.n===0;
 const marker=j(state.root,'R'+h.n,'submit.json');
 assert(!exists(marker),'only one full merge per round');
 verifyStart(b,state,s,root,work);
 const silk=t.mode==='silk',owners=read(j(work,'owners.json'));
 if(silk){
  assert.deepEqual(Object.keys(owners),['silk']);assert(owners.silk.trim());
  const moves=read(j(work,'moves.json')),inventory=read(j(work,'labels.json'));
  assert(Object.keys(moves).length&&Object.keys(moves).every(k=>Object.hasOwn(inventory,k)));
 }else{
  const modules=manifest(j(work,'modules'));
  assert.deepEqual(Object.keys(owners).sort(),Object.keys(modules).map(x=>x.slice(0,-5)).sort());
  assert(Object.values(owners).every(v=>typeof v==='string'&&v.trim()));
  assert(!exists(j(work,'first')),'cannot import existing merge');
  if(!firstRound){
   const plan=read(j(work,'plan.json'));
   inspect.guards(s,parent.info,{modules,roles:plan.roles,plan:hash(j(work,'plan.json')),anchor:plan.anchor||{},
    frames:s.mode==='R'?hash(j(work,'frames.json')):null,geometry:null},t);
  }
 }
 const frozen=()=>silk?{owners:hash(j(work,'owners.json')),moves:hash(j(work,'moves.json'))}:
  {owners:hash(j(work,'owners.json')),modules:manifest(j(work,'modules')),plan:hash(j(work,'plan.json')),dispatch:hash(j(work,'dispatch.json'))};
 const stamp=frozen();write(marker,stamp);
 if(silk){
  const from=src(b,s,parent),board=j(from,parent.q.tag,'candidate'),base=src(b,s,rows[parent.electrical]);
  exec(work,py,['-B',j(__dirname,'silk.py'),base,board,work]);
  for(const side of ['F','B'])fixed.view(j(work,'grade/candidate/board.kicad_pcb'),j(work,side+'-after.svg'),[side+'.Mask',side+'.Silkscreen']);
 }else if(s.mode==='R'){
  const f=j(root,'adapter/finish.cjs');
  node(work,f,'freeze');
  exec(work,process.execPath,[f,'measure'],[0,2]);
  const ground=exec(work,py,['-B',j(intake,'plane.py'),'@final'],[0,2]);
  write(j(work,'plane-final.json'),JSON.parse(ground));
  if(s.inputs['board.kicad_dru'])node(work,j(intake,'check-rules.cjs'),work);
  const score=read(j(work,'score.json'));
  if(score.cam.shorts.length)write(j(work,'tie-notes.json'),JSON.parse(exec(work,kpy,['-B',j(intake,'ties.py')])));
 }else{
  if(s.mode==='A')inDir(work,()=>{fixed.freeze(s);fixed.grade(s)});
  else for(const k of ['freeze','grade','audit'])node(work,first,k,s.id);
  inspect.original(work,s,'grade');
 }
 assert.deepEqual(frozen(),stamp);
 verifyStart(b,state,s,root,work);
 assert.equal(verify(),b.fingerprint);
 // Check all ancestors again after native tools have closed their files.
 const fresh=log.history(b,s);assert.deepEqual(fresh.pending,h);
 const q=log.finish(b,s,fresh);
 console.log(JSON.stringify(q,null,2));
}
function main([cmd,name,id,extra,series]){
 const signature=verify();
 if(cmd==='verify'||cmd==='inventory'){
  const all=roster('full'),groups={};
  for(const r of all){const k=[r.mode,r.split,r.layers+'L'].join('/');groups[k]=(groups[k]||0)+1}
  console.log(config,signature,all.length,groups);return;
 }
 if(cmd==='init'&&learning.paired(id)){
  const made=learning.init(name,signature,id,extra,series);
  console.log('registered',made.list.length,made.sha,made.series||'control',made.generation||0);return;
 }
 if(cmd==='init')assert(['full','standard','derived'].includes(id),'init batch full | standard | derived');
 const b=cmd==='init'?log.batch(name,signature,id):learning.load(name,signature);
 if(cmd==='compare'){
  console.log(JSON.stringify(learning.compare(b,learning.load(id,signature)),null,2));return;
 }
 if(cmd==='init'){console.log('registered',b.list.length,b.sha);return}
 const report=j(b.root,'final.json');
 if(['report','audit','final'].includes(cmd)){
  const adaptive=learning.paired(b.suite);
  if(adaptive)learning.verifyParents(b);
  const v=adaptive&&cmd==='final'?learning.close(b):adaptive&&exists(report)?learning.checkClosed(b):log.summary(b);
  if(!adaptive&&cmd==='final'){assert(v.complete,'pending cases');write(report,v)}
  if(exists(report))assert.deepEqual(read(report),v);
  if(cmd==='report'){
   if(id)write(id,v);else console.log(JSON.stringify(v,null,2));
  }
  else console.log(v.registered,v.complete?'closed':'in progress',JSON.stringify(v.groups));
  return;
 }
 assert(!exists(report),'closed batch');
 const s=b.list.find(x=>x.id===id);assert(s,'unregistered ID');
 if(cmd==='stop'){log.stop(b,s,extra);return learning.maybeClose(b)}
 if(cmd==='begin'||cmd==='begin-heldout'){
  assert.equal(cmd==='begin-heldout',s.split==='heldout','heldout requires explicit separate command');
  const ticket=extra?read(extra):{mode:'first'};
  if(s.mode==='R'&&ticket.mode==='first')assert(ticket.board?.case===s.id,'provide derived case configuration');
  const state=log.open(b,s,ticket);
  prepare(b,s,state);return;
 }
 const state=log.history(b,s);
 if(cmd==='status'){
  console.log(JSON.stringify({id,rows:state.rows.map(v=>({n:v.n,q:v.q,local:v.info.local,elapsed:v.elapsed})),pending:state.pending?.n,closed:!!state.stop},null,2));return;
 }
 assert(state.pending&&!state.stop,'no active round');
 const {work,root}=log.paths(b,s,state.pending.n);
 verifyStart(b,state,s,root,work);
 if(cmd==='submit'){submit(b,s,state);return learning.maybeClose(b)}
 assert(s.mode==='A'&&['brief','check','seal'].includes(cmd),'use existing board adapter for local work');
 inDir(work,()=>cmd==='brief'?fixed.brief():fixed.check(s,extra,cmd==='seal'));
}
module.exports={main,prepare,submit,initial};
if(require.main===module)main(process.argv.slice(2));
