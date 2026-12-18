'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const path=require('node:path'),fs=require('node:fs'),vm=require('node:vm');
const {read}=require('../proof.cjs');
const {summary,manifest}=require('./run.cjs');
const root=path.join(__dirname,'../../runs/gnd01');
const tags=['original','core01','combined01','bridge01'];
const dir=t=>path.join(root,'attempts',t);
const report=t=>path.join(root,'report',t);
const get=(t,f)=>read(path.join(report(t),f+'.json'));
test('all four CAM and native receipts bind to corresponding measurement sets',()=>{
  for(const t of tags){
    assert.deepEqual(manifest(report(t)),get(t,'checksums'));
    const v=summary(dir(t),report(t),t);
    assert.equal(v.native.release,false);
    assert.equal(v.native.cam.ink,'BLOCK');
    assert.equal(v.added.length,[0,2,11,12][tags.indexOf(t)]);
  }
  assert.throws(()=>summary(dir('core01'),report('combined01'),'combined01'),/equal/);
});
test('only specified signal and additional ground vias changed',()=>{
  const modules=t=>path.join(dir(t),'modules');
  for(const t of tags.slice(1))for(const f of fs.readdirSync(modules('original'))){
    const a=read(path.join(modules('original'),f)),b=read(path.join(modules(t),f));
    assert.deepEqual(b.place,a.place);
    assert.deepEqual(b.vias.slice(0,a.vias.length),a.vias);
    assert(b.vias.slice(a.vias.length).every(v=>v[0]==='GND'));
    if(t==='bridge01'&&f==='sync.json'){
      assert.deepEqual(a.routes[1].slice(0,2),['C_HSYNC',2]);
      assert.deepEqual(b.routes[1].slice(0,2),['C_HSYNC',2]);
      assert.deepEqual(b.routes[1].slice(2,4),a.routes[1].slice(2,4));
      assert.deepEqual(b.routes[1].slice(-2),a.routes[1].slice(-2));
      b.routes[1]=a.routes[1];
    }
    assert.deepEqual(b.routes,a.routes);
  }
});
test('zero regression for measured decoupling, crystal, USB and ground access on these snapshots',()=>{
  const a=get('original','measurements');
  for(const t of tags.slice(1)){
    const b=get(t,'measurements');
    for(const k of ['vdd','vdda','usb','clearance'])assert.deepEqual(b[k],a[k]);
    assert.deepEqual(b.gnd.slice(0,6),a.gnd.slice(0,6));
    for(const k of Object.keys(a.signals))if(k!=='C_HSYNC')assert.deepEqual(a.signals[k],b.signals[k]);
    for(const model of ['normal','fine','no_shells']){
      const old=get('original','access-'+model).pins,current=get(t,'access-'+model).pins;
      for(const [k,v] of Object.entries(current))assert(v.mm<=old[k].mm);
    }
  }
});
test('standalone report controls render every pin, grid and snapshot in a DOM stub',()=>{
  const html=fs.readFileSync(report(tags.join('-')+'.html'),'utf8');
  const items={};
  const element=()=>({children:[],add(){},append(e){this.children.push(e)},setAttribute(k,v){this[k]=v}});
  const doc={getElementById:k=>items[k]??=element(),createElement:element};
  doc.getElementById('pin').value='pair';doc.getElementById('model').value='normal';
  const context=vm.createContext({document:doc,Option:function(){}});
  vm.runInContext(html.split('<script>')[1].split('</script>')[0],context);
  assert.equal(items.tabs.children.length,4);
  for(let i=0;i<4;i++){
    items.tabs.children[i].onclick();
    for(const zoom of [true,false])for(const mode of ['normal','fine','no_shells']){
      items.zoom.checked=zoom;items.model.value=mode;
      for(const pin of ['pair',...Object.keys(get('original','access-normal').pins)]){
        items.pin.value=pin;items.pin.onchange();
        assert(!/undefined|NaN|Infinity/.test(items.board.innerHTML+items.board.viewBox));
        assert(items.board.innerHTML.includes('<polyline'));
      }
    }
    for(const [,link] of items.links.innerHTML.matchAll(/href="([^"]+)"/g))assert(fs.existsSync(report(link)));
  }
});
