'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path')
const {diff,physical,main}=require('./vision.cjs')
const w=220,h=130
const blank=Buffer.alloc(w*h*3),edit=Buffer.from(blank)
for(const [x,y] of [[0,0],[15,8],[219,129],[212,129]])edit[(y*w+x)*3]=125
assert.equal(diff(edit,edit,w,h,[[0,0,w,h]],10).windows.length,0)
for(const [a,b] of [[edit,blank],[blank,edit]]){
 const result=diff(a,b,w,h,[[0,0,w,h]],10)
 assert.equal(result.changed,4);assert.equal(result.windows.length,2)
 assert.deepEqual(result.windows[0],[0,0,32,25])
 assert.deepEqual(diff(a,b,w,h,[[10,5,20,10]],10),{windows:[[0,0,32,25]],changed:1,outside:3})
}
const map=physical([-20,7,10,47],300,400)
assert.deepEqual(map.pix([-15,9,9,33]),[30,0,300,280])
assert.throws(()=>map.pix([5,40,2,7]))
const home=process.cwd(),dir=fs.mkdtempSync(path.join(home,'vision-test-'))
const original=console.log
async function run(){
 process.chdir(dir)
 let output
 console.log=s=>{output=JSON.parse(s)}
 async function call(...args){await main(args);return output}
 function json(f,v){fs.writeFileSync(f,JSON.stringify(v))}
 fs.mkdirSync('input');json('input/task.json',{board_edges_bbox_mm:[-20,7,10,47]})
 json('regions.json',{a:[-15,9,-8,18],b:[-15,9,-8,18]})
 json('shortlist.json',['p','q'])
 for(const tag of ['view_p','view_q','view_r','R0','R1','a1','a2']){
  fs.mkdirSync(tag);json(tag+'/receipt.json',{})
  for(const side of 'FB'){
   const x=side==='F'&&['a2','R1'].includes(tag)?6:4
   fs.writeFileSync(tag+'/'+side+'.svg','<svg xmlns="http://www.w3.org/2000/svg" width="30mm" height="40mm" viewBox="0 0 30 40"><rect x="'+x+'" y="4" width="1" height="1" fill="red"/></svg>')
  }
 }
 await assert.rejects(call('b','view_p'))
 await assert.rejects(call('a','view_r'))
 assert.equal((await call('a','view_p')).mode,'preview')
 json('selected.json',{winner:'p'})
 await assert.rejects(call('a','view_q'))
 const r=await call('a','view_p')
 assert.equal(r.mode,'region');assert.equal(r.show.length,1)
 assert.equal((await call('a','view_p')).show.length,1)
 await call('a','ack',r.show[0].id)
 assert.equal((await call('a','view_p')).show.length,0)
 assert.equal((await call('b','view_p')).show.length,1)
 assert.equal((await call('a','view_p','--again','lost')).show.length,1)
 const change=await call('a','a2')
 assert.equal(change.base,'a1');assert.equal(change.show.length,1);assert.equal(change.show[0].face,'F')
 assert.equal((await call('lead','R1')).show.length,1)
 assert.equal((await call('lead','R1','--full','final')).show.length,2)
 assert.equal((await call('b','R1','--base','none')).mode,'region')
 await assert.rejects(call('c','R1'))
 await assert.rejects(call('lead','../input'))
 original('PASS region, margins, additions/deletions, distant changes, unchanged sides, shortlist access, actor isolation, ack/retry, explicit final and fallback')
}
run().finally(()=>{process.chdir(home);fs.rmSync(dir,{recursive:true,force:true})}).catch(e=>{console.error(e);process.exitCode=1})
