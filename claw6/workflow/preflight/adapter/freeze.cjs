'use strict';
const copySnapshot=require('../tool/copy.cjs');
const fs=require('fs'),assert=require('assert/strict'),{read,write,hash,manifest,collect}=require('../tool/first.cjs'),{review}=require('../tool/planning.cjs'),{plan}=require('./dispatch.cjs');
const {t,p,contract}=plan(),d=read('dispatch.json'),owners=read('owners.json');
assert.deepEqual([d.contract,d.plan,d.inputs,d.frames,d.tasks,d.protocol],[contract,hash('plan.json'),manifest('input'),hash('frames.json'),manifest('tasks'),hash('../../protocol.sha256')]);
assert.deepEqual(d.history,manifest('planning-history'));
const roles=['lead',...Object.keys(p.roles)];
assert(roles.every(k=>owners[k]&&fs.existsSync('modules/'+k+'.json')));
const receipts=roles.map(k=>require('./check.cjs').verifyReceipt(k));
assert.equal(hash('public.json'),hash('modules/lead.json'));
const meta=()=>({history:manifest('first/receipts/history'),public:hash('first/public.json'),modules:manifest('first/modules'),tasks:manifest('first/tasks'),receipts:manifest('first/receipts'),inputs:manifest('first/input'),plan:hash('first/plan.json'),owners:hash('first/owners.json'),dispatch:hash('first/dispatch.json'),frames:hash('first/frames.json')});
const audit=process.argv[2]==='audit';
if(!audit){
 fs.mkdirSync('first');
 for(const k of ['public.json','receipts','modules','tasks','input','plan.json','owners.json','dispatch.json','frames.json'])copySnapshot(k,'first/'+k);
 write('first/commit.json',{id:d.id,at:new Date().toISOString(),...meta()});
}
const c=read('first/commit.json');assert.deepEqual({id:d.id,at:c.at,...meta()},c);
assert.deepEqual([c.modules,c.tasks,c.inputs,c.plan,c.owners,c.dispatch,c.frames],[manifest('modules'),d.tasks,d.inputs,d.plan,hash('owners.json'),hash('dispatch.json'),d.frames]);
assert.deepEqual(c.receipts,manifest('receipts'));
assert.deepEqual(c.history,manifest('receipts/history'));
assert.equal(c.public,hash('public.json'));
const design=collect(t,p,'first/modules'),interfaces=Object.fromEntries(roles.map(k=>[k,review(t,p,k,read('first/modules/'+k+'.json'))]));
if(!audit){
 write('first/geometry.json',design);const pre=require('./view.cjs').view(design,'first');
 write('first/submission.json',{local:receipts.map(r=>[r.stamp.role,r.status]),commit:hash('first/commit.json'),geometry:hash('first/geometry.json'),interfaces,pre});
}
assert.deepEqual(read('first/geometry.json'),design);
const f=read('first/submission.json');assert.deepEqual(f.interfaces,interfaces);assert.equal(f.geometry,hash('first/geometry.json'));assert.equal(f.commit,hash('first/commit.json'));
console.log(c.at,f);
