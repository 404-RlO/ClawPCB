'use strict';
const fs=require('fs'),os=require('os'),path=require('path'),cp=require('child_process'),assert=require('assert/strict');
const {read,hash}=require('../tool/first.cjs'),{tally}=require('../tool/score.cjs');
function native(role){
 const home=process.env.CLAW5_HOME||path.resolve(__dirname,'../../../../claw5');
 const bin=path.join(home,'.local/kicad/bin');
 const cli=process.env.KICAD_CLI||path.join(bin,'kicad-cli.exe'),py=process.env.KICAD_PYTHON||path.join(bin,'python.exe');
 const dir=fs.mkdtempSync(path.join(process.cwd(),'claw-local-'));
 const run=(exe,args)=>cp.execFileSync(exe,args,{encoding:'utf8',env:{...process.env,CLAW5_HOME:home,PYTHONUTF8:'1'},windowsHide:true,stdio:['ignore','pipe','pipe'],timeout:100000});
 try{
  run(py,['-B',path.join(__dirname,'role_pcb.py'),role,dir]);
  const file=path.join(dir,'board.kicad_pcb'),pro=path.join(dir,'board.kicad_pro'),out=path.join(dir,'drc.json');
  const rules=hash(pro);
  assert.equal(rules,read('input/task.json').source['board.kicad_pro']);
  assert(!(read(pro).board.design_settings.drc_exclusions||[]).length);
  run(cli,['pcb','drc','--format','json','--severity-all','--all-track-errors','--refill-zones','-o',out,file]);
  const r=read(out),counts=tally(r);
  const errors=r.violations.filter(x=>x.severity!=='warning').map(v=>({type:v.type,description:v.description,items:v.items.map(i=>({description:i.description,pos:i.pos}))}));
  return {version:run(cli,['version']).trim(),rules,counts,errors,warnings:r.violations.filter(v=>v.severity==='warning').map(({type,description,items})=>({type,description,items:items.map(i=>({description:i.description,pos:i.pos}))})),scope:'one role, public anchors and predeclared lead copper',ignored:r.ignored_checks.map(x=>x.key)};
 }finally{
  // Only this invocation's scratch copy and generated CLI files are disposable.
  assert(path.dirname(dir)===process.cwd()&&path.basename(dir).startsWith('claw-local-'));
  for(const name of fs.readdirSync(dir)){const file=path.join(dir,name);if(fs.lstatSync(file).isFile())fs.unlinkSync(file)}
  fs.rmdirSync(dir);
 }
}
module.exports={native};
if(require.main===module)console.log(JSON.stringify(native(process.argv[2])))
