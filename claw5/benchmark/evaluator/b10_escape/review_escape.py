"""T245L, two U17 escapes and the same-layout human reference. Native receipts required."""
from run_escape import *
from PIL import Image,ImageDraw,ImageFont
import zipfile
from lq14_board import designators

def stats(parts,n):
 t,v=parts
 edges=[q for q in t if q[0]==n]
 runs=[z for m,l,z in merged_runs(traces([edges,[]]))]
 return dict(length=round(sum(tangent(q[2:4],q[4:6],q[-1])[2] for q in edges),4),
             vias=sum(m==n for m,*_ in v),max_x=max(max(z[2],z[4])for z in edges),
             max_diag=round(max(runs,default=0),4),long=sum(z>=3-1e-6 for z in runs))
def poses(data):
 r=designators(data)
 return {r[i]:[a[k]for k in ('x','y','angle','layerId')]for i,a in table(data,'COMPONENT')}
def examine(dest):
 s=load(dest/'selection.json')
 assert s['baseline']==sha(start) and s['template']==sha(template)
 summary={};boards={}
 for key,path,tag in [('T',prior,'T245L'),('S',dest,'S245L'),('F',dest,'F245L'),('H',home/'phase2','Reference')]:
  f=path/tag/'pcb/PCB.epcb2';data=read(f);parts=unpack(data)
  assert pinmap(data)==nets and poses(data)==poses(tdata) and len(poses(data))==125
  quality=analyze(f)
  boards[key]=dict(tracks=parts[0],vias=parts[1],pads=land)
  line={n:stats(parts,n)for n in sorted(edited|{C})}
  r=summary[key]=dict(sha=sha(f),control=group(parts,TARGET),module=group(parts,TARGET|SHARED),
      counts=quality['counts'],stairs=quality['stairs']['count'],hv=quality['direction']['hv_pct'],
      long=quality['direction']['long_count'],camera=group(parts,CAM),per_net=line,
      ctrl_long=sum(line[n]['long']for n in TARGET),match=quality['match_groups'])
  if key=='H':
   assert sha(f)==sha(ref)
   continue
  assert quality['geometry']=='PASS' and r['hv']>85
  assert quality['counts']==load(path/(tag+'-saved-quality.json'))['counts']
  assert r['match']==summary['T']['match'] and r['camera']==summary['T']['camera']
  r['verification']=verify(path,tag,f)
  meta=load(path/(tag+'-summary.json'))
  assert meta['checks']['reopen']['drc']['checkedAt']>meta['checks']['save']['drc']['checkedAt']
  for step in ('save','reopen'):
   a=load(path/(tag+'-'+step+'.json'))['value']
   assert all(not a['drc'][k] for k in ('violations','totalCount','failedItems'))
   assert all(not a[q]['hasMore'] and not a[q]['total'] and not a[q]['items']for q in ('ratlines','second'))
   assert len(json.loads(a['netlist'])['components'])==125
  r['format']=load(path/(tag+'-format.json'))['value']['summary']
  assert not r['format']['error']
  if key=='T':
   r['external']=external(parts)
   continue
  ch=s['selected'][tag];delta=plan(**ch['args'])
  check_parts(data,compose(delta))
  r['external']=actual(delta)
  assert r['external']==[ch['crossings'],ch['overlap']]
  assert r['control']['parallel_pct']>=68.41 and r['control']['span5']>=10.38
  assert line[L]['length']<summary['T']['per_net'][L]['length']
  assert meta['silk_cam']['overlap_drill']==4 and meta['silk_cam']['mask_area_mm2']==receipt['silk']['mask_area_mm2']
  assert all(n not in edited or w==(9 if n==vdd else 8)for n,l,x,y,u,v,w,a in parts[0])
  print(key,r['counts'],r['external'],r['format'],r['verification']['silk']['status'])
 assert summary['F']['ctrl_long']==0 and summary['F']['long']<summary['T']['long']
 return summary,boards

def chart(dest,m,b):
 S=2
 im=Image.new('RGB',(1800*S,960*S),'#091422');d=ImageDraw.Draw(im)
 @lru_cache(None)
 def font(size,bold):
  return ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd'if bold else '')+'.ttc',size*S)
 def tx(x,y,st,sz=21,fg='#dce9f8',bold=False):
  d.text((round(x*S),round(y*S)),st,font=font(sz,bold),fill=fg,anchor='lm')
 tx(44,47,'B10    /    U17 联合扇出',32,bold=True)
 tx(805,47,'LCD_CS',22,'#60ecd0',True);tx(940,47,'其他控制线',22,'#84adce')
 tx(1100,47,'过孔与焊盘',22,'#ffdb88');tx(1310,47,'同一比例 · 顶底层合并显示',22)
 for i,k in enumerate(['T','F','H']):
  x0=34+i*586;v=m[k];p=b[k];cs=v['per_net'][L]
  d.rounded_rectangle((x0*S,90*S,(x0+562)*S,927*S),radius=20*S,fill='#142639')
  tx(x0+25,135,['T245L · 上轮','F245L · 本轮','人工参考'][i],27,bold=True)
  tx(x0+25,185,'LCD_CS',21,'#c5d9e7')
  tx(x0+132,183,f"{cs['length']:.2f} mm",29,'#63ebce',True)
  tx(x0+339,184,f"换层过孔   {cs['vias']}",21)
  def xy(x,y):return (round((x0+31+(x-31)*16)*S),round((225+(58-y)*16)*S))
  def dot(x,y,r,c):
   x,y=xy(x,y);r*=S*16;d.ellipse((x-r,y-r,x+r,y+r),fill=c)
  for n in sorted(TARGET-{L})+[L]:
   c='#60ecd0' if n==L else '#7299ba'
   for net,l,x,y,u,z,w,_ in p['tracks']:
    if n==net:
     d.line([xy(x,y),xy(u,z)],fill=c,width=(5 if n==L else 3)*S)
     dot(x,y,.15 if n==L else .095,c);dot(u,z,.15 if n==L else .095,c)
  for _,n,x,y,w,h,*_ in land:
   if n in TARGET:d.rounded_rectangle([xy(x-w/2,y+h/2),xy(x+w/2,y-h/2)],radius=2*S,fill='#ffda85')
  for n,x,y,*_ in p['vias']:
   if n in TARGET:dot(x,y,.345,'#ffda85');dot(x,y,.20,'#142639')
  tx(x0+25,835,f"五线平行   {v['control']['parallel_pct']:.2f}%       五线过孔   {v['control']['vias']}",22)
  tx(x0+25,884,f"五线中 ≥ 3 mm 的连续斜线     {v['ctrl_long']} 段",21,'#bfd4e4')
 im.resize((1800,960),Image.Resampling.LANCZOS).save(dest/'compare.png')

def main(dest):
 m,b=examine(dest)
 chart(dest,m,b)
 (dest/'metrics.json').write_text(json.dumps(m,indent=2))
 html=(folder/'viewer.html').read_text(encoding='utf-8-sig').replace('@@',json.dumps(dict(b=b,m=m),separators=(',',':')).replace('<','\\u003c'))
 (dest/'index.html').write_text(html,encoding='utf8')
 for t in ['F','S']:
  tag=t+'245L'; archive=dest/('B10-'+tag+'.zip')
  if not archive.exists():
   with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED)as z:
    for p in sorted((dest/tag).rglob('*')):
     if p.is_file():z.write(p,p.relative_to(dest))
  with zipfile.ZipFile(archive)as z:
   assert z.testzip()==None
   assert hashlib.sha256(z.read(tag+'/pcb/PCB.epcb2')).hexdigest()==m[t]['sha']
if __name__=='__main__':
 assert __debug__ and re.fullmatch('escape[0-9]+',sys.argv[1])
 main(home/sys.argv[1])
