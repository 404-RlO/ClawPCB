'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const {read,hash}=require('../tool/first.cjs');
function render(){
 const {s,t,p,m,ports,receipts}=require('./audit.cjs').audit();
 const copper=read('copper.json'),courts=read('courtyards.json'),raw=read('first/dispatch.json');
 assert.equal(copper.board,s.pcb);assert.equal(copper.holes.length,s.cam.plated_drills);
 for(const ext of ['pcb','pro'])assert.equal(hash('open/board.kicad_'+ext),hash(s.tag+'/candidate/board.kicad_'+ext));
 const plan=fs.readFileSync('plan.svg','utf8');assert.equal(plan,require('../tool/map.cjs').svg(t,p,raw.contract));
 const history=fs.readdirSync('first/receipts/history').map(file=>read('first/receipts/history/'+file)).sort((a,b)=>a.ts.localeCompare(b.ts)).map(r=>[r.local.role,r.errors]);
 const data={s,p,profile:read('input/profile.json'),outline:t.size_mil,pins:raw.contract.pads,pose:m.place,permanent:t.permanent,ports,courts,copper,receipts,history,plan:plan.replace(/^[\s\S]*?<svg[^>]*>/,'').replace(/<\/svg>\s*$/,'')};
 return fs.readFileSync(path.join(__dirname,'page.html'),'utf8').replace('/*CASE*/{}',()=>JSON.stringify(data).replaceAll('<','\\u003c'));
}
if(require.main===module){
 const file='../../index.html',html=render();
 if(fs.existsSync(file))assert(fs.readFileSync(file,'utf8')===html,'stale report');else fs.writeFileSync(file,html,{flag:'wx'});
}
module.exports={render};
