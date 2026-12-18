'use strict';
const copySnapshot=require('../first/copy.cjs');
// Install a locked snapshot into a new run. Never copy an earlier submission or layout.
const fs=require('fs'),path=require('path'),assert=require('assert/strict'),cp=require('child_process');
const home=path.resolve(__dirname,'../..');
const base=path.resolve(process.env.CLAW5_HOME||path.join(home,'../claw5'));
const kpy=process.env.KICAD_PYTHON||path.join(base,'.local/kicad/bin/python.exe');
const {read,write,hash,taskGraph}=require(path.join(home,'workflow/first/first.cjs'));

const [run,config,angles]=process.argv.slice(2);
assert(/^[a-z][a-z0-9_-]{1,40}$/.test(run)&&config&&angles,'start.cjs run-name case.json frames.json');
const c=read(config),frames=read(angles);
assert(/^K\d\d$/.test(c.case)&&Array.isArray(c.fixed)&&Array.isArray(c.permanent)&&c.origin_mm.length===2&&c.size_mil.length===3);
assert(c.permanent.every(k=>c.fixed.includes(k)));
assert(Object.values(frames).every(x=>[0,90,-90,180].includes(x)));
const s=read(path.join(base,'benchmark/constraints/K.lock.json'))[c.case];
assert(s?.split==='dev'&&s.mode==='A'&&s.layers===2,'requires a two-layer K development board');
const name=c.case+'R',root=path.join(home,'runs',run),dest=path.join(root,'work',name);
fs.mkdirSync(root);
copySnapshot(path.join(home,'workflow/first'),path.join(root,'tool'));
copySnapshot(path.join(__dirname,'../preflight/adapter'),path.join(root,'adapter'));
for(const n of fs.readdirSync(path.join(__dirname,'../preflight/tool')))fs.copyFileSync(path.join(__dirname,'../preflight/tool',n),path.join(root,'tool',n));
// Add the isolated, refilled plane check before creating the immutable protocol.
for(const n of ['plane.py','check.cjs'])fs.copyFileSync(path.join(__dirname,n),path.join(root,'adapter',n));
fs.appendFileSync(path.join(root,'adapter/instructions.md'),'\n允许借助原地铜的网络将在本区单独重铺并导出铜面。若出现 split plane，检查各组所列的本区焊盘和端口并在本区解决。不要指望尚未合入的邻区铜线补通。\n');
const planner=require(path.join(root,'tool/planning.cjs'));
const files=['tool','adapter'].flatMap(folder=>fs.readdirSync(path.join(root,folder),{withFileTypes:true}).filter(a=>a.isFile()).map(a=>folder+'/'+a.name));
write(path.join(root,'protocol.sha256'),files.map(n=>hash(path.join(root,n))+' '+n).join('\n')+'\n');
fs.mkdirSync(dest,{recursive:true});
process.chdir(dest);
for(const n of ['input','tasks','modules','panels'])fs.mkdirSync(n);
write('case.json',c);write('frames.json',frames);
for(const n of ['board.py','local_shapes.py']){
 cp.execFileSync(kpy,['-B',path.join(root,'adapter',n)],{windowsHide:true,stdio:'inherit',env:{...process.env,CLAW5_HOME:base,PYTHONUTF8:'1'}});
}
const t=read('input/task.json');
for(const k of Object.keys(frames))assert(Object.hasOwn(t.parts,k)&&!c.fixed.includes(k),'unknown or fixed: '+k);
const survey=planner.survey(t),draft=planner.draft(survey);
draft.anchor=t.fixed;draft.near=[];draft.allow_pour=[];
write('survey.json',survey);write('graph.json',taskGraph(t));write('plan.template.json',draft);
console.log(dest,t.limits);
