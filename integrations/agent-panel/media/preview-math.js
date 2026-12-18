(function(root){
  'use strict';
  function fit(bounds, width, height, padding=1.08){
    const ratio=Math.max(1,width)/Math.max(1,height);
    let w=Math.max(1,bounds.width)*padding,h=Math.max(1,bounds.height)*padding;
    if(w/h<ratio)w=h*ratio;else h=w/ratio;
    return {x:bounds.x+(bounds.width-w)/2,y:bounds.y+(bounds.height-h)/2,width:w,height:h};
  }
  function zoom(box,factor,u=.5,v=.5){
    const width=box.width/factor,height=box.height/factor;
    return {x:box.x+u*(box.width-width),y:box.y+v*(box.height-height),width,height};
  }
  function pan(box,dx,dy,width,height){return {...box,x:box.x-dx*box.width/width,y:box.y-dy*box.height/height};}
  const api={fit,zoom,pan};
  if(typeof module==='object')module.exports=api;else root.PreviewMath=api;
})(globalThis);
