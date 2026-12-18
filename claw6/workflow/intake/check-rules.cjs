'use strict';
// Independent review on the same frozen, refilled candidate. No rerouting, no scoring.
const fs=require('fs'),path=require('path'),assert=require('assert/strict'),cp=require('child_process');
const {read,write,hash}=require('../first/first.cjs'),{tally}=require('../first/score.cjs');
const base=process.env.CLAW5_HOME||path.resolve(__dirname,'../../../claw5');
const cli=process.env.KICAD_CLI||path.join(base,'.local/kicad/bin/kicad-cli.exe');
const cwd=path.resolve(process.argv[2]),cfg=read(path.join(cwd,'case.json'));
const spec=read(path.join(base,'benchmark/constraints/K.lock.json'))[cfg.case];
assert(spec.split==='dev'&&spec.layers===2&&spec.mode==='A');
const src=path.join(base,'benchmark/cases',cfg.case);
const score=read(path.join(cwd,'score.json')),original=path.join(cwd,score.tag,'candidate','board.kicad_pcb');
assert.equal(hash(original),score.pcb);
assert.deepEqual(spec.inputs,read(path.join(cwd,'first/input/task.json')).source);
const folder=path.join(cwd,'rule-check');
fs.mkdirSync(folder);
const board=path.join(folder,'board.kicad_pcb');
fs.copyFileSync(original,board);
const rules={};
for(const file of ['board.kicad_pro','board.kicad_dru']){
 if(!spec.inputs[file])continue;
 fs.copyFileSync(path.join(src,file),path.join(folder,file));
 rules[file]=hash(path.join(folder,file));
 assert.equal(rules[file],spec.inputs[file]);
}
const results={};
for(const mode of ['refill','reopen']){
 const file=path.join(folder,mode+'.json');
 cp.execFileSync(cli,['pcb','drc','--format','json','--severity-all','--all-track-errors',...(mode==='refill'?['--refill-zones']:[]),'-o',file,board],{windowsHide:true,stdio:'pipe'});
 assert.equal(hash(board),score.pcb);
 const r=read(file);
 const counts=tally(r);
 const types={};
 for(const item of r.violations){
  const key=item.severity+' '+item.type;types[key]=(types[key]||0)+1;
 }
 results[mode]={counts,types,sha256:hash(file)};
}
for(const [file,h] of Object.entries(rules))assert.equal(hash(path.join(folder,file)),h);
const summary={id:cfg.case,pcb:score.pcb,rules,results,standalone:true};
write(path.join(folder,'review.json'),summary);
console.log(JSON.stringify(summary));
