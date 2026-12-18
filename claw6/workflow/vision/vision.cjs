'use strict';
// Read-only input: KiCad SVG exports and local PNGs. No design operations.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto')
let sharp
try { sharp=require('sharp') } catch { sharp=require(path.join(require('os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp')) }
const read=f=>JSON.parse(fs.readFileSync(f,'utf8').replace(/^\uFEFF/,''))
const sha=data=>crypto.createHash('sha256').update(data).digest('hex')
const need=(t,m)=>{if(!t)throw Error(m)}
const valid=t=>/^[a-zA-Z0-9_-]+$/.test(t)
const rect=(b)=>Array.isArray(b)&&b.length===4&&b.every(Number.isFinite)&&b[0]<b[2]&&b[1]<b[3]
const inside=(r,x,y)=>r[0]<=x&&x<r[2]&&r[1]<=y&&y<r[3]
const expand=([l,t,r,b],pad,w,h)=>[Math.max(0,l-pad),Math.max(0,t-pad),Math.min(w,r+pad),Math.min(h,b+pad)]
const union=(a,b)=>[Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[2],b[2]),Math.max(a[3],b[3])]
const area=r=>(r[2]-r[0])*(r[3]-r[1])
function merge(rects){
 const out=[]
 for(let r of rects){
  for(let i=0;i<out.length;){
   const u=union(out[i],r)
   if(area(u)<=1.10*(area(out[i])+area(r))){
    r=u;out.splice(i,1);i=0
   }else i++
  }
  out.push(r)
 }
 return out
}
// Compare both old and new pixels including removed features and changed pours.
// Group occupied 1 mm tiles, then bound each component by actual changed pixels.
function diff(a,b,w,h,limits,ppm){
 const step=Math.max(1,Math.round(ppm)),cols=Math.ceil(w/step)+2,tiles=new Map()
 let outside=0,changed=0
 for(let y=0,i=0;y<h;y++)for(let x=0;x<w;x++,i+=3){
  if(a[i]===b[i]&&a[i+1]===b[i+1]&&a[i+2]===b[i+2])continue
  if(!limits.some(r=>inside(r,x,y))){outside++;continue}
  changed++
  const id=Math.floor(y/step)*cols+Math.floor(x/step),r=tiles.get(id)
  if(!r)tiles.set(id,[x,y,x+1,y+1])
  else{r[0]=Math.min(r[0],x);r[1]=Math.min(r[1],y);r[2]=Math.max(r[2],x+1);r[3]=y+1}
 }
 const regions=[]
 while(tiles.size){
  const [start,r]=tiles.entries().next().value
  const q=[start];tiles.delete(start);let region=r
  while(q.length){
   const id=q.pop()
   for(const dy of [-cols,0,cols])for(const dx of [-1,0,1]){
    const k=id+dy+dx
    if(tiles.has(k)){region=union(region,tiles.get(k));tiles.delete(k);q.push(k)}
   }
  }
  regions.push(expand(region,Math.ceil(ppm*1.6),w,h))
 }
 return {windows:merge(regions),outside,changed}
}
function physical(b,w,h){
 const [x,y,X,Y]=b,sx=w/(X-x),sy=h/(Y-y)
 return {
  pix(r){
   need(rect(r),'invalid mm box [xmin,ymin,xmax,ymax]')
   const p=expand([Math.floor((r[0]-x)*sx),Math.floor((r[1]-y)*sy),Math.ceil((r[2]-x)*sx),Math.ceil((r[3]-y)*sy)],Math.ceil(2*Math.max(sx,sy)),w,h)
   need(rect(p),'region misses board')
   return p
  },
  mm:r=>r.map((a,i)=>+(i%2?y+a/sy:x+a/sx).toFixed(2))
 }
}
async function raster(tag,face,w,h){
 const f=tag+'/'+face+'.svg'
 let s=fs.readFileSync(f,'utf8')
 const match=s.match(/width="[\d.]+mm"\s+height="[\d.]+mm"\s+viewBox="([^"]+)"/)
 need(match,'KiCad board SVG with mm dimensions required')
 const [,,u,v]=match[1].split(/\s+/).map(Number)
 need(Math.abs((u/v)/(w/h)-1)<0.05,'inconsistent SVG and board aspect ratio')
 s=s.replace(match[0],'width="'+w+'" height="'+h+'" preserveAspectRatio="none" viewBox="'+match[1]+'"')
 const folder=path.join('.vision','raster')
 fs.mkdirSync(folder,{recursive:true})
 const file=path.join(folder,sha(s.replace(/<title>.*?<\/title>/,'')+sharp.versions.vips)+'.rgb')
 if(fs.existsSync(file)){
  const saved=fs.readFileSync(file)
  if(saved.length===w*h*3)return saved
 }
 const {data,info}=await sharp(Buffer.from(s)).flatten({background:'#fff'}).removeAlpha().toColourspace('srgb').raw().toBuffer({resolveWithObject:true})
 need(info.width===w&&info.height===h&&info.channels===3,'bad raster alignment')
 const tmp=file+'.'+process.pid+'.tmp'
 fs.writeFileSync(tmp,data)
 try{fs.renameSync(tmp,file)}catch(e){fs.unlinkSync(tmp);if(!fs.existsSync(file))throw e}
 return data
}
async function main([actor,tag,...args]){
 need(/^(lead|a|b|c|d)$/.test(actor)&&tag,'actor and tag required')
 const baseDir=path.join('.vision',actor)
 fs.mkdirSync(baseDir,{recursive:true})
 const event=x=>fs.appendFileSync(path.join(baseDir,'events.jsonl'),JSON.stringify({at:new Date(),...x})+'\n')
 if(tag==='ack'){
  for(const id of args){
   need(/^[a-f0-9]{64}$/.test(id)&&fs.existsSync(path.join(baseDir,id+'.png')),'invalid receipt')
   fs.writeFileSync(path.join(baseDir,id+'.seen'),'1');event({ack:id})
  }
  return
 }
 const local=actor!=='lead',show=[],items=[],audit=[],pending=new Set()
 let compact=false,base,boxes=[],reason='',again='',side='FB',png=''
 for(let i=0;i<args.length;i+=2){
  const arg=args[i],v=args[i+1];need(v,'missing value '+arg)
  if(arg==='--base')base=v
  else if(arg==='--box')boxes.push(v.split(',').map(Number))
  else if(arg==='--full')reason=v
  else if(arg==='--again')again=v
  else if(arg==='--side')side=v
  else if(arg==='--png')png=v
  else throw Error('unknown option '+arg)
 }
 need(valid(tag)&&(!base||valid(base))&&/^(F|B|FB)$/.test(side),'invalid tag, base or side')
 const cand=tag.startsWith('view_'),round=/^R\d+$/.test(tag)
 const selected=fs.existsSync('selected.json')&&read('selected.json').winner
 let reviewer=false
 if(local&&cand){
  if(!selected){
   const shortlist=read('shortlist.json')
   need(actor==='a'&&Array.isArray(shortlist)&&new Set(shortlist).size===2&&shortlist.length===2&&shortlist.includes(tag.slice(5)),'only reviewer a may inspect two shortlisted candidates')
   const lock=path.join(baseDir,'shortlist.json')
   if(fs.existsSync(lock))need(JSON.stringify(read(lock))===JSON.stringify(shortlist),'shortlist changed')
   else fs.writeFileSync(lock,JSON.stringify(shortlist),{flag:'wx'})
   reviewer=true
  }else need(tag==='view_'+selected,'only selected layout for module work')
 }
 const stage=tag.match(/^([a-zA-Z_]+)([0-9]+)$/)
 if(stage&&!cand&&!round&&!base&&!reason&&!png&&Number(stage[2])>0){
  const previous=stage[1]+(Number(stage[2])-1)
  if(fs.existsSync(path.join(previous,'receipt.json')))base=previous
 }
 if(!reason&&!base&&round&&Number(tag.slice(1))>0)base='R'+(Number(tag.slice(1))-1)
 if(base==='none')base=undefined
 need(!(reason&&(boxes.length||base)),'use --full separately')
 need(!base||base!==tag,'cannot compare a tag to itself')
 if(local&&!reason&&!reviewer&&!png&&!boxes.length){
  const b=read('regions.json')[actor]
  need(b,'assign region before module views')
  boxes=rect(b)?[b]:b
  need(Array.isArray(boxes)&&boxes.length,'empty region')
 }
 async function offer(img,face,box){
  const {data,info}=await img.ensureAlpha().toColourspace('srgb').raw().toBuffer({resolveWithObject:true})
  const id=sha(Buffer.concat([Buffer.from(info.width+'x'+info.height+':'),data]))
  const file=path.join(baseDir,id+'.png')
  const skip=pending.has(id)||(!again&&fs.existsSync(path.join(baseDir,id+'.seen')))
  items.push({id,face,box,size:[info.width,info.height],skip})
  if(skip)return
  pending.add(id)
  await sharp(data,{raw:{width:info.width,height:info.height,channels:4}}).png().toFile(file)
  show.push({id,face,box,path:path.resolve(file)})
 }
 if(png){
  need(['sch','3d'].includes(tag)&&!base&&!boxes.length&&/\.png$/i.test(png),'use sch/3d --png file.png')
  const rel=path.relative(fs.realpathSync('.'),fs.realpathSync(png))
  need(!rel.startsWith('..')&&!path.isAbsolute(rel),'PNG must be local')
  await offer(sharp(png),'image',null)
 }else{
  const b=read('input/task.json').board_edges_bbox_mm
  need(rect(b),'invalid board bounding box')
  compact=(!local||reviewer)&&(cand||tag==='empty')&&!reason&&!base
  const dx=b[2]-b[0],dy=b[3]-b[1],scale=Math.min(36,(compact?640:4096)/Math.max(dx,dy))
  const w=Math.max(1,Math.round(dx*scale)),h=Math.max(1,Math.round(dy*scale)),map=physical(b,w,h)
  const limits=boxes.length?merge(boxes.map(map.pix)):[[0,0,w,h]]
  for(const face of side){
   const data=await raster(tag,face,w,h)
   const d=base?diff(data,await raster(base,face,w,h),w,h,limits,scale):{windows:limits}
   audit.push({face,changed:d.changed,outside:d.outside,windows:d.windows.length})
   for(const r of d.windows){
    const [left,top,x,y]=r
    await offer(sharp(data,{raw:{width:w,height:h,channels:3}}).extract({left,top,width:x-left,height:y-top}),face,map.mm(r))
   }
  }
 }
 const mode=png?'png':reason?'full':base?'diff':boxes.length?'region':compact?'preview':'board'
 event({tag,base,mode,reason,again,boxes,png,side,items,audit})
 console.log(JSON.stringify({tag,base,mode,show,reused:items.length-show.length,outside:audit.filter(r=>r.outside).map(r=>r.face)}))
}
if(require.main===module)main(process.argv.slice(2)).catch(e=>{console.error(e.message);process.exitCode=1})
module.exports={diff,physical,main}
