'use strict';
const {fs,j,home,assert,hash,read,exists,roster,config,limit,now,member}=require('./lib.cjs');
const log=require('./ledger.cjs'),policy=require('./policy.cjs');
const {publish}=require('./publish.cjs');
const index=(series,n)=>j(home,'runs','_learning',series,String(n).padStart(6,'0')+'.json');
const result=b=>j(b.root,'final.json');
const paired=s=>['learn','control'].includes(s);
function validName(n){
 assert(typeof n==='string'&&member(n)&&n.length>=2&&n.length<=18,'invalid series or batch name');
}
function choose(ids){
 assert(Array.isArray(ids)&&ids.length,'provide a comma-separated development roster');
 const items=new Map([...roster('full'),...roster('derived')].map(s=>[s.id+(s.mode==='R'?'R':''),s]));
 const list=ids.map(id=>items.get(id));
 assert(list.every(s=>s?.split==='dev'),'only development cases may enter learning or controls');
 assert.equal(new Set(list.map(s=>s.id)).size,list.length,'duplicate board');
 return list;
}
function load(name,signature){
 validName(name);
 const b=log.batch(name,signature);
 if(!paired(b.suite))return b;
 assert.deepEqual(b.list,choose(b.ids));
 if(b.suite==='control'){
  assert(!b.series&&!b.generation&&!b.parent);assert.deepEqual(b.pool,{});
 }else{
  validName(b.series);
  assert(Number.isSafeInteger(b.generation)&&b.generation>=1);
  assert.deepEqual(read(index(b.series,b.generation)),{name,sha:b.sha});
  if(b.generation===1){assert.equal(b.parent,null);assert.deepEqual(b.pool,{})}
  else{
   const prior=read(index(b.series,b.generation-1));validName(prior.name);
   const f=j(home,'runs',prior.name,'final.json');
   assert.equal(b.parent,hash(f));
   const prev=read(f);assert.equal(prev.batch,prior.sha);
   assert.deepEqual(b.pool,prev.learning.next);
  }
 }
 return b;
}
function derive(b){
 const v=log.summary(b);
 if(!v.complete||b.suite!=='learn')return v;
 const cases=v.entries.map((entry,i)=>{
  const spec=b.list[i];
  const types=entry.measurements.map(q=>{
   const w=log.paths(b,spec,q.n).work;
   const expected=policy.advice(b.pool,spec);
   if(q.mode!=='silk'&&expected){
    assert.equal(fs.readFileSync(j(w,'experience.md'),'utf8'),expected);
    const first=j(w,'first');
    for(const k of Object.keys(read(j(first,'plan.json')).roles)){
     assert(fs.readFileSync(j(first,'tasks',k+'.md'),'utf8').startsWith(expected));
    }
   }
   const report=read(j(w,q.tag,'candidate/reopen.json'));
   return report.violations.filter(x=>x.severity==='error').map(x=>x.type);
  });
  const work=log.paths(b,spec,0).work;
  const delivered=exists(j(work,'experience.md'))&&exists(j(b.root,spec.id,'R0','setup.json'));
  return {spec,entry,types,delivered};
 });
 v.learning=policy.summarize(b.pool,cases);
 return v;
}
function markdown(b,v){
 const a=['# 开发批次 '+b.name,'','首稿通过 '+v.entries.filter(e=>e.R0).length+'/'+v.registered+'，最后提交通过 '+v.entries.filter(e=>e.final).length+'/'+v.registered+'。未完成项保留在分母，不更新经验。',''];
 const names=keys=>keys.map(k=>policy.actions[k][0]).join('、')||'无';
 for(const r of v.learning.rows){
  a.push('## '+r.id+' · '+r.group,'',r.offered.length?'已提示 '+names(r.offered)+'。':'本轮未下发历史提示。');
  if(r.skipped)a.push('本题未取得完整记录，不用于学习。');
  else{
   a.push('首稿'+(r.pass?'通过':'未通过')+'，观察项为 '+names(r.initial)+'。末稿'+(r.final?'通过':'未通过')+'，观察项为 '+names(r.last)+'。');
   if(r.strengths.length)a.push('首稿通过时记录到 '+names(r.strengths)+'。');
   for(const p of r.repaired)a.push('修复过的项目为 '+names([p.code])+'。'+policy.repairs[p.mode]);
  }
  a.push('');
 }
 a.push('## 下一批的建议','','只统计建议送达后的观察结果。首稿通过和问题复发都不能单独证明因果。');
 for(const [group,stats] of Object.entries(v.learning.next)){
  const [mode,layers]=group.split('-');
  const choices=policy.select(v.learning.next,{mode,layers:parseInt(layers,10)});
  a.push('','### '+group,'');
  for(const [code,s] of Object.entries(stats)){
   const item=choices.find(t=>t.code===code);
   a.push('- '+names([code])+'，观察到 '+s.seen+' 板，提示后首稿通过且未复发 '+s.clean+' 板，复发或正向模式未通过 '+s.recur+' 板。'+(item?item.grade+'。'+policy.actions[code][1]+(item.remedy?policy.repairs[item.remedy]:''):'本次不下发。'));
  }
 }
 return a.join('\n')+'\n';
}
function checkClosed(b){
 const v=derive(b);assert(v.complete&&exists(result(b)),'previous batch not closed');
 assert.deepEqual(read(result(b)),v,'changed final or learned counters');
 if(b.suite==='learn')assert.equal(fs.readFileSync(j(b.root,'lessons.md'),'utf8'),markdown(b,v));
 return v;
}
function lineage(series,signature,count){
 let pool={},parent=null;
 const seen=new Set();
 for(let i=1;i<=count;i++){
  const ref=read(index(series,i)),b=load(ref.name,signature);
  assert(b.series===series&&b.generation===i&&b.parent===parent);
  assert.deepEqual(b.pool,pool);
  const v=checkClosed(b);
  for(const s of b.list){
   const key=s.inputs['board.kicad_pcb'];
   assert(!seen.has(key),'repeated input');seen.add(key);
  }
  pool=v.learning.next;parent=hash(result(b));
 }
 return {pool,parent,seen};
}
function init(name,signature,suite,selection,series='main'){
 validName(name);assert(paired(suite));
 const ids=selection?.split(','),list=choose(ids);
 fs.mkdirSync(j(home,'runs'),{recursive:true});
 const root=j(home,'runs',name);
 const meta={name,config,fingerprint:signature,limit,suite,started:now(),ids,list,pool:{}};
 let record;
 if(suite==='learn'){
  validName(series);
  const dir=j(home,'runs','_learning',series);
  fs.mkdirSync(dir,{recursive:true});
  const n=fs.readdirSync(dir).length;
  const {pool,parent,seen}=lineage(series,signature,n);
  for(const s of list){
   const key=s.inputs['board.kicad_pcb'];
   assert(!seen.has(key),'previously seen board in this series');seen.add(key);
  }
  Object.assign(meta,{series,generation:n+1,parent,pool});
  record=index(series,n+1);
 }
 fs.mkdirSync(root,{recursive:false});
 const f=j(root,'batch.json');publish(f,meta);
 if(record)publish(record,{name,sha:hash(f)});
 return load(name,signature);
}
function verifyParents(b){
 if(b.suite==='learn')lineage(b.series,b.fingerprint,b.generation-1);
}
function close(b){
 verifyParents(b);
 const v=derive(b);assert(v.complete,'pending cases');
 if(b.suite==='learn')publish(j(b.root,'lessons.md'),markdown(b,v));
 publish(result(b),v);
 return v;
}
function maybeClose(b){
 if(paired(b.suite)&&b.list.every(s=>exists(j(b.root,s.id,'stop.json'))||exists(j(b.root,s.id,'R'+limit,'result.json')))){
  close(b);console.log('batch closed',b.name,b.suite==='learn'?'lessons.md':'control');
 }
}
function compare(b,c){
 assert(b.suite==='learn'&&c.suite==='control','need learn and control batches');
 assert.deepEqual(b.list,c.list,'require identical roster and order');
 verifyParents(b);
 const v=checkClosed(b),base=checkClosed(c);
 const groups={};
 const pairs=v.entries.map((e,i)=>{
  const x=base.entries[i],group=policy.key(b.list[i]);
  const g=groups[group]??={total:0,advised:0,learnR0:0,controlR0:0,learnFinal:0,controlFinal:0,better:0,worse:0};
  const advised=!!v.learning.rows[i].offered.length;
  g.total++;g.advised+=+advised;g.learnR0+=+e.R0;g.controlR0+=+x.R0;g.learnFinal+=+e.final;g.controlFinal+=+x.final;
  if(e.R0&&!x.R0)g.better++;if(x.R0&&!e.R0)g.worse++;
  const metrics=q=>({R0:q.R0,R1:q.R1,R3:q.R3,R5:q.R5,final:q.final,rounds:q.rounds,seconds:q.seconds,regressions:q.regressions.length,status:q.status});
  return {id:e.id,group,advised,learn:metrics(e),control:metrics(x)};
 });
 return {learn:b.sha,control:c.sha,groups,pairs};
}
module.exports={init,load,derive,close,verifyParents,maybeClose,paired,compare,checkClosed};
