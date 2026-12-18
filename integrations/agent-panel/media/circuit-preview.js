'use strict';
const api=acquireVsCodeApi(),$=id=>document.getElementById(id);
const stage=$('stage'),viewport=$('viewport'),scene=$('scene');
let page={x:0,y:0,width:1800,height:1200},box={...page},frames=[],loaded=false,drag=null,mode='content',size={width:1,height:1};
function draw(){viewport.setAttribute('viewBox',`${box.x} ${box.y} ${box.width} ${box.height}`);$('zoom').textContent=Math.round(stage.clientWidth/box.width*100)+'%';}
function fit(content=true){
  if(!loaded)return;mode=content?'content':'page';
  for(const frame of frames)frame.setAttribute('display',content?'none':'inline');
  const bounds=content?scene.getBBox():page;
  box=PreviewMath.fit(bounds.width>0&&bounds.height>0?bounds:page,stage.clientWidth,stage.clientHeight);draw();
}
function zoom(factor,u=.5,v=.5){
  if(!loaded)return;
  const current=stage.clientWidth/box.width,target=Math.max(.01,Math.min(100,current*factor));
  box=PreviewMath.zoom(box,target/current,u,v);mode='manual';draw();
}
$('fit').onclick=()=>fit();$('page').onclick=()=>fit(false);$('plus').onclick=()=>zoom(1.3);$('minus').onclick=()=>zoom(1/1.3);
$('actual').onclick=()=>zoom(box.width/stage.clientWidth);
stage.addEventListener('wheel',event=>{event.preventDefault();const r=stage.getBoundingClientRect();zoom(Math.exp(-Math.max(-300,Math.min(300,event.deltaY))*.002),(event.clientX-r.left)/r.width,(event.clientY-r.top)/r.height);},{passive:false});
stage.addEventListener('pointerdown',event=>{if(event.button!==0||!loaded)return;stage.focus();stage.setPointerCapture(event.pointerId);drag={id:event.pointerId,x:event.clientX,y:event.clientY};stage.classList.add('dragging');});
stage.addEventListener('pointermove',event=>{if(!drag||event.pointerId!==drag.id)return;box=PreviewMath.pan(box,event.clientX-drag.x,event.clientY-drag.y,stage.clientWidth,stage.clientHeight);drag.x=event.clientX;drag.y=event.clientY;mode='manual';draw();});
function stopDrag(){drag=null;stage.classList.remove('dragging');}
stage.addEventListener('pointerup',stopDrag);stage.addEventListener('pointercancel',stopDrag);stage.addEventListener('lostpointercapture',stopDrag);stage.addEventListener('dblclick',()=>fit());
window.addEventListener('keydown',event=>{if(event.ctrlKey||event.metaKey||event.altKey)return;const key=event.key.toLowerCase();if(['f','0','+','=','-'].includes(key)){event.preventDefault();if(key==='f')fit();else if(key==='0')fit(false);else zoom(key==='-'?1/1.3:1.3);}});
new ResizeObserver(()=>{
  const next={width:stage.clientWidth,height:stage.clientHeight};if(!next.width||!next.height)return;
  if(loaded){if(mode==='manual'){const center={x:box.x+box.width/2,y:box.y+box.height/2},scale=size.width/box.width;box={x:center.x-next.width/scale/2,y:center.y-next.height/scale/2,width:next.width/scale,height:next.height/scale};draw();}else fit(mode==='content');}size=next;
}).observe(stage);
window.addEventListener('message',async({data})=>{
  if(!['preview','error'].includes(data.event))return;
  if(data.event==='error'){$('message').hidden=false;$('message').textContent=data.error;return;}
  try{
    loaded=false;scene.replaceChildren();frames=[];$('title').textContent=data.title;stage.classList.toggle('schematic',data.kind==='schematic');
    if(data.svg){const result=PreviewSVG.sanitize(document,data.svg);scene.append(result.group);frames=result.frames;page=result.page;$('format').textContent='SVG 矢量';}
    else{
      const src='data:image/png;base64,'+data.png,image=new Image();image.src=src;await image.decode();
      page={x:0,y:0,width:image.naturalWidth,height:image.naturalHeight};const node=document.createElementNS('http://www.w3.org/2000/svg','image');node.setAttribute('href',src);node.setAttribute('width',page.width);node.setAttribute('height',page.height);scene.append(node);$('format').textContent='PNG 兼容预览';$('format').title=data.fallback||'';
    }
    $('note').textContent=(data.current?'当前批次':'历史批次')+' · 预览不代表制造与实物验收';
    loaded=true;$('message').hidden=true;size={width:stage.clientWidth,height:stage.clientHeight};fit();
  }catch(error){$('message').hidden=false;$('message').textContent='预览读取失败：'+error.message;}
});
api.postMessage({command:'ready'});
