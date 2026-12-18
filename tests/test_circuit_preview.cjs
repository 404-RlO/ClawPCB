'use strict';
const assert=require('node:assert/strict');
const {fit,zoom,pan}=require('../integrations/agent-panel/media/preview-math');
const {sanitize,safeValue,declarations}=require('../integrations/agent-panel/media/preview-svg');
// Geometry contracts: retain off-page objects, do not distort, keep the cursor anchor fixed.
const bounds={x:-50,y:120,width:730,height:280},box=fit(bounds,1400,900);
assert.ok(box.x<=bounds.x&&box.y<=bounds.y&&box.x+box.width>=bounds.x+bounds.width&&box.y+box.height>=bounds.y+bounds.height);
assert.ok(Math.abs(box.width/box.height-1400/900)<1e-10);
const scaled=zoom(box,3,.23,.71);
assert.ok(Math.abs(box.x+.23*box.width-scaled.x-.23*scaled.width)<1e-10);
assert.ok(Math.abs(box.y+.71*box.height-scaled.y-.71*scaled.height)<1e-10);
const moved=pan(scaled,120,-40,1400,900);assert.ok(moved.x<scaled.x&&moved.y>scaled.y);assert.equal(moved.width,scaled.width);
assert.ok(Object.values(fit({x:0,y:0,width:0,height:0},0,0)).every(Number.isFinite));
// DOM fixture exercises the actual allowlist copier; no browser or graphical acceptance.
const NS='http://www.w3.org/2000/svg';
class Element{
  constructor(name,attributes={},children=[]){this.nodeType=1;this.localName=name;this.namespaceURI=NS;this.attrs={...attributes};this.childNodes=children;}
  get attributes(){return Object.entries(this.attrs).map(([name,value])=>({name,value:String(value)}));}
  getAttribute(key){return this.attrs[key]??null;}setAttribute(key,value){this.attrs[key]=String(value);}
  appendChild(child){this.childNodes.push(child);}get textContent(){return this.childNodes.map(n=>n.textContent).join('');}
  querySelectorAll(tag){return this.childNodes.filter(n=>n.nodeType===1).flatMap(n=>[...(n.localName===tag?[n]:[]),...n.querySelectorAll(tag)]);}
}
const text=value=>({nodeType:3,textContent:value});
const source=new Element('svg',{width:'1800',height:'1200'},[
  new Element('style',{},[text('.wire {stroke: #a00;fill:none} .evil { fill: url(https://example.com/secret); }')]),
  new Element('rect',{class:'boundary',width:'1800',height:'1200'}),
  new Element('g',{class:'schematic-sheet'},[new Element('rect',{width:'1700',height:'1100'})]),
  new Element('g',{'onload':'alert(1)'},[
    new Element('path',{class:'wire',d:'M 10 10 L 90 90',onclick:'alert(2)',style:'stroke-width:2;filter:url(https://example.com);'}),
    new Element('text',{},[text('<script>literal label</script>')]),
    new Element('script',{},[text('alert(3)')]),new Element('foreignObject'),
    new Element('image',{href:'https://example.com/private'}),new Element('a',{href:'javascript:alert(4)'})
  ])
]);
const parser=class {parseFromString(){return {documentElement:source,querySelector:()=>null};}};
const doc={createElementNS:(_,name)=>new Element(name),createTextNode:text};
const result=sanitize(doc,'<svg/>',parser),nodes=[result.group,...result.group.querySelectorAll('path'),...result.group.querySelectorAll('g')];
assert.equal(result.frames.length,2);assert.equal(result.page.width,1800);
const path=result.group.querySelectorAll('path')[0];assert.equal(path.getAttribute('stroke'),'#a00');assert.equal(path.getAttribute('stroke-width'),'2');
assert.equal(result.group.querySelectorAll('script').length,0);assert.equal(result.group.querySelectorAll('foreignObject').length,0);assert.equal(result.group.querySelectorAll('image').length,0);assert.equal(result.group.querySelectorAll('a').length,0);
assert.ok(nodes.every(n=>!n.attributes.some(a=>/^on/.test(a.name))));assert.match(result.group.textContent,/<script>literal label/);
assert.ok(!safeValue('fill','url(https://example.com)'));assert.ok(safeValue('mask','url(#local-mask)'));
assert.deepEqual(declarations('position:fixed;fill:expression(alert(1));stroke:#123'),{stroke:'#123'});
assert.throws(()=>sanitize(doc,'<!DOCTYPE svg [<!ENTITY x "boom">]><svg/>',parser));
console.log('PASS: aspect-correct content fit, cursor-anchored zoom, pan, SVG presentation preservation and active/external content removal; fixtures only.');

async function providerLifecycle(){
  const path=require('node:path');
  const {registerPCBPreview}=require('../integrations/agent-panel/pcb-preview');
  let provider,receive,disposePanel;const events=[];
  const uri={toString:()=> 'file:///verified/pcb.png'},media={toString:()=> 'extension/media'};
  const vscode={Uri:{file:()=>uri,joinPath:(_,name)=>({toString:()=> 'extension/'+name})},
    window:{registerCustomEditorProvider(_,value){provider=value;return {dispose(){}};}},
    commands:{getCommands:async()=>[],executeCommand:async()=>{}}};
  const context={subscriptions:[],extensionUri:media,extensionPath:path.resolve(__dirname,'../integrations/agent-panel')};
  const viewer=registerPCBPreview(vscode,context),payload={title:'alpha PCB',svg:'<svg/>',current:true};
  await viewer.open('/verified/pcb.png',payload);const document=await provider.openCustomDocument(uri);
  const panel={webview:{cspSource:'vscode-resource:',asWebviewUri:uri=>uri,onDidReceiveMessage(fn){receive=fn;return {dispose(){}};},postMessage(event){events.push(event);}},onDidDispose(fn){disposePanel=fn;}};
  await provider.resolveCustomEditor(document,panel);receive({command:'ready'});
  assert.equal(events.at(-1).svg,payload.svg);assert.equal(panel.title,payload.title);
  assert.equal(panel.webview.options.localResourceRoots.length,1);assert.match(panel.webview.html,/connect-src 'none'/);assert.doesNotMatch(panel.webview.html,/\{\{/);
  await viewer.open('/verified/pcb.png',{...payload,current:false});assert.equal(events.at(-1).current,false);
  assert.equal(typeof document.save,'undefined','preview is read-only');
  disposePanel();document.dispose();const restored=await provider.openCustomDocument(uri);await provider.resolveCustomEditor(restored,panel);receive({command:'ready'});assert.equal(events.at(-1).event,'error','restored window cannot read arbitrary files without a verified batch request');
  console.log('PASS: readonly editor lifecycle, handshake, refresh, isolated resources and closed/reloaded document handling; fixtures only.');
}
providerLifecycle().catch(error=>{console.error(error);process.exitCode=1;});
