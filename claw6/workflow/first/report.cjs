'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const {read,verify,write,hash}=require('./first.cjs'),{score}=require('./score.cjs');
function loadCase(spec){
 const {id}=spec,orig=process.cwd();
 assert(/^J\d+$/.test(id));
 process.chdir('work/'+id);
 try{
   const result=read('score.json'),pre=verify(id);
   assert.deepEqual(result,score(id,result.tag,pre));
   const task=read('first/input/task.json'),plan=read('first/plan.json');
   const poses=read(result.tag+'/candidate/poses.json'),copper=read('copper.json');
   assert.equal(copper.board,result.pcb);
   const team=read('first/owners.json');
   return {...spec,...result,poses,copper,width:task.size_mil[0]*.0254,height:task.size_mil[1]*.0254,
     radius:task.size_mil[2]*.0254,roles:Object.entries(plan.roles).map(([role,r])=>[team[role],r.refs.join(' · ')])};
 }finally{process.chdir(orig)}
}
function render(){
 const bundle=read('run.json').cases.map(loadCase);
 return fs.readFileSync(path.join(__dirname,'template.html'),'utf8').replace('/*CASES*/[]',()=>JSON.stringify(bundle).replaceAll('<','\\u003c'));
}
if(require.main===module)write('index.html',render());
module.exports={render};
