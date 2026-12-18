"""S245L, two connector fan-outs and the same-layout human reference. Native receipts required."""
from run_group import *
from review_escape import stats,poses
from PIL import Image,ImageDraw,ImageFont
import zipfile
from lq14_board import designators

def examine(dest):
 s=load(dest/'selection.json')
 assert s['seed']==sha(board) and s['input']==sha(init)
 summary={};boards={}
 for key,path,tag in [('S',src,'S245L'),('R',dest,'R245L'),('P',dest,'P245L'),('H',home/'phase2','Reference')]:
  f=path/tag/'pcb/PCB.epcb2';data=read(f);parts=unpack(data)
  assert pinmap(data)==nets and poses(data)==poses(tdata) and len(poses(data))==125
  quality=analyze(f)
  boards[key]=dict(tracks=parts[0],vias=parts[1],pads=land)
  line={n:stats(parts,n)for n in sorted(allowed)}
  r=summary[key]=dict(sha=sha(f),control=group(parts,TARGET),module=group(parts,TARGET|SHARED),
      angles=diag(parts),counts=quality['counts'],stairs=quality['stairs']['count'],hv=quality['direction']['hv_pct'],
      long=quality['direction']['long_count'],camera=group(parts,CAM),per_net=line,
      ctrl_long=sum(line[n]['long']for n in TARGET),match=quality['match_groups'])
  if key=='H':
   assert sha(f)==sha(ref)==load(src/'metrics.json')['H']['sha']
   continue
  assert quality['geometry']=='PASS' and r['hv']>85
  assert quality['counts']==load(path/(tag+'-saved-quality.json'))['counts']
  assert r['match']==summary['S']['match'] and r['camera']==summary['S']['camera']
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

  r['external']=external_for(parts)(parts)
  if key=='S':continue
  validate_data(data,candidate(s,tag))
  ch=s['selected'][tag]
  assert r['external']==[ch['external'],ch['overlap']]
  assert r['control']['parallel_pct']>=77.67 and r['control']['span5']>=10.38
  assert line[L]['length']<summary['S']['per_net'][L]['length']
  assert meta['silk_cam']['overlap_drill']==4 and meta['silk_cam']['mask_area_mm2']==ev['silk']['mask_area_mm2']
  assert r['long']==r['angles']['total'] and r['angles']['isolated']<summary['S']['angles']['isolated']
  assert r['counts']['bends']<637 and r['stairs']<=14
  print(key,r['counts'],r['external'],r['format'],r['verification']['silk']['status'])
 # Paired geometric check. Only the cut changes, unlike the two fully verified finalists.
 chosen=s['selected']['P245L']['params']
 fixed,_=proposal()
 test=make_check(fixed)
 values=[]
 for cut in (1.15,chosen['cut']):
  params=dict(chosen,cut=cut); part=bundle(**params)
  assert not collision(part) and not any(test(q)for q in shapes(part))
  values.append(dict(params=params,control=group(part,TARGET),angles=diag(part),
                     external=external_for(fixed)(part),native_checked=cut==chosen['cut']))
 assert values[1]['control']==summary['P']['control']
 (dest/'paired.json').write_text(json.dumps(values,indent=2))
 return summary,boards

def chart(dest,m,b):
 S=2
 im=Image.new('RGB',(1800*S,960*S),'#091422');d=ImageDraw.Draw(im)
 @lru_cache(None)
 def font(size,bold):
  return ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd'if bold else '')+'.ttc',size*S)
 def tx(x,y,st,sz=21,fg='#dce9f8',bold=False):
  d.text((round(x*S),round(y*S)),st,font=font(sz,bold),fill=fg,anchor='lm')
 tx(44,47,'B10    /    LCD 与 U13 联合转弯',32,bold=True)
 tx(805,47,'LCD_CS',22,'#60ecd0',True);tx(940,47,'其他控制线',22,'#84adce')
 tx(1100,47,'过孔与焊盘',22,'#ffdb88');tx(1310,47,'同一比例 · 顶底层合并显示',22)
 for i,k in enumerate(['S','P','H']):
  x0=34+i*586;v=m[k];p=b[k];cs=v['per_net'][L]
  d.rounded_rectangle((x0*S,90*S,(x0+562)*S,927*S),radius=20*S,fill='#142639')
  tx(x0+25,135,['S245L · 上轮','P245L · 本轮','人工参考'][i],27,bold=True)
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
  tx(x0+25,884,f"五线转弯   {v['control']['turns']}                 总长   {v['control']['length']:.2f} mm",21,'#bfd4e4')
 im.resize((1800,960),Image.Resampling.LANCZOS).save(dest/'compare.png')

def main(dest):
 m,b=examine(dest)
 chart(dest,m,b)
 (dest/'metrics.json').write_text(json.dumps(m,indent=2))
 html=(HERE/'viewer.html').read_text(encoding='utf-8-sig').replace('@@',json.dumps(dict(b=b,m=m),separators=(',',':')).replace('<','\\u003c'))
 (dest/'index.html').write_text(html,encoding='utf8')
 for t in ['P','R']:
  tag=t+'245L'; archive=dest/('B10-'+tag+'.zip')
  if not archive.exists():
   with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED)as z:
    for p in sorted((dest/tag).rglob('*')):
     if p.is_file():z.write(p,p.relative_to(dest))
  with zipfile.ZipFile(archive)as z:
   assert z.testzip()==None
   assert hashlib.sha256(z.read(tag+'/pcb/PCB.epcb2')).hexdigest()==m[t]['sha']
if __name__=='__main__':
 assert __debug__ and re.fullmatch('group[0-9]+',sys.argv[1])
 main(home/sys.argv[1])



