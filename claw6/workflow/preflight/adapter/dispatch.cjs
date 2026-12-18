'use strict';
const {read,write,hash,taskGraph,manifest}=require('../tool/first.cjs'),fs=require('fs'),assert=require('assert/strict');
const planner=require('../tool/planning.cjs'),map=require('../tool/map.cjs');
function lock(){
 const entries=fs.readFileSync('../../protocol.sha256','utf8').trim().split(/\r?\n/);
 for(const entry of entries){const [h,f]=entry.trim().split(' ');assert.equal(hash('../../'+f),h.toLowerCase(),f)}
}
function plan(){
 lock();
 const t=read('input/task.json'),p=read('plan.json');
 for(const [k,v]of Object.entries(t.fixed))assert.deepEqual(p.anchor[k],v);
 const contract=planner.check(t,p);
 assert(p.allow_pour.every(n=>['GND','Earth'].includes(n)&&t.zones.some(z=>!z.keepout&&z.net===n)),'only a present ground plane can defer local endpoints');
 for(const [id,pad] of Object.entries(contract.pads))if(pad.at&&pad.owner!=='lead')assert(p.roles[pad.owner].copper.some(([l,u,x,y])=>pad.at[0]>=l&&pad.at[0]<=x&&pad.at[1]>=u&&pad.at[1]<=y),'anchor pin unreachable in role copper area '+id);
 for(const port of p.ports)assert(port[6]>=t.limits.trace-1e-6,'port narrower than board rule');
 const areas=[];
 for(const [k,r]of Object.entries(p.roles)){
   assert(r.copper?.length,'supply exclusive copper areas for '+k);
   for(const b of r.copper){
    const [l,u,x,y]=b;
    assert(b.length===4&&b.every(Number.isFinite)&&l<x&&u<y&&l>=0&&u>=0&&x<=t.size_mil[0]&&y<=t.size_mil[1]);
    for(const [other,q]of areas)if(k!==other)assert(Math.max(q[0]-x,l-q[2],q[1]-y,u-q[3])>=t.limits.clearance,'copper areas overlap '+k+' '+other);
    areas.push([k,b]);
   }
   for(const b of r.boxes)assert(r.copper.some(([l,u,x,y])=>l<=b[0]&&u<=b[1]&&x>=b[2]&&y>=b[3]),'placement outside copper area '+k);
   for(const [n,a,z,,x,y,w]of p.ports)if([a,z].includes(k))assert(r.copper.some(q=>x>=q[0]+w/2&&y>=q[1]+w/2&&x<=q[2]-w/2&&y<=q[3]-w/2),'port outside copper area '+n);
 }
 return {t,p,contract};
}
if(require.main===module){
 assert(!fs.existsSync('dispatch.json'));
 const {t,p,contract}=plan();
 if(!fs.existsSync('graph.json')){
  const s=planner.survey(t);write('graph.json',taskGraph(t));write('survey.json',s);write('plan.template.json',planner.draft(s));
 }
 const home=process.env.CLAW5_HOME||require('path').resolve(__dirname,'../../../../claw5');
 const kpy=process.env.KICAD_PYTHON||require('path').join(home,'.local/kicad/bin/python.exe');
 require('child_process').execFileSync(kpy,['-B','../../adapter/profile.py'],{env:{...process.env,CLAW5_HOME:home,PYTHONUTF8:'1'},windowsHide:true,stdio:'pipe'});
 const guard=require('./check.cjs'),pre=guard.inspect('@plan');
 const anchors=require('./native.cjs').native('@plan');
 const draft=(file,obj)=>fs.writeFileSync(file,JSON.stringify(obj,null,2)+'\n');
 draft('preflight.json',{pre,anchors});
 fs.mkdirSync('planning-history',{recursive:true});
 const probe=hash('plan.json')+(fs.existsSync('modules/lead.json')?'-'+hash('modules/lead.json'):'');
 const log='planning-history/'+probe+'.json';
 if(!fs.existsSync(log))write(log,{plan:p,pre,anchors,lead:fs.existsSync('modules/lead.json')?read('modules/lead.json'):null});
 console.log('anchor check',pre.issues,'missing',pre.missing,'native',anchors.errors);
 assert(!anchors.errors.length,'anchor DRC');
 assert(!pre.issues.length,'fix anchor problems before dispatch');
 map.output(t,p,contract);
 console.log(contract.cross);
 if(['brief','preview'].includes(process.argv[2])){
  const lead=read('modules/lead.json');assert.deepEqual(lead.place,{});
  draft('preview-contract.json',contract);
  const local=guard.inspect('lead'),native=require('./native.cjs').native('lead');
  const issues=[...local.issues,...planner.review(t,p,'lead',lead),...require('./view.cjs').view(lead,'lead-preview'),...native.errors];
  draft('preflight.json',{pre,anchors,local,native,issues});
  if(!fs.existsSync(log+'.public.json'))write(log+'.public.json',{local,native,issues});
  console.log('public review',JSON.stringify(issues));
  assert.equal(issues.length,0,'public copper check');
 }
 if(process.argv[2]==='brief'){
  const {via,drill,trace,clearance}=t.limits;
  const guide=fs.readFileSync('../../tool/principles.md','utf8').replaceAll('../../tool/view.cjs','../../adapter/view.cjs').replace('24 mil、钻孔 12 mil',via+' mil、钻孔 '+drill+' mil').replace('至少 8 mil','至少 '+trace+' mil').replace('留 8 mil','留 '+clearance+' mil');
  for(const [k,r]of Object.entries(p.roles))write('tasks/'+k+'.md',[require('../tool/experience.cjs')()+guide,fs.readFileSync('../../adapter/instructions.md','utf8'),p.purpose,'焊盘层见 input/task.json 中各器件的 pad_layers，1 正面、2 背面、0 双面或机械孔。保持原面，只允许在指定初始角基础上再转 0 或 180 度。实际板框见 input/profile.json。','走线和孔的完整外形限于下列矩形并集，含边界 '+JSON.stringify(r.copper),JSON.stringify(p.anchor),k+' '+r.refs.join(' ')+' '+r.task,planner.brief(p,contract,k)].join('\n\n'));
  write('dispatch.json',{id:t.id,history:manifest('planning-history'),anchors,sources:guard.sources(),contract,inputs:manifest('input'),plan:hash('plan.json'),tasks:manifest('tasks'),issued:new Date().toISOString(),graph:taskGraph(t),frames:hash('frames.json'),protocol:hash('../../protocol.sha256')});
 }
}
module.exports={plan,lock};
