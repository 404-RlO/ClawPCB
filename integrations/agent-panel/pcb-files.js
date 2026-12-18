'use strict';
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const outputs={pcb_png:'work/dist/circuits/05-claw2-button-led-module/pcb.png',schematic_png:'work/dist/circuits/05-claw2-button-led-module/schematic.png',
  gerbers:'work/dist/circuits/05-claw2-button-led-module/module-gerbers.zip',kicad:'work/dist/circuits/05-claw2-button-led-module/module-kicad.zip',
  netlist:'work/dist/circuits/05-claw2-button-led-module/module-netlist.txt',circuit:'work/dist/circuits/05-claw2-button-led-module/circuit.json',
  bom:'work/bom.csv',pnp:'work/pick-and-place.csv',bom_notes:'work/bom-supplement.csv',verification:'work/verification.json',copper:'work/review/gerber-copper-review.json',report:'summary.json'};
function projectName(project){if(typeof project!=='string'||!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(project))throw Error('PCB工程无效');return project;}
function directFile(filename){if(!fs.statSync(filename).isFile()||path.relative(path.resolve(filename),fs.realpathSync(filename))!=='')throw Error('PCB文件不存在或含链接');return filename;}
function checkedArtifact(root,event){
  projectName(event.project);if(!/^[a-f0-9]{32}$/.test(event.run_id)||!Object.hasOwn(outputs,event.key))throw Error('PCB批次或产物无效');
  const expected=path.join(root,'.local/pcb-runs',event.project,event.run_id,outputs[event.key]);
  if(typeof event.path!=='string'||path.relative(path.resolve(expected),path.resolve(event.path))!=='')throw Error('PCB产物路径不匹配');
  directFile(expected);const size=fs.statSync(expected).size;if(size>64*1024*1024||size!==event.bytes)throw Error('PCB产物大小不匹配');
  const bytes=fs.readFileSync(expected);if(crypto.createHash('sha256').update(bytes).digest('hex')!==event.sha256)throw Error('PCB产物哈希已变化');
  if(event.purpose==='preview'&&(!event.key.endsWith('_png')||!bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))))throw Error('仅允许预览PNG');
  if(!['preview','open','download'].includes(event.purpose))throw Error('PCB产物操作无效');
  if(event.purpose==='download'&&!event.current)throw Error('旧批次不能作为当前制造输出导出');
  return expected;
}
function checkedDraft(root,event){
  const expected=path.join(root,'.local/pcb-designs',projectName(event.project),'circuits/05-claw2-button-led-module.circuit.tsx');
  if(typeof event.path!=='string'||path.relative(path.resolve(expected),path.resolve(event.path))!=='')throw Error('PCB草稿路径不匹配');
  return directFile(expected);
}
module.exports={checkedArtifact,checkedDraft};
