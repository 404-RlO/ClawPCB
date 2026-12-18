'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm');
const fs=require('fs'),path=require('path');
const {read,hash,verify}=require('./first.cjs'),{score}=require('./score.cjs');
const {check,survey,draft,review}=require('./planning.cjs'),{render,getCase}=require('./compare.cjs');
const location=path.resolve(__dirname,'../../runs/plan01');
const base=fs.existsSync(path.join(location,'work'))?location:path.resolve(__dirname,'..');
function inDir(d,fn){const here=process.cwd();process.chdir(path.join(base,d));try{return fn()}finally{process.chdir(here)}}
for(const [id,n,probes] of [['J04',4,22],['J05',8,81]]){
 test(id+' · recheck plan, first merge, both ends and copper',()=>inDir('',()=>{
  const a=getCase(id);assert.equal(a.matches.length,n);assert(a.matches.every(x=>x.every(Boolean)));
  assert.equal(a.mounts.length,4);assert.equal(a.s.cam.probes,probes);
  assert.equal(a.s.summary,'CONNECTED_REVIEW');assert.equal(a.s.metrics.unconnected,0);assert.equal(a.s.release,false);
  inDir('work/'+id,()=>{
    const f=verify(id),s=read('score.json');
    assert.deepEqual(score(id,s.tag,f),s);
    assert.deepEqual(Object.values(f.interfaces).flat(),[]);
    const t=read('first/input/task.json'),p=read('first/plan.json');
    const facts=survey(t);assert.deepEqual(facts,read('survey.json'));
    assert.deepEqual(draft(facts),read('plan.template.json'));
    assert.deepEqual(check(t,p),read('first/dispatch.json').contract);
    assert.equal(fs.readFileSync('plan.svg','utf8'),require('./map.cjs').svg(t,p,check(t,p)));
    for(const k of ['lead',...Object.keys(p.roles)]){
      assert(read('first/owners.json')[k]);assert.equal(hash('modules/'+k+'.json'),hash('first/modules/'+k+'.json'));
      for(const phase of ['before','after'])assert(fs.existsSync('panels/'+k+'-'+phase+'.png'));
    }
  });
 }));
 test(id+' · reject incomplete, inconsistent, conflicting or disconnected dispatch',()=>inDir('work/'+id,()=>{
   const t=read('first/input/task.json'),p=read('first/plan.json');
   const bad=(mutate,re)=>{const q=structuredClone(p);mutate(q);assert.throws(()=>check(t,q),re)};
   assert.throws(()=>check(t,draft(survey(t))),/no modules/);
   bad(x=>delete x.nets.VIN,/classify every net/);
   bad(x=>x.flows[0].return=[],/path and return/);
   bad(x=>x.flows[0].path.push('Q998.1'),/unknown flow/);
   bad(x=>x.flows[0].path=id==='J04'?['U4.1','R1.1']:['P3.1','P2.3'],/path jumps/);
   bad(x=>x.anchor.TP2[1]+=2,/fixed hole/);
   bad(x=>delete x.terminals[Object.keys(x.terminals)[0]],/anchor terminal/);
   bad(x=>x.ports.push([...x.ports[0]]),/duplicate port/);
   bad(x=>x.ports[0][3]=8,/bad port geometry/);
   bad(x=>x.ports[0][6]=1,/bad port geometry/);
   bad(x=>x.ports=x.ports.filter(a=>a[0]!== (id==='J04'?'VOUT':'-5V')),/missing handoff/);
   bad(x=>{const [a,b]=Object.values(x.roles);b.boxes.push(a.boxes[0])},/zones/);
   bad(x=>x.corridors[0][2][2]=50000,/invalid corridor/);
 }));
 test(id+' · reject moved parts and missing, narrow or displaced handoffs',()=>inDir('work/'+id,()=>{
   const t=read('first/input/task.json'),p=read('first/plan.json');
   const role=id==='J04'?'sense':'loads',m=read('first/modules/'+role+'.json');
   assert.deepEqual(review(t,p,role,m),[]);
   const [n,,,l,x,y,d]=p.ports.find(a=>a[0]===(id==='J04'?'VOUT':'+5V'));
   const checkChange=(change,re)=>{const q=structuredClone(m);change(q);assert(review(t,p,role,q).some(s=>re.test(s)))};
   checkChange(q=>q.routes=[],/handoff/);
   checkChange(q=>{for(const v of q.routes)if(v[0]===n&&v[1]===l)v[2]=d-1},/handoff/);
   checkChange(q=>{for(const v of q.routes)for(const pt of v.slice(3))if(pt[0]===x&&pt[1]===y)pt[0]+=2},/handoff/);
   checkChange(q=>Object.values(q.place)[0][0]=0,/zone/);
   checkChange(q=>q.vias.push(['unassigned',8,8]),/net owner/);
 }));
}
test('offline comparison · all modes, layer toggles, port selection and links',()=>inDir('',()=>{
 const html=fs.readFileSync('index.html','utf8');assert(html===render(),'stale page');
 const items={},doc={getElementById:k=>items[k]??={checked:true}};
 vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document:doc});
 const click=(k,i)=>items[k].onclick({target:{closest:()=>({dataset:{i:String(i)}})}});
 for(const [i,id,n]of [[0,'J04',4],[1,'J05',8]]){
   click('boards',i);assert(items.title.textContent.includes(id));
   assert.equal(items.ports.innerHTML.split('两端匹配').length-1,n);
   for(const [,link]of items.links.innerHTML.matchAll(/href="([^"]+)"/g))assert(fs.existsSync(link),link);
   for(const mode of [0,1,2]){
     click('modes',mode);
     for(const k of ['refs','F','B'])for(const b of [false,true]){
       items[k].checked=b;items[k].onchange();
       const svg=items.plot.innerHTML;
       assert(!/NaN|undefined|Infinity/.test(svg));assert(svg.startsWith('<svg')&&svg.endsWith('</svg>'));
       if(k!=='refs')assert.equal(svg.includes(k==='F'?'#fa8959':'#56bafe'),mode!==0&&b);
     }
     for(let j=0;j<n;j++){click('ports',j);assert(items.plot.innerHTML.includes('r="52"'));click('ports',j)}
   }
 }
}));
