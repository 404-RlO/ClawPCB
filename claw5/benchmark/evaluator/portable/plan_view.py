"""Self-contained copper planning viewer. No solver or board mutations."""
import argparse
import json
from pathlib import Path


def render(plan, data):
    """Return an offline HTML document. Only pre-routing geometry is exported."""
    payload = {"plan": {k: plan[k] for k in ("frame", "pitch", "capacity", "demand", "nets", "bundles")},
               "outline": data.get("outline", []),
               "pads": [{k: pad[k] for k in ("xy", "shapes", "layers", "ref", "pin",
                                             "value", "footprint", "net") if k in pad}
                        for pad in data["pads"]]}
    if "banks" in plan:
        payload["plan"]["banks"] = plan["banks"]["pairs"]
    # A JSON script is still parsed as HTML raw text until its closing tag.
    safe = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    safe = safe.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return _PAGE.replace("__PAYLOAD__", safe)


_PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Claw5 · 预布线规划</title>
<style>
*{box-sizing:border-box}
:root{color:#172c37;background:#edf1f4;font:14px/1.5 "Segoe UI","Microsoft YaHei",sans-serif;--sub:#58717c;--teal:#006c69}
body{margin:0;height:100dvh;display:flex;flex-direction:column}
header,.row,.bar,nav,.stats,.seg{display:flex;align-items:center}
header{gap:16px;padding:16px 24px;border-bottom:1px solid #dce3e7;background:white}
h1{font-size:19px;margin:0;letter-spacing:.03em}
small,.sub{color:var(--sub);font-size:12px}
strong,.numeric{font-variant-numeric:tabular-nums}
.logo{padding:9px;border-radius:10px;background:#102b35;display:flex}
.stats{margin-left:auto;gap:26px}
.stats b{display:block;font-size:20px;line-height:1.25}
main{flex:1;min-height:0;display:grid;grid-template-columns:305px 1fr;gap:14px;padding:14px}
aside,article{display:flex;flex-direction:column;background:white;border:1px solid #dbe3e6;min-height:0;min-width:0;border-radius:14px;overflow:hidden}
button,input,select{font:inherit;cursor:pointer;color:inherit;background:none;border:0;padding:7px 10px;border-radius:7px}
button:hover{background:#e3eeef}
button:focus-visible,input:focus-visible,select:focus-visible,canvas:focus-visible{outline:2px solid #29b7ae;outline-offset:-2px}
.seg,nav{background:#edf2f5;border-radius:9px;padding:3px;gap:2px}
.seg button,nav button{white-space:nowrap;padding:6px 11px;font-size:13px}
nav button{flex:1}
button[aria-pressed=true]{background:white;color:var(--teal);box-shadow:0 1px 4px #284a5a20;font-weight:650}
.filters{display:grid;gap:9px;padding:13px;border-bottom:1px solid #e0e9ed}
input,select{width:100%;min-width:0;max-width:100%;border:1px solid #d9e2e8;background:white;font-size:13px}
input{cursor:text}
#rows{overflow:auto;padding:6px;scrollbar-width:thin}
.entry{display:grid;align-items:center;text-align:left;width:100%;padding:10px 9px;gap:0 9px;grid-template-columns:34px 1fr auto;overflow:hidden}
.entry .num{font:12px Consolas,monospace;text-align:center;grid-row:1/3;color:#506e7e}
.entry strong,.entry small{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;min-width:0}
.entry small{grid-column:2/4}
.entry b{font-size:12px;color:#007b72}
.entry.active{background:#dbf4ee;box-shadow:inset 3px 0 #088878}
.entry.hot b{color:#bd4d25}
.bar{gap:10px;justify-content:space-between;flex-wrap:wrap;padding:11px 14px}
.row{gap:8px;flex-wrap:wrap}
#map{position:relative;flex:1;min-height:220px;background:#0c1c29;color:#eff8fa;overflow:hidden}
canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:none;cursor:crosshair}
#tip,.zoom,.legend{position:absolute;background:#122837ec;border:1px solid #345061;border-radius:9px;box-shadow:0 3px 12px #05131b44;font-size:12px}
#tip{pointer-events:none;padding:7px 10px;max-width:min(300px,90%);overflow-wrap:anywhere;white-space:pre-line}
.zoom{right:12px;top:12px;display:grid;overflow:hidden}
.zoom button{font:18px/1.2 Arial;color:#def5fa;border-radius:0}
.zoom button:hover{background:#355265}
.legend{bottom:12px;left:12px;max-width:calc(100% - 24px);pointer-events:none;display:flex;gap:12px;flex-wrap:wrap;padding:6px 10px}
.legend span{display:flex;align-items:center;gap:6px}
.legend i{width:9px;height:9px;border-radius:3px}
#info{padding:14px 18px;min-height:88px;max-height:24vh;overflow:auto;overflow-wrap:anywhere}
#title{font-size:16px}
#detail{color:#45626e;margin-top:4px;font-size:13px}
#status{padding:8px 15px;border-top:1px solid #dfebed;justify-content:space-between;font-size:12px;color:var(--sub)}
#reset{background:#e6f4f1;color:#056c66}
@media(max-width:850px){main{grid-template-columns:245px 1fr;gap:6px;padding:6px}.stats{gap:12px}.stats b{font-size:16px}.bar{gap:6px;padding:8px}.seg button{padding:5px 8px}header{padding:10px;gap:8px}}
@media(max-width:680px){body{height:auto}main{display:flex;flex-direction:column}article{order:-1;height:67dvh;min-height:490px}aside{height:420px}header{flex-wrap:wrap}.stats{width:100%;justify-content:space-around}.logo{display:none}#info{min-height:78px}.legend{gap:6px}.bar{justify-content:flex-start}}
</style></head>
<body>
<header><div class="logo"><svg width="26" height="26" viewBox="0 0 26 26" fill="none" stroke="#65e0c8" stroke-width="2"><path d="M2 4h9l10 10h4M2 12h7l10 10h6M2 20h5l4 4"/><circle cx="21" cy="4" r="2"/></svg></div>
<div><h1>Claw5 · 预布线规划</h1><small>粗网格预测，尚未生成铜线。连通性和间距以布线后检查为准。</small></div>
<div class="stats" id="stats"></div></header>
<main><aside><div class="filters">
<nav id="tabs" aria-label="对象"></nav>
<select id="module" aria-label="按模块筛选"></select>
<input type="search" id="query" placeholder="搜索网络、模块、线束" aria-label="筛选条目">
<small id="count"></small></div>
<div id="rows"></div></aside>
<article><div class="bar"><div class="seg" id="mode" aria-label="图层内容"></div>
<div class="row"><div class="seg" id="layers" aria-label="铜层"></div>
<button id="reset">重置</button></div></div>
<div id="map"><canvas id="board" tabindex="0" aria-label="预布线规划图。滚轮缩放，拖动平移，双击复位"></canvas>
<div id="tip" hidden></div><div class="zoom">
<button id="plus" aria-label="放大">+</button><button id="minus" aria-label="缩小">−</button><button id="fit" title="全板" aria-label="适应全板">⊡</button></div>
<div class="legend" id="legend"></div></div>
<div id="info"><strong id="title"></strong><div id="detail"></div></div>
<div id="status" class="row"><span id="scale"></span><span>滚轮缩放 · 拖动平移 · 选择条目聚焦</span></div>
</article></main>
<script type="application/json" id="payload">__PAYLOAD__</script>
<script>
"use strict";
const $=id=>document.getElementById(id);
const {plan:P,pads,outline}=JSON.parse($("payload").textContent);
const {frame:F,capacity:cap,demand:dem,nets,bundles}=P,step=P.pitch/10,[ox,oy]=F.origin;
const canvas=$("board"),ctx=canvas.getContext("2d"),byId=new Map(nets.map(n=>[n.id,n]));
const colors=["#51dacc","#6caefa"], side=["F.Cu","B.Cu"], bounds=[ox,oy,ox+F.W/10,oy+F.H/10];
let tab=0,mode=P.banks?.length?3:0,layer=-1,pick=null,objects=[],shown=[],W,H,S,X,Y,base,dpr,drag,queued=false;
const point=([l,x,y])=>[ox+(x+.5)*step,oy+(y+.5)*step];
const valid=l=>layer<0||l===layer;
const name=n=>n.name||"未命名网络", moduleName=n=>n.module||"未分组";
const num=x=>String(Math.round(x*100)/100);
const mm=x=>num(x)+" mm";
function tag(parent,type,text,cls){
 const t=document.createElement(type);if(cls)t.className=cls;
 if(text!=null)t.textContent=String(text);parent.append(t);return t;
}
function buttons(id,labels,onClick){
 labels.forEach((s,i)=>tag($(id),"button",s).onclick=()=>onClick(i));
}
function active(id,i){Array.from($(id).children).forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j)))}
const groups=new Map(),hot=[],cells=[];
for(const n of nets){const m=moduleName(n);if(!groups.has(m))groups.set(m,[]);groups.get(m).push(n)}
cap.forEach((plane,l)=>plane.forEach((row,y)=>row.forEach((c,x)=>{
 const d=dem[l][y][x];if(!d&&!c)return;
 const h={l,x,y,c,d,excess:d-c};
 cells.push(h);if(d>c)hot.push(h)
})));
hot.sort((a,b)=>b.excess-a.excess||b.d-a.d);
const maxCap=cells.reduce((m,h)=>Math.max(m,h.c),1);
for(const [n,label] of [[groups.size,"模块"],[nets.length,"网络"],[bundles.length,"线束"],[hot.length,"超载格"]]){
 const s=tag($("stats"),"div");tag(s,"b",n);tag(s,"small",label)
}
const options=[...groups.keys()];
tag($("module"),"option","全部模块 · 按首次调度排序").value="";
options.forEach((m,i)=>{const ns=groups.get(m);tag($("module"),"option","#"+ns[0].rank+"  "+m+"  ·  "+ns.length+" 网").value=String(i)});
const members=b=>b.nets.map(id=>byId.get(id)).filter(Boolean);
const tracks=n=>n.tracks||[];
function anchors(n){
 const ids=new Set((n.links||[]).flat());return [...ids].map(i=>pads[i]).filter(Boolean)
}
function list(){
 active("tabs",tab);active("mode",mode);active("layers",layer+1);
 const q=$("query").value.trim().toLowerCase(),m=options[$("module").value];
 $("module").disabled=tab===2;$("query").disabled=tab===2;
 const match=n=>!m||moduleName(n)===m;
 const check=s=>s.toLowerCase().includes(q);
 const data=tab===0?nets.filter(n=>match(n)&&check([name(n),moduleName(n),n.family,n.kind,n.bundle].join(" "))):
 tab===1?bundles.filter(b=>members(b).some(match)&&check([b.id,...members(b).map(n=>name(n)+" "+moduleName(n))].join(" "))):
 hot.filter(h=>valid(h.l));
 const rows=$("rows");rows.replaceChildren();rows.scrollTop=0;
 const limit=tab===2?200:data.length;
 objects=data.slice(0,limit);
 $("count").textContent=[data.length+" 条网络 · 按调度顺序 · 右侧为优先分",data.length+" 组线束 · 按规划顺序",data.length+" 个超载格 · 需求 / 容量"+(data.length>limit?" · 前 200 格":"")][tab];
 if(!data.length)tag(rows,"div",tab===2?"当前层没有预测超载格":"没有匹配条目","sub bar");
 objects.forEach((v,i)=>{
  const b=tag(rows,"button",null,"entry"+(tab===2?" hot":""));
  const t=tab===0?["#"+v.rank,name(v),num(v.score),[moduleName(v),v.family,v.kind].filter(Boolean).join(" · ")]:
  tab===1?[i+1,v.id,v.nets.length+" 网","中心距 "+mm(v.spacing)+" · "+v.path.length+" 个格点"]:
  [i+1,side[v.l]+"  格 "+v.x+", "+v.y,num(v.d)+" / "+num(v.c),"预计超出 "+num(v.excess)+" 条"];
  b.title=t.join("  ");tag(b,"span",t[0],"num");tag(b,"strong",t[1]);tag(b,"b",t[2]);tag(b,"small",t[3]);
  b.onclick=()=>select(v)
 });
 select(null)
}
function select(v){
 pick=v;$("tip").hidden=true;
 Array.from($("rows").children).forEach((b,j)=>b.classList.toggle("active",v!=null&&objects[j]===v));
 shown=v?[v]:mode===3?objects:objects.slice(0,tab===0?14:8);
 let title,desc,pts=[];
 if(!v){
  title=tab===2?"预计需求超过容量的区域":"全板调度预览";
  desc=tab===2?"选择列表中的格点查看局部通道。每层单独统计，叠层图显示较高负荷。":
    "显示当前列表前 "+shown.length+(tab?" 组线束":" 条网络")+"。选择条目查看完整路径与调度信息。";
 }else if(tab===0){
  const pins=anchors(v);
  title="#"+v.rank+"  "+name(v)+"  ·  "+moduleName(v);
  desc=[v.family,v.kind,"优先分 "+num(v.score),"关键度 "+Math.round(100*v.critical)+"%",
     v.bundle&&("线束 "+v.bundle+(v.lane>=0?" · 通道 "+(v.lane+1):"")),
     "端点 "+pins.length,pins.slice(0,10).map(p=>[p.ref,p.pin].filter(Boolean).join(".")).join("  ")+(pins.length>10?" …":"")].filter(Boolean).join("  /  ");
  pts=tracks(v).flat().map(point).concat(pins.map(p=>p.xy));
 }else if(tab===1){
  title="线束 "+v.id+" · "+v.nets.length+" 网 · 中心距 "+mm(v.spacing);
  desc=members(v).sort((a,b)=>a.lane-b.lane).map(n=>(n.lane>=0?n.lane+1+"  ":"")+name(n)).join("   /   ");
  pts=v.path.map(point)
 }else{
  const at=[v.l,v.x,v.y];pts=[point(at)];
  const visitors=nets.filter(n=>tracks(n).some(t=>t.some(([l,x,y])=>l===v.l&&x===v.x&&y===v.y)));
  title=side[v.l]+"  ·  预计 "+num(v.d)+" 条 / 可用 "+num(v.c)+" 条";
  desc="格中心 "+pts[0].map(mm).join(", ")+"  ·  超出 "+num(v.excess)+" 条"+
    (visitors.length?"  ·  经过该格点的网络 "+visitors.map(name).join("、"):"")
 }
 $("title").textContent=title;$("detail").textContent=desc;
 fit(pts)
}
function fit(pts=[]){
 let [a,b,u,v]=bounds;
 base=Math.max(.001,Math.min((W-50)/(u-a),(H-50)/(v-b)));
 S=base;
 if(pts.length){
  a=b=Infinity;u=v=-Infinity;
  for(const [x,y] of pts){a=Math.min(a,x);u=Math.max(u,x);b=Math.min(b,y);v=Math.max(v,y)}
  S=Math.max(base,Math.min(24*base,(W-80)/Math.max(8*step,u-a+3*step),(H-80)/Math.max(8*step,v-b+3*step)))
 }
 X=W/2-S*(a+u)/2;Y=H/2-S*(b+v)/2;request()
}
function zoom(k,x=W/2,y=H/2){
 const next=Math.min(base*40,Math.max(base,S*k));
 X=x-(x-X)*next/S;Y=y-(y-Y)*next/S;S=next;request()
}
function resize(){
 const rect=canvas.getBoundingClientRect();W=rect.width;H=rect.height;
 dpr=Math.min(window.devicePixelRatio||1,2);
 canvas.width=Math.round(W*dpr);canvas.height=Math.round(H*dpr);fit()
}
function request(){if(!queued){queued=true;requestAnimationFrame(draw)}}
function polygon(polys,fill,edge){
 for(const poly of polys){
  ctx.beginPath();
  for(const ring of poly){
   ring.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath()
  }
  if(fill){ctx.fillStyle=fill;ctx.fill("evenodd")}
  if(edge){ctx.strokeStyle=edge;ctx.lineWidth=1.1/S;ctx.stroke()}
 }
}
function disc(x,y,r,color){
 ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill()
}
function drawPath(path,bundle){
 let last;
 ctx.lineCap="round";ctx.lineJoin="round";
 for(const p of path){
  const [x,y]=point(p);
  if(last){
   if(last[0]!==p[0]){
    if(valid(last[0])||valid(p[0]))disc(x,y,3/S,"#ffbf59")
   }else if(valid(p[0])){
    const [a,b]=point(last);
    ctx.strokeStyle=bundle?"#c4adff":colors[p[0]];
    ctx.lineWidth=(bundle?5:pick?3:2)/S;
    ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(x,y);ctx.stroke()
   }
  }else if(valid(p[0]))disc(x,y,2/S,bundle?"#c4adff":colors[p[0]]);
  last=p
 }
}
const heat=["#23536d","#248b8c","#e9aa4d","#ed6250"];
function tone(h){
 if(mode===2)return h.c>0?Math.min(3,Math.ceil(4*h.c/maxCap)-1):-1;
 return !h.d?-1:h.d>h.c?3:h.d>=.8*h.c?2:h.d>=.5*h.c?1:0
}
function draw(){
 queued=false;
 ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,W,H);
 ctx.setTransform(dpr*S,0,0,dpr*S,dpr*X,dpr*Y);
 polygon(outline,"#132c3b","#7896a4");
 const left=-X/S,top=-Y/S,right=(W-X)/S,bottom=(H-Y)/S;
 const visible=(x,y,r)=>x+r>=left&&y+r>=top&&x-r<=right&&y-r<=bottom;
 if(mode===1||mode===2){
  const values=new Map();
  for(const h of cells){
   if(!valid(h.l))continue;
   const [x,y]=point([h.l,h.x,h.y]);if(!visible(x,y,step))continue;
   const i=tone(h),key=h.y*F.W+h.x;
   if(i<0||i<=(values.get(key)??-1))continue;
   values.set(key,i);
   ctx.fillStyle=mode===1?heat[i]:["#21455e","#245f76","#228a94","#4abbaa"][i];
   ctx.fillRect(x-step/2,y-step/2,step,step)
  }
 }
 const focused=pick&&tab!==2?new Set((tab?[...members(pick)]:[pick]).flatMap(anchors)):new Set();
 const labels=[];
 for(const p of pads){
  if(layer>=0&&!(p.layers||[0,1]).includes(layer))continue;
  const [x,y]=p.xy;if(!visible(x,y,6))continue;
  const selected=focused.has(p);
  const fill=selected?"#ffe197":mode?"#b9d1dd66":"#77909d88";
  if(p.shapes?.length)polygon(p.shapes,fill,null);else disc(x,y,.2,fill);
  if(selected){disc(x,y,3.6/S,"#ffe197");labels.push(p)}
 }
 if(mode===3){
  const ids=new Set(shown.flatMap(v=>tab===1?v.nets:[v.id]));
  ctx.lineCap="round";ctx.lineJoin="round";
  for(const {layer:l,lanes} of P.banks){
   if(!valid(l))continue;
   for(const {net,path} of lanes){
    if(!ids.has(net))continue;
    ctx.beginPath();ctx.strokeStyle=colors[l];
    ctx.lineWidth=Math.max(2/S,F.net_widths?.[F.names[net]]??F.width);
    path.forEach(([x,y],i)=>i?ctx.lineTo(ox+x/10,oy+y/10):ctx.moveTo(ox+x/10,oy+y/10));
    ctx.stroke();
    for(const [x,y] of path.slice(1,-1))disc(ox+x/10,oy+y/10,2.6/S,"#ffe197")
   }
  }
 }else if(tab!==2&&(!mode||pick)){
  ctx.globalAlpha=pick?1:.72;
  for(const v of shown){
   if(tab===1)drawPath(v.path,true);
   else for(const path of tracks(v))drawPath(path,false)
  }
  ctx.globalAlpha=1;
 }
 if(pick&&tab===2){
  const [x,y]=point([pick.l,pick.x,pick.y]);
  ctx.strokeStyle="#fff";ctx.lineWidth=2/S;ctx.strokeRect(x-step/2,y-step/2,step,step)
 }
 ctx.setTransform(dpr,0,0,dpr,0,0);
 const boxes=[];
 ctx.font='12px "Segoe UI",sans-serif';
 for(const p of labels){
  const text=[p.ref,p.pin].filter(Boolean).join(".");if(!text)continue;
  const x=X+p.xy[0]*S+6,y=Y+p.xy[1]*S-5,w=ctx.measureText(text).width+8;
  if(boxes.some(([a,b,u])=>x<a+u&&a<x+w&&Math.abs(y-b)<19))continue;
  boxes.push([x,y,w]);ctx.fillStyle="#0a1726e8";ctx.fillRect(x,y-13,w,17);
  ctx.fillStyle="#ffe5aa";ctx.fillText(text,x+4,y)
 }
 const leg=$("legend");leg.replaceChildren();
 const items=mode===3?[...colors.map((c,i)=>[c,side[i]]),["#ffe197","预设转折 · 非铜线"]]:mode===1?heat.map((c,i)=>[c,["低于 50%","50–80%","80–100%","超载"][i]]):
 mode===2?[["#21455e","低容量"],["#4abbaa","最高 "+num(maxCap)+" 条"]]:
 [...(tab===1?[["#c4adff","线束中心"]]:colors.map((c,i)=>[c,side[i]]).filter((_,i)=>valid(i))),["#ffbf59","预计换层"]];
 for(const [c,label] of items){const s=tag(leg,"span");tag(s,"i").style.background=c;tag(s,"span",label)}
 $("scale").textContent="规划格 "+mm(step)+"  ·  "+Math.round(100*S/base)+"%  ·  "+num(S)+" px/mm"
}
function hover(e){
 const x=(e.offsetX-X)/S,y=(e.offsetY-Y)/S,i=Math.floor((x-ox)/step),j=Math.floor((y-oy)/step);
 const lines=[];let nearest=null,dist=Math.max(6/S,.35);
 for(const p of pads){
  if(layer>=0&&!(p.layers||[0,1]).includes(layer))continue;
  const d=Math.hypot(p.xy[0]-x,p.xy[1]-y);
  if(d<dist){dist=d;nearest=p}
 }
 if(nearest)lines.push([nearest.ref,nearest.pin,nearest.net,nearest.value].filter(Boolean).join(" · "));
 for(const l of [0,1])if(valid(l)&&cap[l]?.[j]?.[i]!=null)
  lines.push(side[l]+"  预测需求 "+num(dem[l][j][i])+" / 容量 "+num(cap[l][j][i]));
 const tip=$("tip");tip.hidden=!lines.length;if(tip.hidden)return;
 tip.textContent=lines.join("\n");
 tip.style.left=Math.max(0,Math.min(W-tip.offsetWidth-6,e.offsetX+15))+"px";
 tip.style.top=Math.max(0,Math.min(H-tip.offsetHeight-6,e.offsetY+15))+"px"
}
canvas.onwheel=e=>{e.preventDefault();zoom(Math.exp(-e.deltaY*.0014),e.offsetX,e.offsetY)};
canvas.onpointerdown=e=>{drag=[e.clientX-X,e.clientY-Y];canvas.setPointerCapture(e.pointerId);$("tip").hidden=true};
canvas.onpointermove=e=>{if(drag){X=e.clientX-drag[0];Y=e.clientY-drag[1];request()}else hover(e)};
canvas.onpointerleave=()=>$("tip").hidden=true;
canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=()=>{drag=null};
canvas.ondblclick=()=>fit();
$("plus").onclick=()=>zoom(1.4);$("minus").onclick=()=>zoom(1/1.4);$("fit").onclick=()=>fit();
function clear(){tab=mode=0;layer=-1;$("module").value=$("query").value="";list()}
$("reset").onclick=clear;
canvas.onkeydown=e=>{if(e.key==="Escape")clear();if(e.key==="+")zoom(1.4);if(e.key==="-")zoom(.7)};
buttons("tabs",["网络","线束","热点"],i=>{tab=i;mode=i===2?1:0;$("query").value="";list()});
buttons("mode",["规划路径","预测负荷","可用容量",...(P.banks?.length?["成组出线"]:[])],i=>{
 mode=i;if(tab===2&&(!i||i===3)){tab=0;list();return}
 active("mode",i);select(pick)
});
buttons("layers",["双层","F.Cu","B.Cu"],i=>{
 layer=i-1;if(tab===2)list();else{active("layers",i);request()}
});
$("query").oninput=$("module").onchange=list;
resize();list();new ResizeObserver(resize).observe(canvas);
</script></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="Route planner JSON")
    parser.add_argument("data", type=Path, help="Fixed-layout input JSON")
    parser.add_argument("out", type=Path, help="New standalone HTML output")
    args = parser.parse_args()
    html = render(*(json.loads(p.read_text(encoding="utf-8-sig")) for p in (args.plan, args.data)))
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(html)


if __name__ == "__main__":
    main()
