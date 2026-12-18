'use strict';
// Rebuild the comparison from the two archived first submissions and checked exports.
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const {read,hash,verify}=require('./first.cjs'),{score}=require('./score.cjs');
const {review}=require('./planning.cjs');
function getCase(id){
 const here=process.cwd();
 try{
  process.chdir(path.join('work',id));
  const s=read('score.json'),f=verify(id),p=read('first/plan.json'),t=read('first/input/task.json');
  assert.deepEqual(score(id,s.tag,f),s);
  assert.equal(hash('plan.json'),hash('first/plan.json'));
  const copper=read('copper.json'),poses=read(s.tag+'/candidate/poses.json');
  assert.equal(copper.board,s.pcb);assert.equal(copper.holes.length,s.cam.drills);
  assert.equal(s.layers,2);
  for(const ext of ['pcb','pro'])assert.equal(hash('open/board.kicad_'+ext),hash(s.tag+'/candidate/board.kicad_'+ext));
  const matches=p.ports.map(port=>port.slice(1,3).map(k=>{
    const m=read('first/modules/'+k+'.json');
    return !review(t,{...p,ports:[port]},k,m).some(x=>x.startsWith('handoff '));
  }));
  const mounts=[];
  for(const [k,[x,y,angle]] of Object.entries(poses)){
    for(const [,n,u,v,,d] of t.parts[k].pads)if(d&&!n&&/^TP[1-4]$/.test(k)){
      const sign=angle?-1:1;mounts.push([x+sign*u,y+sign*v,d]);
    }
  }
  return {s,p,matches,copper,poses,mounts,outline:t.size_mil,
   plan:fs.readFileSync('plan.svg','utf8').replace(/^[\s\S]*?<svg[^>]*>/,'').replace(/<\/svg>\s*$/,'')};
 }finally{process.chdir(here)}
}
function render(){
 const cases=['J04','J05'].map(getCase);
 return fs.readFileSync(path.join(__dirname,'compare.html'),'utf8').replace('/*DATA*/[]',()=>JSON.stringify(cases).replaceAll('<','\\u003c'));
}
module.exports={getCase,render};
if(require.main===module)fs.writeFileSync('index.html',render(),{flag:'wx'});
