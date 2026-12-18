// Read-only preflight for any separately authorized development roster.
const fs=require('fs'),assert=require('assert/strict'),policy=require('../iterate/policy.cjs'),read=f=>JSON.parse(fs.readFileSync(f,'utf8')),sha=f=>require('crypto').createHash('sha256').update(fs.readFileSync(f)).digest('hex')
const path='runs/_learning/fullmain/',seen=new Set(),ids=new Set()
let pool={}
for(const [n,f] of fs.readdirSync(path).sort().entries()){
 assert.equal(f,String(n+1).padStart(6,'0')+'.json')
 const rec=read(path+f);assert(/^[a-z][a-z0-9_-]+$/.test(rec.name))
 const d='runs/'+rec.name+'/',b=read(d+'batch.json'),v=read(d+'final.json')
 assert.equal(sha(d+'final.json'),rec.final);assert.equal(sha(d+'batch.json'),rec.sha);assert.equal(v.batch,rec.sha);assert(v.complete&&b.series==='fullmain')
 for(const [k,h] of Object.entries(b.lock))assert.equal(sha(k),h)
 assert.deepEqual(rec.next,v.learning.next);if(n)assert.deepEqual(b.pool,pool)
 for(const s of b.cases){assert(!ids.has(s.id)&&!seen.has(s.sha));ids.add(s.id);seen.add(s.sha)}
 pool=rec.next
}
const manifest=read('benchmarks/fullpcb-v1/manifest.json')
for(const id of process.argv.slice(2)){
 const s=manifest.cases.find(x=>x.id===id);assert(s?.split==='dev'&&!ids.has(id)&&!seen.has(s.sha256),'duplicate or reserved')
 assert.equal(sha('benchmarks/fullpcb-v1/'+s.file),s.sha256);ids.add(id);seen.add(s.sha256)
 console.log(id,policy.advice(pool,{...s,mode:'F'}))
}
