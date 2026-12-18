'use strict';
// No repair or multiple submissions. Complete measurement of one immutable merge.
const path=require('path'),fs=require('fs'),cp=require('child_process'),assert=require('assert/strict');
const base=process.env.CLAW5_HOME||path.resolve(__dirname,'../../../../claw5'),bin=path.join(base,'.local/kicad/bin');
const kpy=process.env.KICAD_PYTHON||path.join(bin,'python.exe'),py=path.join(base,'.venv/Scripts/python.exe');
const env={...process.env,CLAW5_HOME:base,KICAD_PYTHON:kpy,KICAD_CLI:process.env.KICAD_CLI||path.join(bin,'kicad-cli.exe'),PYTHONUTF8:'1',PYTHONDONTWRITEBYTECODE:'1'};
function run(exe,name,...args){
 cp.execFileSync(exe,[...(exe===process.execPath?[]:['-B']),path.join(__dirname,name),...args],{env,stdio:'inherit',windowsHide:true});
}
const node=(...args)=>run(process.execPath,...args);
const mode=process.argv[2];
assert(['freeze','measure','audit'].includes(mode),'finish.cjs freeze | measure | audit');
if(mode==='freeze'){
 assert(!fs.existsSync('first'));
 node('freeze.cjs');
}else{
 node('freeze.cjs','audit');
 if(mode==='measure'){
  assert(!fs.existsSync('first/source.json')&&!fs.existsSync('grade01')&&!fs.existsSync('open'));
  run(kpy,'replay.py','convert');
  run(py,'grade.py','grade01','drc','measure','cam','summary');
  run(py,'copper.py','.');
  run(kpy,'courts.py');
  fs.mkdirSync('open');
  for(const ext of ['pcb','pro'])fs.copyFileSync('grade01/candidate/board.kicad_'+ext,'open/board.kicad_'+ext,fs.constants.COPYFILE_EXCL);
 }
 assert(mode!=='audit'||fs.existsSync('../../index.html'));
 node('audit.cjs');
 node('page.cjs');
 if(require(path.resolve('score.json')).status!=='CONNECTED_REVIEW'&&mode==='measure')process.exitCode=2;
}
