// All geometry displayed below is read from a saved, hash-matched version.
const fs=require('fs'),{hash,parts:lib}=require('./read.cjs');
const rev=process.env.REVIEW||'review';
const names={power:'主电源',usb:'USB 差分',relay:'继电器',spi:'SPI',sensor:'电容传感',camera:'摄像头供电',core:'主控',clock:'双晶振',data:'摄像头低四位',video:'摄像头信号',control:'传感控制',io:'继电器控制',lcd:'显示',bus:'供电干线',serial:'串口',ground:'接地修补',fixed:'固定件',i2c:'I²C 分支',sync:'行场同步',fast:'数据与像素时钟',stitch:'回流补孔'};
const enc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const num=x=>+x.toFixed(4),mm=x=>num(x*.0254),xy=p=>[mm(p.x+393.7008),mm(p.y-393.7008)];
const fixed=Object.fromEntries(Object.entries(lib).map(([ref,{id}])=>[id,ref]));
function plane(raw){
 const src=raw.split(/\r?\n/).filter(l=>l.startsWith('{"type":"POUR')).map(l=>l.replace(/\|$/,'').split('||').map(p=>JSON.parse(p)));
 const layers=Object.fromEntries(src.filter(([h])=>h.type=='POUR').map(([h,p])=>[h.id,p.layerId]));
 const x=v=>num(v*.254+10),y=v=>num(70-v*.254);
 function contour(p){
  let a=p[0],b=p[1],d='M'+x(a)+' '+y(b);
  for(let i=2;i<p.length;){
   if(p[i]=='L'){i++;continue}
   if(p[i]=='ARC'){
    let t=p[i+1],u=p[i+2],v=p[i+3],r=num(Math.hypot(u-a,v-b)*.127/Math.abs(Math.sin(t*Math.PI/360)));
    d+='A'+r+' '+r+' 0 '+(+ (Math.abs(t)>180))+' '+(+(t<0))+' '+x(u)+' '+y(v);a=u;b=v;i+=4;
   }else{a=p[i];b=p[i+1];d+='L'+x(a)+' '+y(b);i+=2}
  }return d+'Z'
 }
 return src.filter(([h])=>h.type=='POURED').map(([h,p])=>{
 let l=layers[JSON.parse(h.id)[1]];
 return '<g class="plane p'+l+'" fill="'+(l==1?'#723c37':'#244f76')+'" fill-rule="evenodd">'+p.pourFill.map(f=>'<path d="'+f.path.map(contour).join('')+'"/>').join('')+'</g>'}).join('')
}
function render(base,receipt,check,label){
 const load=n=>JSON.parse(fs.readFileSync(base+'/'+n+'.json','utf8'));
 const r=load(receipt+'/reopen'),saved=load(receipt+'/save'),pre=load('preflight'),q=load('reopened-quality'),raw=fs.readFileSync(base+'/'+receipt+'/board/pcb/PCB.epcb2');
 const {pos,owner,parts,mods,obj,summary}=check;
 if(r.initial!==pre.sha256||r.after!==hash(raw)||r.before!==r.after||r.before!==saved.after||!saved.saved||saved.rebuilt!==2||q.board_sha256!==r.after)throw Error('board mismatch');
 if(Object.keys(mods).length!==Object.keys(pre.modules).length||Object.keys(mods).some(n=>hash(fs.readFileSync(base+'/modules/'+n+'.json'))!==pre.modules[n]?.sha256))throw Error('modules changed');
 for(let receipt of [r,saved]){
 for(let lines of [receipt.ratlines,receipt.second])if(lines.hasMore||lines.items.length!==lines.total||lines.total!==r.ratlines.total)throw Error('incomplete net data');
 if(receipt.drc.totalCount!==receipt.drc.violations.length)throw Error('incomplete DRC')}
 const pairs=r.drc.violations.filter(a=>a.obj1Type=='Device'&&a.obj2Type=='Device').map(a=>[fixed[a.obj1],fixed[a.obj2],a.minDistance,a.clearance]);
 const air=r.ratlines.items.map(a=>[a.net,xy(a.start),xy(a.end)]);
 const issues=r.drc.violations.reduce((o,v)=>(o[v.errorType]=(o[v.errorType]||0)+1,o),{});
 if(base=='.')fs.writeFileSync('gaps.json',JSON.stringify({board:r.after,DRC:issues,air,devicePairs:pairs},null,2));
 let g='<g class="version" id="v'+label+'">'+plane(raw.toString('utf8'));
 function line(a,b,color,w,ex=''){return '<line x1="'+num(a[0])+'" y1="'+num(60-a[1])+'" x2="'+num(b[0])+'" y2="'+num(60-b[1])+'" stroke="'+color+'" stroke-linecap="round" stroke-width="'+num(w)+'" '+ex+'/>'}
 for(let layer of [2,1,3,0])for(let o of obj){
 let {a,b,n,l,id,kind,w,h,r:rad}=o,pad=kind=='pad',ref=id.split('.')[0],m=pad?owner[ref]:id.split(/[#@]/)[0];
 if(layer!==(pad?0:l))continue;
 let color=pad?'#f0d396':l==3?'#efcc79':l==2?'#5aa2fc':'#fb886b';
 g+='<g data-m="'+m+'" data-n="'+enc(n)+'" data-l="'+layer+'" data-side="'+l+'"><title>'+enc((pad?id+'  ':'')+(n||'NC')+' · '+(names[m]||m))+'</title>';
 if(w)g+='<rect x="'+num(a[0]-w/2)+'" y="'+num(60-a[1]-h/2)+'" width="'+w+'" height="'+h+'" fill="'+color+'"/>';
 else g+=line(a,b,color,rad*2);
 if(l===3)g+=line(a,b,'#081c22',pad?rad*.88:.381);
 g+='</g>'}
 for(let [ref,[x,y,t]] of Object.entries(pos)){
 const a=parts[ref].silkApprox;
 if(a)g+='<rect data-m="'+owner[ref]+'" data-l="4" x="'+num(x+a[0])+'" y="'+num(60-y-a[3])+'" width="'+num(a[2]-a[0])+'" height="'+num(a[3]-a[1])+'" transform="rotate('+(-t)+' '+x+' '+num(60-y)+')" fill="none" stroke="#adcbc3" stroke-width=".055"/>';
 g+='<text data-l="4" data-m="'+owner[ref]+'" x="'+x+'" y="'+num(60-y+.2)+'" fill="#fff" font-size="'+(ref.startsWith('U')||ref.startsWith('K')?.95:.66)+'" font-weight="bold" text-anchor="middle" paint-order="stroke" stroke="#09232b" stroke-width=".19">'+ref+'</text>'}
 for(let [n,a,b] of air)g+='<g data-n="'+enc(n)+'" data-l="5"><title>'+enc(n)+'</title>'+line(a,b,'#07141f',.23)+line(a,b,'#f7ff79',.15,'stroke-dasharray=".53 .32"')+'</g>';
 for(let [a,b] of pairs)g+='<g data-l="6"><title>'+a+' / '+b+'</title>'+line(pos[a],pos[b],'#ff5178',.38)+'</g>';
 g+='</g>';
 if(g.includes('NaN')||g.includes('Infinity'))throw Error('invalid copper path');
 return {g,stats:{lines:air.length,drc:r.drc.totalCount,spacing:pairs.length,open:[...new Set(air.map(a=>a[0]))],...q.counts,net:pre.report}}
}
const cur=require('./check.cjs'),cwd=process.cwd();
let old;try{process.chdir('..');old=require('../check.cjs')}finally{process.chdir(cwd)}
const first=render('..','review',old,0),last=render('.',rev,cur,1);
const head='<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 102 62" width="1836" height="1116" style="width:100%;height:auto;background:#091320" font-family="Arial,sans-serif"><rect width="100" height="60" rx="3" fill="#103032" stroke="#618b85" stroke-width=".13"/>';
fs.writeFileSync('board.svg',head+'<style>.plane{display:none}</style>'+last.g+'</svg>');
const html=fs.readFileSync('viewer.html','utf8').replace('<!--BOARD-->',()=>head+first.g+last.g+'</svg>').replace('/*STATS*/null',()=>JSON.stringify([first.stats,last.stats])).replace('/*MODS*/null',()=>JSON.stringify(Object.fromEntries([...Object.keys(cur.mods),'fixed'].map(k=>[k,names[k]||k]))));
fs.writeFileSync('index.html',html);
console.log(last.stats.open,last.stats.drc,html.length)

