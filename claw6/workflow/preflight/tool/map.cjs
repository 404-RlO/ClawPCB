'use strict';
const fs=require('fs'),envelope=require('./envelope.cjs');
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
function svg(t,p,g){
 const [w,h,r]=t.size_mil,colors=['#48c5ae','#7faaf2','#e7ae68','#e39cca','#c8bdf9'];
 let s='<svg xmlns="http://www.w3.org/2000/svg" viewBox="-18 -18 '+(w+36)+' '+(h+36)+'" width="1200" height="'+Math.round(1200*(h+36)/(w+36))+'" style="max-width:100%;height:auto;background:#0c2030;font:28px Segoe UI,sans-serif">';
 const rect=([x,y,X,Y],c,o=.15,extra='')=>'<rect x="'+x+'" y="'+y+'" width="'+(X-x)+'" height="'+(Y-y)+'" stroke="'+c+'" stroke-width="2" fill="'+c+'" fill-opacity="'+o+'" '+extra+'/>';
 const label=(x,y,msg,c='#f5f6fa',size=25)=>'<text x="'+x+'" y="'+y+'" text-anchor="middle" fill="'+c+'" style="font-size:'+size+'px;stroke:#0c2030;stroke-width:6;paint-order:stroke">'+esc(msg)+'</text>';
 const profile=JSON.parse(fs.readFileSync('input/profile.json','utf8'));
 s+='<path d="'+profile.flat().map(r=>'M'+r.join('L')+'Z').join(' ')+'" stroke="#a8c3cc" stroke-width="2" fill-rule="evenodd" fill="#a8c3cc" fill-opacity=".03"/>';
 for(let x=100;x<w;x+=100)s+='<path d="M'+x+' 0V'+h+'" stroke="#253f51"/>';
 for(let y=100;y<h;y+=100)s+='<path d="M0 '+y+'H'+w+'" stroke="#253f51"/>';
 for(const [i,[role,v]]of Object.entries(p.roles).entries()){
   const c=colors[i%colors.length];
   for(const b of v.boxes)s+=rect(b,c)+label((b[0]+b[2])/2,(b[1]+b[3])/2+10,role,c,35);
 }
 for(const [n,l,b,_,note]of p.corridors)s+='<g><title>'+esc([n,'L'+l,note].join(' '))+'</title>'+rect(b,'#ffdf91',.1,'stroke-dasharray="9 7"')+'</g>';
 for(const [ref,[x,y]]of Object.entries(p.anchor)){
   const [a,b]=envelope(t.parts[ref]);s+=rect([x-a,y-b,x+a,y+b],'#b0bdca',.21)+label(x,y+9,ref);
 }
 for(const [id,q]of Object.entries(g.pads))if(q.at){
   const [x,y]=q.at;s+='<circle cx="'+x+'" cy="'+y+'" r="10" fill="#f2d49e"><title>'+esc(id+' '+q.net+' → '+q.owner)+'</title></circle>';
 }
 for(const [i,[n,a,b,l,x,y]]of p.ports.entries())s+='<circle cx="'+x+'" cy="'+y+'" r="15" fill="#fff5a7"/>'+label(x,y-26,(i+1)+' · '+n+' L'+l,'#fff5a7',22);
 return s+'</svg>';
}
function output(t,p,g){
 const plan=svg(t,p,g);
 const lines=['# '+t.name+' · 主 Agent 规划',p.purpose,p.strategy,'![派单前规划](plan.svg)','区域颜色区分负责人，灰框为固定和主件包络，虚框为预留走线区，圆点为焊盘和跨区接口。单位为 mil。','## 电路路径',...p.flows.map(f=>'**'+f.name+'**　'+f.path.join(' → ')+'。回流检查 '+f.return.join('、')+'。'+f.rule),'## 分层与分工',...p.stack,...Object.entries(p.roles).map(([k,v])=>'**'+k+'**　'+v.refs.join('、')+'。'+v.task),'## 接口核对','| 编号 | 网络 | 双方 | 层 | x / y | 最小线宽 |\n|---|---|---|---|---|---|\n'+p.ports.map(([n,a,b,l,x,y,d],i)=>'| '+(i+1)+' | '+n+' | '+a+' ↔ '+b+' | '+l+' | '+x+' / '+y+' | '+d+' |').join('\n'),'## 网络依据',...Object.entries(p.nets).map(([k,v])=>'**'+k+'**　'+v.join('，')),'## 仍需核对',...p.risks];
 fs.writeFileSync('plan.svg',plan);fs.writeFileSync('plan.md',lines.join('\n\n')+'\n');
}
module.exports={output,svg};
