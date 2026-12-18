'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm');
const fs=require('node:fs'),{join}=require('node:path');
const {read}=require('../proof.cjs'),{audit,verify,render,names}=require('./run.cjs');
const run=join(__dirname,'../../runs/camera01'),report=join(run,'report');
const tags=['bridge01','trunk01','merged01','fixed01','select01'];
const series=tags.map(tag=>audit('camera01',tag));
const local=t=>t==='bridge01'?join(run,'../gnd01/report/bridge01'):join(report,t);
const get=(t,f)=>read(join(local(t),f+'.json'));
test('each native and CAM receipt, scope, distance and numerical profile belongs to its board',()=>{
  const boards=new Set();
  for(const {s,tag,quality:q,native:{native:n,cam}} of series){
    assert.equal(n.drc+n.air,0);assert.equal(n.counts.vias,138);assert.equal(cam.nets,108);
    assert.equal(cam.ink,'BLOCK');assert.equal(cam.groundComponents,1);
    assert.equal(q.passed,6);assert.equal(q.checks.length,28);assert.equal(q.release,false);
    assert.deepEqual(q.transfer.plane_issues,{normal:[],fine:[],no_shells:[]});
    assert.equal(q.transfer.eligible,tag==='bridge01');
    assert(s.changed.every(k=>names.includes(k)));
    boards.add(n.pcb);
  }
  assert.equal(boards.size,5);
  assert.deepEqual(series[1].s.changed,['C_CLK','D_DATA4','D_DATA5']);
  const s=structuredClone(series[4].s);
  s.signals.D_DATA5.gaps[0][1]-=.3;
  assert.throws(()=>verify(s,get('select01','measurements')),/geometry/);
  assert.throws(()=>verify(series[0].s,get('merged01','measurements')),/geometry/);
});
test('compare all 68 pins in each mode, local supply, crystal, USB, stationary vias and unchanged signals',()=>{
  const base=get(tags[0],'measurements');
  for(const tag of tags.slice(1)){
    const m=get(tag,'measurements');
    for(const k of ['vdd','vdda','gnd','usb','clearance','vdd_widths_mil'])assert.deepEqual(m[k],base[k]);
    for(const k of Object.keys(base.signals))if(!names.includes(k))assert.deepEqual(m.signals[k],base.signals[k]);
    if(tag!=='merged01')assert.deepEqual(m.clock_via_nearest_ground,base.clock_via_nearest_ground);
    for(const model of ['normal','fine','no_shells']){
      const pins=t=>Object.fromEntries(Object.entries(get(t,'access-'+model).pins).map(([pin,q])=>[pin,q.mm]));
      assert.deepEqual(pins(tag),pins(tags[0]));
    }
    assert.equal(get(tag,'pair')['U17.18'].mm,get(tags[0],'pair')['U17.18'].mm);
  }
  const [a,,b,c,d]=series;
  assert(b.drill>a.drill);assert.equal(c.drill,a.drill);assert.equal(d.drill,a.drill);assert.equal(d.mask,a.mask);
  assert.equal(names.filter(k=>d.s.signals[k].missing<a.s.signals[k].missing-.001).length,7);
  assert(names.every(k=>d.s.signals[k].missing<a.s.signals[k].missing+.001));
  assert(d.s.signals.D_DATA5.longest<a.s.signals.D_DATA5.longest);
  assert(d.s.mm>a.s.mm&&a.s.missing-d.s.missing>43);
  const before=join(run,'../gnd01/attempts/bridge01/modules'),active=join(run,'modules');
  let moved=[];
  for(const f of fs.readdirSync(before)){
    const old=read(join(before,f)),m=read(join(active,f));
    assert.deepEqual(m,read(join(run,'attempts/select01/modules',f)));
    assert.deepEqual(m.place,old.place);
    assert.equal(m.vias.length,old.vias.length);
    moved.push(...m.vias.filter((v,i)=>JSON.stringify(v)!==JSON.stringify(old.vias[i])).map(v=>v[0]));
  }
  assert.deepEqual(moved,['D_DATA5','D_DATA5']);
});
test('the saved comparison replays every variant, net and layer, including the evidence links',()=>{
  const html=fs.readFileSync(join(report,tags.slice(1).join('-')+'.html'),'utf8');
  assert.equal(html===render(series),true,'stale rendered HTML');
  const items={},document={getElementById:id=>items[id]??={value:'0'}};
  vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document});
  for(let i=1;i<series.length;i++){
    items.versions.onclick({target:{dataset:{i:String(i)}}});
    assert(items.hash.textContent.includes(series[i].s.board));
    assert.equal(items.checks.innerHTML.match(/<tr>/g).length,28);
    for(const [,href] of items.links.innerHTML.matchAll(/href="([^"]+)"/g))assert(fs.existsSync(join(report,href)),href);
    for(const key of names){
      items.nets.onclick({target:{closest:()=>({dataset:{key}})}});
      assert(items.focus.textContent.startsWith(key));
      for(const l of [0,1,2]){
        items.layer.value=String(l);items.layer.onchange();
        assert.equal(items.maps.innerHTML.match(/<figure>/g).length,2);
        assert(!/undefined|NaN|Infinity/.test(items.maps.innerHTML));
      }
    }
  }
});
