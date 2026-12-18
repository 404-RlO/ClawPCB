'use strict';
// B10 only. No placement, path selection, via insertion or automated repair.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {hash,read,save,list,equals,pcb,validateModules,bindDraft,native,copper} = require('./proof.cjs');
const root=path.dirname(__dirname), base=path.join(root,'round2'), join=path.join;
const config=read(join(__dirname,'b10.json')), lock=read(join(__dirname,'baseline.json'));
const v5=path.resolve(process.env.CLAW5_HOME || join(root,'../claw5'));
const exe=process.env.LCEDA_EXE || join(v5,'.local/lceda-pro/lceda-pro.exe');
const python=join(v5,'.venv/Scripts/python.exe'), evaluator=join(v5,'benchmark/evaluator');
const quality=join(evaluator,'lq14_quality.py'), cam=join(evaluator,'b10_ground/ground_cam.py');
const scopeNotes=read(join(__dirname,'scope.json'));
const moduleNames=Object.keys(config.parts);
function child(dir,name) {
  assert(/^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(name||'')&&!/^(con|prn|aux|nul|com\d|lpt\d)$/i.test(name),'invalid run or attempt name');
  const p=join(dir,name);
  if(fs.existsSync(p)) assert(fs.lstatSync(p).isDirectory(),'expected a regular directory '+p);
  return p;
}
function baseline() {
  equals(config.version,lock.version);
  for(const [name,sig] of Object.entries(lock.files))
    equals(hash(join(root,name)),sig,'baseline changed '+name);
  for(const stage of ['roles','repair'])
    equals(Object.values(config[stage]).flat().sort(),moduleNames.slice().sort(),stage+' ownership');
  validateModules(base,config);
  const a=native(root),b=native(base);
  equals([a.air,a.drc,b.air,b.drc],[9,95,0,0]);
  const x=copper(join(base,'cam'),b.pcb,true);
  const y=copper(join(__dirname,'evidence/export02'),b.pcb,true);
  equals([x.ink,y.ink],['BLOCK','BLOCK']);
  return {version:config.version,files:Object.keys(lock.files).length,round1:[a.air,a.drc],round2:[b.air,b.drc],
    pcb:b.pcb,archives:[x,y],release:false};
}
function exec(dir,bin,...args) {
  const env={...process.env,LCEDA_EXE:exe};
  delete env.REVIEW;
  execFileSync(bin,args,{cwd:dir,env,windowsHide:true,stdio:'inherit'});
}
const node=(dir,...args)=>exec(dir,process.execPath,...args);
const put=(d,f,v)=>fs.writeFileSync(join(d,f),v,{flag:'wx'});
const copy=(src,dest)=>fs.copyFileSync(src,dest,fs.constants.COPYFILE_EXCL);
function prepare(dir,full) {
  for(const key of Object.keys(lock.files)) {
    if(!/^round2\/(input|rules)\//.test(key)) continue;
    const dst=join(dir,key.slice(7));
    fs.mkdirSync(path.dirname(dst),{recursive:true});
    copy(join(root,key),dst);
  }
  fs.mkdirSync(join(dir,'modules'));
  const scripts=['check.cjs','space.cjs','panel.cjs','draw.ps1','read.cjs'];
  if(full) scripts.push('export.cjs','native.cjs','inspect.js','verify.cjs','cam.cjs','copper.js','view.cjs','viewer.html');
  for(const file of scripts) {
    let text=fs.readFileSync(join(base,file),'utf8');
    // Parallel readers share only the precomputed parts file. Never reuse round one's airwires.
    if(file==='read.cjs') text=text.replace("fs.writeFileSync('parts.json'","if(require.main===module)fs.writeFileSync('parts.json'");
    if(file==='view.cjs'){
      const relative=path.relative(dir,base).replaceAll('\\','/');
      text=text.replace("process.chdir('..')","process.chdir('"+relative+"')")
        .replace("require('../check.cjs')","require('"+relative+"/check.cjs')")
        .replace("render('..','review'","render('"+relative+"','review'");
    }
    if(file==='viewer.html') text=text.replace('第一轮','R2 基准').replace('第二轮','本次快照');
    put(dir,file,text);
  }
  save(join(dir,'before.json'),{devicePairs:[],air:[]});
  node(dir,'read.cjs');
  equals(hash(join(dir,'parts.json')),lock.files['round2/parts.json'],'parts extraction');
}
function fresh(dir,mode) {
  assert(['blank','round2'].includes(mode),'choose blank or round2');
  fs.mkdirSync(dir);
  prepare(dir,false);
  const info={version:config.version,mode,created:new Date().toISOString(),source:hash(join(dir,'input',pcb))};
  save(join(dir,'run.json'),info);
  for(const m of moduleNames){
    const f='modules/'+m+'.json';
    if(mode==='blank')save(join(dir,f),{place:{},routes:[],vias:[],notes:''});
    else copy(join(base,f),join(dir,f));
  }
  fs.mkdirSync(join(dir,'tasks'));
  const prompt=fs.readFileSync(join(__dirname,'agent.md'),'utf8');
  for(const stage of ['roles','repair'])for(const [role,names] of Object.entries(config[stage])){
    const scope=names.map(m=>'- modules/'+m+'.json　'+(config.parts[m].join(' ')||'仅画线和孔')+'　'+scopeNotes[m]).join('\n');
    put(dir,'tasks/'+stage+'-'+role+'.md','# '+stage+' / '+role+'\n\n工作目录为 '+dir+'\n\n'+scope+'\n\n'+prompt);
  }
  put(dir,'handoff.md','# '+path.basename(dir)+' · '+mode+'\n\n每次交接追加记录，保留未解决的问题。主 Agent 统一写入。\n\n| 阶段 | 负责人和任务文件 | 网络及坐标、层、通道净宽 | 前后图 | 变更与遗留 | 快照编号 |\n|---|---|---|---|---|---|\n');
  validateModules(dir,config);
  console.log('Created',dir,info);
}
function working(dir) {
  const meta=read(join(dir,'run.json'));
  equals(meta.version,config.version);
  assert(['blank','round2'].includes(meta.mode));
  for(const f of Object.keys(lock.files).filter(f=>/^round2\/(input\/|rules\/|parts.json$)/.test(f)))
    equals(hash(join(dir,f.slice(7))),lock.files[f],'input drift '+f);
  validateModules(dir,config);
  return meta;
}
function freeze(dir,dst) {
  const meta=working(dir);
  fs.mkdirSync(dst);
  const sources=Object.fromEntries(moduleNames.map(m=>['modules/'+m+'.json',hash(join(dir,'modules',m+'.json'))]));
  prepare(dst,true);
  for(const f of Object.keys(sources)) copy(join(dir,f),join(dst,f));
  copy(join(dir,'handoff.md'),join(dst,'handoff.md'));
  for(const [f,h] of Object.entries(sources))
    equals([hash(join(dir,f)),hash(join(dst,f))],[h,h],'edited during freeze '+f);
  validateModules(dst,config);
  save(join(dst,'snapshot.json'),{...meta,captured:new Date().toISOString(),node:process.version,sources});
  node(dst,'export.cjs');
  const pre=bindDraft(dst);
  console.log('Draft only',pre.sha256,'R2 byte match',pre.sha256===read(join(base,'preflight.json')).sha256);
}
function receipt(dst) {
  const snap=read(join(dst,'snapshot.json'));
  equals(snap.version,config.version);
  const meta=workingSnapshot(dst,snap);
  const q=read(join(dst,'draft-quality.json'));
  equals([q.board_sha256,q.geometry,q.rules_sha256],[hash(join(dst,'draft',pcb)),'PASS',hash(join(dst,'rules/LQ14F-B10-routing.json'))],'draft quality');
  const n=native(dst);
  let camResult={connectivity:'NOT_RUN',ink:'NOT_RUN'};
  if(n.air===0&&n.drc===0)camResult=copper(join(dst,'cam'),n.pcb);
  const old=read(join(base,'reopened-quality.json'));
  const delta=Object.fromEntries(['total_mm','bends','vias','segments'].map(k=>[k,+(n.counts[k]-old.counts[k]).toFixed(4)]));
  delta.stairs=n.stairs-old.stairs.count;
  return {version:config.version,mode:meta.mode,native:n,cam:camResult,deltaVsRound2:delta,
    full28:'NOT_RUN',assembly3D:'NOT_RUN',hardware:'NOT_RUN',release:false};
}
function workingSnapshot(dst,snap) {
  validateModules(dst,config);
  for(const [f,h] of Object.entries(lock.files))if(/^round2\/(input\/|rules\/|parts.json$)/.test(f))equals(hash(join(dst,f.slice(7))),h,f);
  equals(snap.source,hash(join(dst,'input',pcb)));
  equals(Object.keys(snap.sources).sort(),moduleNames.map(m=>'modules/'+m+'.json').sort());
  for(const [f,h] of Object.entries(snap.sources))equals(hash(join(dst,f)),h,f);
  return snap;
}
function review(dst) {
  const tools={};
  for(const [k,f] of Object.entries({exe,python,quality,cam}))tools[k]=hash(f);
  equals(hash(join(v5,'benchmark/constraints/LQ14F-B10-routing.json')),hash(join(dst,'rules/LQ14F-B10-routing.json')),'external routing profile');
  save(join(dst,'tools.json'),tools);
  exec(dst,python,'-B',quality,'draft/'+pcb,'--out','draft-quality.json');
  node(dst,'native.cjs','review');
  exec(dst,python,'-B',quality,'review/board/'+pcb,'--out','reopened-quality.json');
  node(dst,'verify.cjs');
  const n=native(dst);
  node(dst,'view.cjs');
  if(!n.air&&!n.drc) {
    node(dst,'cam.cjs','cam');
    exec(dst,python,'-B',cam,dst,'cam');
  }
  const result=receipt(dst);
  save(join(dst,'result.json'),result);
  console.log(result);
  if(result.cam.connectivity!=='PASS')process.exitCode=2;
}
function main([action,name,option,...extra]) {
  assert(!extra.length,'too many arguments');
  const report=baseline();
  if(action==='audit'&&!name)return console.log(report);
  if(!['init','check','freeze','review','audit'].includes(action))throw Error('audit | init ID blank|round2 | check ID | freeze ID TAG | review ID TAG | audit ID TAG');
  const runs=child(root,'runs'), dir=child(runs,name);
  if(action==='init') {
    fs.mkdirSync(runs,{recursive:true});
    return fresh(dir,option);
  }
  if(action==='check'){
    assert(!option);
    working(dir);
    try { exec(dir,process.execPath,'-e',`
      const {summary,issues,report}=require('./check.cjs');
      const {flags}=require('./space.cjs');
      console.log({summary,issues,spacing:flags,openBeforePour:Object.keys(report).filter(n=>!report[n].complete)});
      if(issues.length||flags.length||summary.missing.length)process.exitCode=2;
    `); } catch(e) { if(e.status!==2)throw e; process.exitCode=2; }
    return;
  }
  const attempts=child(dir,'attempts'),dst=child(attempts,option);
  if(action==='audit') {
    const result=receipt(dst);
    equals(result,read(join(dst,'result.json')),'stale result');
    console.log(result);
    if(result.cam.connectivity!=='PASS')process.exitCode=2;
    return;
  }
  assert(fs.existsSync(dir),'unknown run');
  fs.mkdirSync(attempts,{recursive:true});
  freeze(dir,dst);
  if(action==='review')review(dst);
}
if(require.main===module)try{main(process.argv.slice(2))}catch(e){console.error('STOP',e.message);process.exitCode=1}
module.exports={baseline,child,main,receipt};

