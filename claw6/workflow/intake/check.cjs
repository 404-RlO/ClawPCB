'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert/strict'),cp=require('child_process');
const {hash,read,write,manifest}=require('../tool/first.cjs'),planner=require('../tool/planning.cjs');
const py=path.join(process.env.CLAW5_HOME||path.resolve(__dirname,'../../../../claw5'),'.venv/Scripts/python.exe');
const inspect=role=>JSON.parse(cp.execFileSync(py,['-B',path.join(__dirname,'guard.py'),role],{encoding:'utf8',windowsHide:true}));
function plane(role){
 if(!read('plan.json').allow_pour.length)return null;
 const r=cp.spawnSync(py,['-B',path.join(__dirname,'plane.py'),role],{encoding:'utf8',windowsHide:true,timeout:150000});
 if(r.error)throw r.error;
 assert([0,2].includes(r.status),r.stderr);
 const report=JSON.parse(r.stdout);
 assert.equal(report.scope,role);
 assert.equal(report.geometry,hash('modules/'+role+'.json'));
 assert.equal(report.issues.length>0,r.status===2);
 return report;
}
function sources(){
 return Object.fromEntries(['case.json','frames.json','input/task.json','input/profile.json','pad-polys.json','pad-polys-180.json','preflight.json','modules/lead.json','local-courts.json','local-courts-180.json','plan.json','../../protocol.sha256'].map(f=>[f,hash(f)]));
}
function eligible(role){
 const p=read('plan.json'),t=read('input/task.json'),d=read('dispatch.json');
 assert(role==='lead'||Object.hasOwn(p.roles,role));
 assert.deepEqual(sources(),d.sources,'changed inputs or contours');
 if(role!=='lead'){
  const receipt=read('receipts/lead.json');
  assert.equal(receipt.status,'CHECKED');
  assert.equal(receipt.stamp.dispatch,hash('dispatch.json'));
  assert.equal(hash('public.json'),receipt.stamp.module,'changed lead copper');
 }
 if(role!=='lead')assert.equal(hash('tasks/'+role+'.md'),d.tasks[role+'.md']);
 return {p,t,d};
}
function stamp(role){
 return {role,bus:role==='lead'?null:hash('public.json'),dispatch:hash('dispatch.json'),module:hash('modules/'+role+'.json'),before:hash('panels/'+role+'-before.png'),after:hash('panels/'+role+'-after.png')};
}
function verifyReceipt(role){
 const {p}=eligible(role),receipt=read('receipts/'+role+'.json');
 assert.deepEqual(stamp(role),receipt.stamp,role+' input or geometry changed after handoff');
 assert.deepEqual(receipt.ground,plane(role),'role plane report changed');
 if(receipt.ground?.issues.length)assert.equal(receipt.status,'BLOCK');
 assert.equal(receipt.status,receipt.errors.length?'BLOCK':'CHECKED');
 assert.equal(receipt.native.rules,read('input/task.json').source['board.kicad_pro']);
 if(receipt.status==='CHECKED')assert.equal(receipt.native.counts.errors+receipt.native.counts.excluded,0);
 return receipt;
}
function check(role,cmd){
 require('./dispatch.cjs').lock();
 const {p,t,d}=eligible(role);
 const file='receipts/'+role+'.json';
 assert(!fs.existsSync(file),'role already submitted');
 const m=read('modules/'+role+'.json');
 assert.deepEqual(Object.keys(m.place).sort(),[...(p.roles[role]?.refs||[])].sort(),'owned placements');
 for(const [n,l,w,...pts]of m.routes)assert(Number.isInteger(l)&&l>=1&&l<=t.layers&&Number.isFinite(w)&&w>=t.limits.trace-1e-6&&pts.length>1&&pts.every(q=>q.length===2&&q.every(Number.isFinite)));
 for(const [k,a]of Object.entries(m.place))assert(a.length===3&&a.every(Number.isFinite)&&[0,180].includes(a[2]));
 for(const v of m.vias)assert(v.length===3&&v.slice(1).every(Number.isFinite));
 const saved=hash('modules/'+role+'.json');
 const bus=role==='lead'?null:hash('public.json');
 const local=inspect(role),review=planner.review(t,p,role,m);
 const issues=require('./view.cjs').view(m,role+'-after');
 assert.equal(saved,hash('modules/'+role+'.json'));
 const native=require('./native.cjs').native(role);
 assert.equal(saved,hash('modules/'+role+'.json'));
 assert.equal(bus,role==='lead'?null:hash('public.json'));
 const ground=plane(role);
 const errors=[...(ground?.issues||[]).map(n=>'split plane '+n+' '+JSON.stringify(ground.planes[n])),...local.issues,...review,...issues,...native.errors.map(v=>v.type+' '+v.description+' '+JSON.stringify(v.items))],status=errors.length?'BLOCK':'CHECKED';
 const receipt={stamp:stamp(role),ground,native,local,errors,status,ts:new Date().toISOString()};
 fs.mkdirSync('receipts/history',{recursive:true});
 const past='receipts/history/'+role+'-'+saved+'.json';
 if(cmd==='seal'){
  assert(fs.existsSync(past),'run check and review the after image before sealing');
  assert.deepEqual(read(past).stamp,receipt.stamp,'changed design or image after check');
 }
 if(!fs.existsSync(past))write(past,receipt);
 console.log(JSON.stringify({role,status,errors,native:native.counts,warningTypes:[...new Set(native.warnings.map(w=>w.type))],missing:local.missing,pending:local.awaiting_fill,distances:local.distances_mm}));
 if(cmd==='seal'||cmd==='record-failure'){
  assert((cmd==='record-failure')===(errors.length>0),'seal requires clean checks, record-failure requires explicit failure');
  if(role==='lead'&&cmd==='seal')fs.copyFileSync('modules/lead.json','public.json',fs.constants.COPYFILE_EXCL);
  write(file,receipt);console.log('frozen',saved);
 }
 if(errors.length&&cmd!=='record-failure')process.exitCode=1;
}
module.exports={inspect,sources,verifyReceipt};
if(require.main===module){const [role,cmd='check']=process.argv.slice(2);assert(['check','seal','record-failure'].includes(cmd));check(role,cmd)}
