const {obj,owner,pos,issues,report}=require('./check.cjs'),{boxes,flags}=require('./space.cjs'),fs=require('fs'),cp=require('child_process');
const [name,...rest]=process.argv.slice(2),[x,y,X,Y]=rest.slice(0,4).map(Number),[layer='both',focus='']=rest.slice(4);
if(!/^[a-z0-9_-]+$/i.test(name)||!(X>x&&Y>y))throw Error('node panel.cjs tag xmin ymin xmax ymax [1|2|both] [net]');
let draw=[],refs=new Set(flags.flatMap(([a,b])=>[a,b])),scale=Math.min(1400/(X-x),940/(Y-y),90);
function put(t,c,x1,y1,x2,y2,w=0,s=''){if(Math.min(x1,x2)>X+1||Math.max(x1,x2)<x-1||Math.min(y1,y2)>Y+1||Math.max(y1,y2)<y-1)return;draw.push([t,c,(x1-x)*scale+32,(Y-y1)*scale+32,(x2-x)*scale+32,(Y-y2)*scale+32,w*scale,s])}
function text(s,u,v,c,size){put('text',c,u,v,u,v,size,s)}
const grid=scale>35?1:5;
for(let u=Math.ceil(x/grid)*grid;u<=X;u+=grid){put('line','223548',u,y,u,Y,.022);text(''+u,u,Y+.45*grid,'839bb1',12/scale)}
for(let v=Math.ceil(y/grid)*grid;v<=Y;v+=grid){put('line','223548',x,v,X,v,.022);text(''+v,x-.48*grid,v,'839bb1',12/scale)}
for(let l of [2,1,3,0])for(let p of obj){
 let {kind,n,a,b,w,r,box, id}=p;if((kind=='pad'?0:p.l)!=l)continue;
 if(layer=='1'&&l==2||layer=='2'&&l==1)continue;
 let c=focus&&n==focus?'bcff39':l==1?'ec7d5b':l==2?'509de6':l==3?'ffe0a2':layer=='2'&&p.l==1?'364459':'d1b882';
 if(w)put('rect',c,...box);else put('line',c,...a,...b,2*r);
 if(p.l==3)put('line','0b1624',...a,...b,kind=='via'?.381:r*.8);
 if(focus&&n==focus&&kind=='pad')text(id,(a[0]+b[0])/2,(a[1]+b[1])/2,'dcff7e',12/scale)
}
for(let [ref,box] of Object.entries(boxes)){
 let [u,v,U,V]=box,[a,b]=pos[ref];if(layer!='2')put('box',refs.has(ref)?'ff4c78':'4caa94',...box,refs.has(ref)?.055:.03);
 if(layer!='2'||scale<35)text(ref,a,b,'f5fbff',Math.max(11,Math.min(17,.59*scale))/scale)
}
for(let [a,b] of flags)if(layer!='2')put('dash','ff6191',...pos[a].slice(0,2),...pos[b].slice(0,2),.075);
for(let [net,a,b] of require('./before.json').air)if(!report[net]?.complete&&(!focus||focus===net))put('dash','f6fa57',...a,...b,.065);
fs.mkdirSync('panels',{recursive:true});
let f='panels/'+name;
fs.writeFileSync(f+'.json',JSON.stringify({width:Math.ceil((X-x)*scale+64),height:Math.ceil((Y-y)*scale+64),draw}));
cp.execFileSync('pwsh',['-NoProfile','-File','draw.ps1',f],{stdio:'inherit'});console.log(f+'.png',flags.length,'body risks',issues.length,'copper warnings')


