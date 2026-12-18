'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm');
const fs=require('fs'),path=require('path'),os=require('os');
const {read,hash,verify,planCheck,collect}=require('./first.cjs'),{score,tally}=require('./score.cjs');
const {render}=require('./report.cjs');
const base=path.resolve(__dirname,'../../runs/blind01');
const suite=fs.existsSync(path.join(base,'run.json'))?base:path.resolve(__dirname,'..');
function cwd(dir,fn){const saved=process.cwd();process.chdir(dir);try{return fn()}finally{process.chdir(saved)}}
for(const {id} of read(path.join(suite,'run.json')).cases)test(id+' · frozen submission, first checks and exports agree',()=>cwd(path.join(suite,'work',id),()=>{
 const f=verify(id),s=read('score.json');
 assert.deepEqual(s,score(id,s.tag,f));
 assert.equal(s.metrics.unconnected,0);assert.equal(s.summary,'CONNECTED_REVIEW');assert.equal(s.release,false);
 assert.equal(s.metrics.pads,s.cam.probes);
 assert.equal(s.reopen.warnings,s.warnings.lib_footprint_issues+s.warnings.silk_over_copper);
 const plan=read('first/plan.json'),task=read('first/input/task.json');
 assert.deepEqual(collect(task,plan,'modules'),collect(task,plan,'first/modules'));
 const keys=Object.keys(plan.roles);
 for(const k of keys)for(const stage of ['before','after'])assert(fs.existsSync('panels/'+k+'-'+stage+'.png'));
 const bad=structuredClone(plan);
 bad.roles[keys[1]].refs.push(bad.roles[keys[0]].refs[0]);
 assert.throws(()=>planCheck(task,bad),/assign every part/);
 const r=read('grade/candidate/reopen.json');
 r.ignored_checks.push({key:'unconnected_items'});assert.throws(()=>tally(r));
 assert.throws(()=>score(id,'grade',{...f,pcb:'wrong-board'}));
}));
test('the first merge cannot be replaced and modified files fail verification',()=>{
 const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'claw-first-'));
 const src=path.join(suite,'work/J01');
 // Only operate on disposable test copies. No production snapshots are changed.
 for(const f of ['first','input','dispatch.json','owners.json','plan.json','tasks','modules'])fs.cpSync(path.join(src,f),path.join(tmp,f),{recursive:true});
 cwd(tmp,()=>{
   const f=verify('J01');
   const retry=require('child_process').spawnSync(process.execPath,[path.join(__dirname,'first.cjs'),'freeze','J01'],{windowsHide:true,encoding:'utf8'});
   assert.notEqual(retry.status,0);assert.match(retry.stderr,/EEXIST/);
   assert.equal(hash('first/board.kicad_pcb'),f.pcb);
   fs.appendFileSync('first/modules/lead.json','\n');
   assert.throws(()=>verify('J01'));
 });
});
test('view every case, layer and evidence link',()=>cwd(suite,()=>{
 const html=fs.readFileSync('index.html','utf8');assert(html===render(),'stale report');
 const items={},doc={getElementById:id=>items[id]??={checked:false}};
 vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document:doc});
 for(const [i,c] of read('run.json').cases.entries()){
  items.rows.onclick({target:{closest:()=>({dataset:{i:String(i)}})}});
  assert(items.title.textContent.includes(c.name));
  for(const [,url]of items.links.innerHTML.matchAll(/href="([^"]+)"/g))assert(fs.existsSync(url),url);
  for(const [,layer]of items.layers.innerHTML.matchAll(/data-layer="([^"]+)"/g))for(const value of [true,false]){
   items.refs.checked=value;items.zoom.checked=value;
   items.layers.onclick({target:{dataset:{layer}}});
   assert(!/undefined|NaN|Infinity/.test(items.svg.innerHTML+items.warnings.textContent));
   if(layer==='F')assert(items.svg.innerHTML.includes('<path'));
  }
 }
}));
