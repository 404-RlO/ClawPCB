const fs=require('fs'),path=require('path'),assert=require('assert/strict'),policy=require('../iterate/policy.cjs'),B='runs/fullstudy01/',read=f=>JSON.parse(fs.readFileSync(f,'utf8').replace(/^\uFEFF/,'')),write=(f,v)=>fs.writeFileSync(f,typeof v==='string'?v:JSON.stringify(v,null,2),{flag:'wx'}),sha=f=>require('crypto').createHash('sha256').update(fs.readFileSync(f)).digest('hex')
let b=read(B+'batch.json'),freeze=read(B+'freeze.json'),checks=read(B+'review.json'),files={}
for(let [f,h] of Object.entries(freeze.files))assert.equal(sha(f),h)
for(let [f,h] of Object.entries({...b.parents,...b.lock}))assert.equal(sha(f),h)
for(let x of fs.readdirSync('workflow/fullv1'))if(/\.(py|cjs|md)$/.test(x))files[x]=sha('workflow/fullv1/'+x)
assert.deepEqual(b.cases.map(s=>s.id),['K02','K10','K01','P096','P219','P181'])
const cases=b.cases.map(spec=>{
 let id=spec.id,d=B+id+'/',review=checks[id],types=[],regressions=[],measurements=[]
 assert.equal(fs.readFileSync(d+'experience.md','utf8'),policy.advice(b.pool,spec)||'没有同层数已验证的可迁移提示。')
 let rounds=fs.readdirSync(d).filter(x=>/^R\d$/.test(x)).sort()
 assert(rounds.length<=6&&review.length===rounds.length)
 for(let [n,r] of rounds.entries()){
  let x=read(B+'evaluation/'+id+'/'+r+'/summary.json'),v=review[n],q=x.pre
  assert.equal(r,'R'+n);assert.equal(q.input,spec.sha);assert.equal(q.candidate,sha(d+r+'/draft.kicad_pcb'))
  let pass=x.automatic&&v.mechanical===true&&v.interface===true&&v.evidence===true
  if(n&&measurements[n-1].pass&&!pass)regressions.push(n)
  let silk=Object.entries(x.types).filter(([k])=>/silk/.test(k)).reduce((a,[k,v])=>a+v,0)
  types.push(Object.keys(x.errors))
  measurements.push({n,base:n-1,mode:v.mode,pass,local:{},ports:0,interfaceIssues:v.interface===false?1:0,planeIssues:x.planeIssues,cam:x.cam,opens:x.metrics.unconnected,silk,rulesOK:!x.excluded&&!q.reopen.errors,refill:{...q.refill,opens:q.refill.air},reopen:{...q.reopen,opens:q.reopen.air}})
 }
 let entry={id,split:'dev',mode:'F',status:rounds.length?'CLOSED':'INCOMPLETE',measurements,regressions,final:!!measurements.at(-1)?.pass,firstPass:measurements.findIndex(x=>x.pass)}
 for(let k of [0,1,3,5])entry['R'+k]=measurements.slice(0,k+1).some(v=>v.pass)
 return {spec,entry,types,delivered:true}
})
let learning=policy.summarize(b.pool,cases),entries=cases.map(c=>c.entry)
let final={batch:sha(B+'batch.json'),freeze:sha(B+'freeze.json'),review:sha(B+'review.json'),files,entries,learning,complete:entries.length===6,release:false}
let lessons=['# fullmain · 01','仅根据原生检查和实际铜面结果更新。自动计数不代表策略的因果效应。',...learning.rows.map(r=>r.id+' · '+(r.skipped?'未完成':r.initial.join('、')+' → '+r.last.join('、')+'  有效返修 '+JSON.stringify(r.repaired))),...[2,4].map(l=>l+' 层\n'+policy.advice(learning.next,{mode:'F',layers:l}))].join('\n\n')
let lib='runs/_learning/fullmain/',index={name:'fullstudy01',sha:final.batch,boardHashes:b.cases.map(s=>s.sha),next:learning.next}
if(process.argv[2]==='close'){fs.mkdirSync(lib);write(B+'final.json',final);write(B+'lessons.md',lessons);index.final=sha(B+'final.json');write(lib+'000001.json',index)}
index.final=sha(B+'final.json');assert.deepEqual(read(lib+'000001.json'),index);assert.deepEqual(read(B+'final.json'),JSON.parse(JSON.stringify(final)));assert.equal(fs.readFileSync(B+'lessons.md','utf8'),lessons)
console.log('AUDIT PASS',entries.map(e=>[e.id,e.status,e.firstPass,e.final]),index.final)
