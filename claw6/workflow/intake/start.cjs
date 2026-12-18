'use strict';
// Fail before creating any run. No access to a reference solution, no removal of input copper.
const cp=require('child_process'),fs=require('fs'),path=require('path'),assert=require('assert/strict');
const home=path.resolve(__dirname,'../..'),base=process.env.CLAW5_HOME||path.resolve(home,'../claw5');
const [name,cfg,angles]=process.argv.slice(2);
assert(name&&cfg&&(name==='--inspect'||angles));
const kpy=process.env.KICAD_PYTHON||path.join(base,'.local/kicad/bin/python.exe');
const report=JSON.parse(cp.execFileSync(kpy,['-B',path.join(__dirname,'inspect_input.py'),path.resolve(cfg)],{encoding:'utf8',windowsHide:true,stdio:'pipe',env:{...process.env,CLAW5_HOME:base,PYTHONUTF8:'1'}}));
console.log(JSON.stringify(report,null,2));
if(report.status!=='CLEAR'){process.exitCode=2}
else if(name!=='--inspect'){
 cp.execFileSync(process.execPath,[path.join(__dirname,'bootstrap.cjs'),name,cfg,angles],{stdio:'inherit',windowsHide:true});
 const root=path.join(home,'runs',name);
 fs.writeFileSync(path.join(root,'intake.json'),JSON.stringify(report,null,2),{flag:'wx'});
}
