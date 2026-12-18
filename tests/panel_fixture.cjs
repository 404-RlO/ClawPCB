'use strict';
// Minimal DOM fixture: no browser, VS Code or graphical acceptance.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
class Element{
  constructor(tag='div'){
    this.tag=tag;this.children=[];this.dataset={};this.listeners={};this.attributes={};this._value='';this._text='';this.checked=true;this.scrollTop=0;this.scrollHeight=0;this.clientHeight=0;
    this.classList={add:(...values)=>{this.className=[...new Set([...(this.className||'').split(' '),...values])].filter(Boolean).join(' ');}};
  }
  set value(v){this._value=String(v);}get value(){return this._value;}
  set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(x=>x.textContent).join('');}
  set innerHTML(_){throw Error('Dynamic HTML is not allowed');}
  append(...nodes){for(const n of nodes){assert.ok(n instanceof Element);this.children.push(n);if(this.tag==='select'&&!this.value)this.value=n.value;}}
  replaceChildren(...nodes){this.children=[];this._text='';if(this.tag==='select')this.value='';this.append(...nodes);}
  addEventListener(type,fn){this.listeners[type]=fn;}
  setAttribute(name,value){this.attributes[name]=String(value);}getAttribute(name){return this.attributes[name];}
  removeAttribute(name){delete this.attributes[name];}
  focus(){this.focused=true;}
  get firstChild(){return this.children[0];}
}
function loadPanel(initialState={}){
  const root=path.resolve(__dirname,'..');
  const html=fs.readFileSync(path.join(root,'integrations/agent-panel/media/panel.html'),'utf8');
  const elements={};
  for(const match of html.matchAll(/<(\w+)[^>]*\bid="([^"]+)"[^>]*>/g)){
    assert.ok(!elements[match[2]],'duplicate ID: '+match[2]);const node=new Element(match[1]);node.hidden=/\shidden(?:\s|>)/.test(match[0]);elements[match[2]]=node;
  }
  const messages=[];let state=structuredClone(initialState);
  const context=vm.createContext({document:{getElementById:id=>{assert.ok(elements[id],id);return elements[id];},createElement:tag=>new Element(tag),querySelectorAll:()=>[]},
    acquireVsCodeApi:()=>({postMessage:m=>messages.push(JSON.parse(JSON.stringify(m))),getState:()=>state,setState:value=>{state=structuredClone(value);}}),window:{addEventListener(){}},setInterval:()=>1,clearInterval(){},Date,console});
  for(const name of ['markdown.js','panel.js'])vm.runInContext(fs.readFileSync(path.join(root,'integrations/agent-panel/media',name),'utf8'),context);
  return {elements,messages,context,html,state:()=>structuredClone(state),receive:event=>{context.eventFixture=event;vm.runInContext('receive(eventFixture)',context);}};
}
module.exports={Element,loadPanel};
