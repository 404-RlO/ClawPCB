(function(root){
  'use strict';
  const NS='http://www.w3.org/2000/svg';
  const tags=new Set('g defs pattern mask clipPath linearGradient radialGradient stop rect path line polyline polygon circle ellipse text tspan'.split(' '));
  const geometry=new Set('id class x y x1 y1 x2 y2 cx cy r rx ry width height d points transform viewBox preserveAspectRatio dx dy rotate textLength lengthAdjust patternUnits patternContentUnits patternTransform maskUnits maskContentUnits clipPathUnits gradientUnits gradientTransform offset fx fy fr'.split(' '));
  const presentation=new Set('fill fill-rule fill-opacity stroke stroke-width stroke-linecap stroke-linejoin stroke-miterlimit stroke-dasharray stroke-dashoffset stroke-opacity opacity font-size font-family font-weight font-style text-anchor dominant-baseline alignment-baseline letter-spacing vector-effect display visibility mask clip-path stop-color stop-opacity'.split(' '));
  function safeValue(name,value){
    if(value.length>500000||/[<>\\]|[\u0000-\u001f]/.test(value))return false;
    if(/url\s*\(/i.test(value))return /^(?:url\(#[A-Za-z_][\w:.-]*\))$/.test(value);
    return !/javascript:|data:|https?:|expression\s*\(|@import|!important/i.test(value);
  }
  function declarations(text){
    const result={};
    for(const part of text.split(';')){const i=part.indexOf(':');if(i<0)continue;const name=part.slice(0,i).trim(),value=part.slice(i+1).trim();if(presentation.has(name)&&safeValue(name,value))result[name]=value;}
    return result;
  }
  function sanitize(doc,source,Parser=root.DOMParser){
    if(typeof source!=='string'||source.length>8*1024*1024||/<!DOCTYPE|<!ENTITY/i.test(source))throw Error('矢量文件格式不受支持');
    const parsed=new Parser().parseFromString(source,'image/svg+xml');
    if(parsed.querySelector('parsererror')||parsed.documentElement.localName!=='svg')throw Error('矢量文件无法解析');
    const original=parsed.documentElement,rules=new Map();
    for(const style of original.querySelectorAll('style')){
      for(const match of style.textContent.matchAll(/([^{}]+)\{([^{}]*)\}/g)){
        for(const selector of match[1].split(',')){
          const cls=/^\.([\w-]+)$/.exec(selector.trim());if(cls)rules.set(cls[1],{...rules.get(cls[1]),...declarations(match[2])});
        }
      }
    }
    const group=doc.createElementNS(NS,'g'),frames=[];let count=0;
    function copy(node,depth){
      if(++count>20000||depth>64)throw Error('矢量图结构过于复杂');
      if(node.nodeType===3)return doc.createTextNode(node.textContent);
      if(node.nodeType!==1||!tags.has(node.localName)||node.namespaceURI!==NS)return null;
      const element=doc.createElementNS(NS,node.localName),styles={};
      for(const cls of (node.getAttribute('class')||'').split(/\s+/))Object.assign(styles,rules.get(cls));
      for(const [name,value] of Object.entries(styles))element.setAttribute(name,value);
      for(const attr of node.attributes){
        if((geometry.has(attr.name)||presentation.has(attr.name))&&safeValue(attr.name,attr.value))element.setAttribute(attr.name,attr.value);
      }
      for(const [name,value] of Object.entries(declarations(node.getAttribute('style')||'')))element.setAttribute(name,value);
      if(/TscircuitAlphabet/.test(element.getAttribute('font-family')||''))element.setAttribute('font-family','Consolas, monospace');
      for(const child of node.childNodes){const next=copy(child,depth+1);if(next)element.appendChild(next);}
      const classes=(node.getAttribute('class')||'').split(/\s+/);
      if(classes.includes('schematic-sheet')||classes.includes('boundary')||classes.includes('pcb-boundary'))frames.push(element);
      return element;
    }
    for(const child of original.childNodes){const next=copy(child,0);if(next)group.appendChild(next);}
    let page=(original.getAttribute('viewBox')||'').trim().split(/[ ,]+/).map(Number);
    if(page.length!==4||!page.every(Number.isFinite)||page[2]<=0||page[3]<=0)page=[0,0,parseFloat(original.getAttribute('width'))||1800,parseFloat(original.getAttribute('height'))||1200];
    if(!page.every(n=>Number.isFinite(n)&&Math.abs(n)<1e7)||page[2]<=0||page[3]<=0)throw Error('矢量图尺寸无效');
    return {group,frames,page:{x:page[0],y:page[1],width:page[2],height:page[3]}};
  }
  const api={sanitize,safeValue,declarations};
  if(typeof module==='object')module.exports=api;else root.PreviewSVG=api;
})(globalThis);
