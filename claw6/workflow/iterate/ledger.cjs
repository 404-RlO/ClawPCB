'use strict';
const {fs,j,home,assert,hash,digest,read,write,evidence,exists,dir,now,member,text,limit,config,roster}=require('./lib.cjs');
const {measure,details,guards}=require('./evidence.cjs');
const {publish}=require('./publish.cjs');
const nameOK=n=>typeof n==='string'&&/^[a-z][a-z0-9_]{1,17}$/.test(n)&&!(/^(aux|nul|prn|con|com\d|lpt\d)$/.test(n));
function batch(name,fingerprint,suite){
 assert(nameOK(name),'use 2 to 18 lowercase letters/digits/underscores, start with a letter');
 const root=j(home,'runs',name),f=j(root,'batch.json');
 if(suite){
  const list=roster(suite);
  fs.mkdirSync(j(home,'runs'),{recursive:true});dir(root);write(f,{name,config,fingerprint,limit,suite,started:now(),list});
 }
 const b=read(f);assert.equal(b.name,name);assert.equal(b.fingerprint,fingerprint);
 assert.equal(config,b.config);assert.equal(b.limit,limit);if(!['learn','control'].includes(b.suite))assert.deepEqual(b.list,roster(b.suite));
 return {...b,root,sha:hash(f)};
}
function paths(b,s,n){
 const run=b.name+'_'+s.id.toLowerCase()+(s.mode==='R'?'r':'')+'_'+n;
 const root=j(home,'runs',run),work=j(root,'work',s.id+(s.mode==='R'?'R':''));
 return {run,root,work};
}
function validate(t,s,history){
 const n=history.length;
 assert(n<=limit,'R5 is final');
 if(!n){assert.equal(t.mode,'first');return}
 assert(['local','interface','replan','silk'].includes(t.mode),'repair type');
 assert(Number.isInteger(t.base)&&t.base>=0&&t.base<n,'invalid parent');
 assert(text(t.why)&&text(t.goal)&&text(t.evidence),'record symptom, evidence and expected outcome');
 assert(Array.isArray(t.roles)&&t.roles.length&&t.roles.every(member)&&new Set(t.roles).size===t.roles.length);
 const parent=history[t.base].q;
 if(t.mode==='local'||t.mode==='interface')assert(t.roles.every(k=>Object.hasOwn(history[t.base].info.modules,k+'.json')),'unknown role');
 if(t.mode==='silk'){
  assert(s.mode==='R'&&!s.inputs['board.kicad_dru'],'silk is only permitted on derived boards with supported rules');
  assert(!parent.opens&&parent.rulesOK&&!parent.planeIssues.length&&parent.cam&&!parent.cam.opens.length&&!parent.cam.missing.length);
  assert(['refill','reopen'].every(k=>['errors','opens','excluded','parity'].every(f=>parent[k][f]===0)));
  assert(parent.silk,'no silk warning to correct');
  assert.deepEqual(t.roles,['silk']);
 }else{
  assert(history[t.base].ticket.mode!=='silk','route from an electrical snapshot');
  if(t.mode==='local')assert.equal(t.roles.length,1);
  if(t.mode==='interface')assert(t.roles.includes('lead')&&t.roles.length>=2);
  if(t.mode==='replan')assert(t.roles.includes('lead'));
 }
}
function describe(b,s,rows,h){
 const {work}=paths(b,s,h.n),t=h.ticket;
 const parent=rows[t.base];
 const electrical=t.mode==='silk'?parent.electrical:h.n;
 const source=paths(b,s,electrical).work;
 const info=t.mode==='silk'?{...parent.info,local:{silk:1},owners:read(j(work,'owners.json'))}:details(work,s);
 if(t.mode==='silk'){
  assert.deepEqual(Object.keys(info.owners),['silk']);assert(text(info.owners.silk));
 }
 const changed=h.n?guards(s,parent.info,info,t):null;
 const q=measure(work,s,t.mode==='silk'?{parent:parent.q,source,electrical:rows[electrical].q}:{});
 return {q,info,electrical,changed:changed||null};
}
function records(folder){
 const f=evidence(folder);delete f['result.json'];return f;
}
function history(b,s){
 const root=j(b.root,s.id),rows=[];
 let prev=b.sha,pending=null;
 if(!exists(root)){
  assert(!exists(paths(b,s,0).root),'missing case ledger '+s.id);
  return {rows,prev,root};
 }
 const keys=fs.readdirSync(root).sort();
 for(let n=0;n<=limit;n++){
  const rd=j(root,'R'+n),opened=j(rd,'open.json'),done=j(rd,'result.json');
  if(!exists(rd)){
   assert(!exists(paths(b,s,n).root),'orphaned experiment '+s.id+' R'+n);
   break;
  }
  const h=read(opened);
  assert.equal(h.id,s.id);assert.equal(h.n,n);assert.equal(h.prev,prev);
  assert.equal(h.batch,b.sha);validate(h.ticket,s,rows);
  assert.equal(h.parent,n?rows[h.ticket.base].sha:null);
  if(!exists(done)){pending=h;break}
  const r=read(done),site=paths(b,s,n);
  assert.deepEqual(records(rd),r.record,'changed setup or submission');assert.equal(r.open,hash(opened));assert.equal(r.run,site.run);
  assert.deepEqual(evidence(site.root),r.files,'evidence drift '+s.id+' R'+n);
  const data=describe(b,s,rows,h);
  assert.deepEqual(data,r.data,'invalid round metrics');
  assert(Number.isFinite(r.elapsed)&&r.elapsed>=0&&r.elapsed===(Date.parse(r.end)-Date.parse(h.start))/1000);
  prev=hash(done);rows.push({...data,ticket:h.ticket,n,sha:prev,elapsed:r.elapsed});
 }
 const stopped=j(root,'stop.json'),stop=exists(stopped)?read(stopped):null;
 const allowed=[...rows.map(x=>'R'+x.n),...(pending?['R'+pending.n]:[]),...(stop?['stop.json']:[])];
 assert.deepEqual(keys,allowed.sort(),'unexpected round, gap or extra file');
 if(stop){
  assert.equal(stop.prev,prev);assert(text(stop.reason));
  if(pending){
   assert.deepEqual(stop.record,records(j(root,'R'+pending.n)));
   const site=paths(b,s,pending.n);
   assert.deepEqual(stop.incomplete,exists(site.root)?evidence(site.root):{});
  }
 }
 return {rows,pending,prev,root,stop};
}
function open(b,s,ticket){
 const state=history(b,s),{rows,prev,root}=state,n=rows.length;
 assert(!state.stop&&!state.pending,'stopped or still open');validate(ticket,s,rows);
 if(!exists(root))dir(root);
 const rd=j(root,'R'+n);dir(rd);
 const h={batch:b.sha,id:s.id,n,prev,parent:n?rows[ticket.base].sha:null,ticket,start:now()};
 write(j(rd,'open.json'),h);
 return {...state,pending:h};
}
function finish(b,s,state){
 const {rows,pending:h,root}=state,site=paths(b,s,h.n);
 const data=describe(b,s,rows,h);
 const rd=j(root,'R'+h.n),f=j(rd,'open.json');
 assert.deepEqual(read(f),h);
 const files=evidence(site.root),end=now(),elapsed=(Date.parse(end)-Date.parse(h.start))/1000;
 assert(elapsed>=0);
 publish(j(rd,'result.json'),{run:site.run,open:hash(f),record:records(rd),data,files,end,elapsed});
 return data.q;
}
function stop(b,s,reason){
 const state=history(b,s),{root,prev,pending}=state;
 assert(text(reason)&&!state.stop);
 if(!exists(root))dir(root);
 const v={reason,at:now(),prev};
 if(pending){
  const site=paths(b,s,pending.n);
  v.record=records(j(root,'R'+pending.n));
  v.incomplete=exists(site.root)?evidence(site.root):{};
 }
 publish(j(root,'stop.json'),v);
}
function stats(rows,closed){
 const hit=rows.find(r=>r.q.pass),last=rows.at(-1);
 const at=n=>rows.slice(0,n+1).some(r=>r.q.pass)?true:closed||rows.length>n?false:null;
 return {firstPass:hit?.n??null,R0:at(0),R1:at(1),R3:at(3),R5:at(5),final:last?.q.pass??(closed?false:null),
  rounds:Math.max(0,rows.length-1),seconds:+rows.reduce((s,q)=>s+q.elapsed,0).toFixed(3),
  regressions:rows.filter((r,n)=>n>0&&rows[n-1].q.pass&&!r.q.pass).map(r=>r.n)};
}
function summary(b){
 const known=new Set(['batch.json','final.json',...(b.suite==='learn'?['lessons.md']:[]),...b.list.map(s=>s.id)]);
 assert(fs.readdirSync(b.root).every(k=>known.has(k)),'unregistered case or file in batch directory');
 const entries=b.list.map(s=>{
  const {rows,stop,pending,prev}=history(b,s),closed=!!stop||rows.length===limit+1;
  const status=closed?(stop&&(!rows.length||pending)?'INCOMPLETE':'CLOSED'):pending?'ACTIVE':rows.length?'REVIEW':'PENDING';
  const marks=stats(rows,closed);
  if(closed&&pending)marks.final=false;
  return {id:s.id,split:s.split,mode:s.mode,level:s.level,quality:s.quality,tier:s.tier,status,reason:stop?.reason||null,unfinished:pending?.n??null,
   ...marks,head:prev,closing:stop?hash(j(b.root,s.id,'stop.json')):null,
   measurements:rows.map(({n,q,ticket,elapsed,info,changed})=>({n,...q,mode:ticket.mode,base:ticket.base??null,changed,local:info.local,elapsed}))};
 });
 const groups={},levels={};
 for(const e of entries){
  for(const [dest,key] of [[groups,[e.mode,e.split,e.quality].join('/')],[levels,[e.mode,e.split,e.level].join('/')]]){
   const g=dest[key]??={total:0,closed:0,incomplete:0,R0:0,R1:0,R3:0,R5:0,final:0};
   g.total++;if(['CLOSED','INCOMPLETE'].includes(e.status))g.closed++;
   if(e.status==='INCOMPLETE')g.incomplete++;
   for(const k of ['R0','R1','R3','R5','final'])if(e[k])g[k]++;
  }
 }
 return {version:config,batch:b.sha,release:false,locked:b.fingerprint,registered:b.list.length,
  complete:entries.every(e=>['CLOSED','INCOMPLETE'].includes(e.status)),groups,levels,entries};
}
module.exports={batch,paths,validate,describe,history,open,finish,stop,stats,summary};
