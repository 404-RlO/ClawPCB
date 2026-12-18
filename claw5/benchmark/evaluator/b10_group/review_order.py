"""Independent on-disk metrics + ordered ablations with original project and CAM hashes."""
import run_order as builder
from run_order import *
from review_escape import stats
from trim import cleanup
from repeat import solve
from PIL import Image,ImageDraw,ImageFont
import zipfile,hashlib
from inside import route_inner,cn5,pick_inside
EXTRA={'CIN_2','COUT_2','0','VDD','GND','+1V5','DC'}
def examine(dest):
 s=load(dest/'selection.json')
 assert s['seed']==sha(seed)
 x=assemble(s['selected'])
 z,changes=cleanup(x)
 y,detail=solve(z)
 assert detail==load(dest/'repeat.json') and json.loads(json.dumps(changes))==load(dest/'cleanup.json')
 inner=load(dest/'inside.json')
 assert inner==pick_inside(s)
 v=cn5(join(apart(y,TARGET),local(route_inner(s,inner),TARGET)))
 expected={'P':p0,'X':x,'Z':z,'Y':y,'V':v}
 summary={};boards={}
 for key,path,tag in [('P',seed_dir,'P245L'),('X',dest,'X245L'),('Z',dest,'Z245L'),('Y',dest,'Y245L'),('V',dest,'V245L'),('H',home/'phase2','Reference')]:
  f=path/tag/'pcb/PCB.epcb2';data=read(f);parts=unpack(data)
  assert pinmap(data)==nets and poses(data)==poses(tdata) and len(poses(data))==125
  quality=analyze(f)
  boards[key]=dict(tracks=parts[0],vias=parts[1],pads=land)
  line={n:stats(parts,n)for n in sorted(TARGET|EXTRA)}
  r=summary[key]=dict(sha=sha(f),control=group(parts,TARGET),module=group(parts,TARGET|SHARED),
      angles=diag(parts),counts=quality['counts'],stairs=quality['stairs']['count'],hv=quality['direction']['hv_pct'],
      long=quality['direction']['long_count'],camera=group(parts,CAM),per_net=line,
      ctrl_long=sum(line[n]['long']for n in TARGET),match=quality['match_groups'])
  assert r['long']==r['angles']['total']
  if key=='H':
   assert sha(f)==sha(ref)==load(seed_dir/'metrics.json')['H']['sha']
   continue
  assert quality['geometry']=='PASS' and r['hv']>85
  assert quality['counts']==load(path/(tag+'-saved-quality.json'))['counts']
  assert r['match']==summary['P']['match'] and r['camera']==summary['P']['camera']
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
  local_via=[z for z in shapes(parts) if z[0]==B and z[1]==0 and z[2].y<31]
  rst=[z for z in shapes(parts) if z[0]==R and z[1]==2]
  gap=min(v[2].distance(t[2])-v[3]-t[3]for v in local_via for t in rst)
  r['BLK_via_to_RST_bottom_mm']=round(gap,6)
  assert gap>=.2032-1e-6
  if key=='P':continue
  builder.allowed={'X':TARGET,'Z':TARGET|set(changes),'Y':TARGET|set(changes)|{'0'},'V':TARGET|EXTRA}[key]
  builder.validate_data(data,expected[key])
  r['changed']=sorted(n for n in builder.allowed if frozen(local(parts,{n}),set())!=frozen(local(p0,{n}),set()))
  assert r['control']==(inner['metrics'] if key=='V' else s['selected']['metrics'])
  assert r['control']['parallel_pct']>=78.80 and r['control']['span5']>=10.39 and r['control']['turns']<=32
  assert line[L]['length']<summary['P']['per_net'][L]['length']
  assert meta['silk_cam']['overlap_drill']==4 and meta['silk_cam']['mask_area_mm2']==ev['silk']['mask_area_mm2']
  assert r['angles']['isolated']<=summary['P']['angles']['isolated']
  assert r['counts']['bends']<=622 and r['stairs']<=12
 return summary,boards

def chart(dest,m,b):
 S=2
 im=Image.new('RGB',(1800*S,960*S),'#091422');d=ImageDraw.Draw(im)
 @lru_cache(None)
 def font(size,bold):
  return ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd'if bold else '')+'.ttc',size*S)
 def tx(x,y,st,sz=21,fg='#dce9f8',bold=False):
  d.text((round(x*S),round(y*S)),st,font=font(sz,bold),fill=fg,anchor='lm')
 tx(44,47,'B10    /    U17 出线顺序与过孔',32,bold=True)
 tx(805,47,'LCD_CS',22,'#60ecd0',True);tx(940,47,'其他控制线',22,'#84adce')
 tx(1100,47,'过孔与焊盘',22,'#ffdb88');tx(1310,47,'同一比例 · 顶底层合并显示',22)
 for i,k in enumerate(['P','V','H']):
  x0=34+i*586;v=m[k];p=b[k];cs=v['per_net'][L]
  d.rounded_rectangle((x0*S,90*S,(x0+562)*S,927*S),radius=20*S,fill='#142639')
  tx(x0+25,135,['P245L · 上轮','V245L · 本轮','人工参考'][i],27,bold=True)
  tx(x0+25,185,'LCD_CS',21,'#c5d9e7')
  tx(x0+132,183,f"{cs['length']:.3f} mm",29,'#63ebce',True)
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
 html=(HERE/'order.html').read_text(encoding='utf-8-sig').replace('@@',json.dumps(dict(b=b,m=m),separators=(',',':')).replace('<','\\u003c'))
 (dest/'index.html').write_text(html,encoding='utf8')
 for t in ['X','Z','Y','V']:
  tag=t+'245L'; archive=dest/('B10-'+tag+'.zip')
  if not archive.exists():
   with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED)as z:
    for p in sorted((dest/tag).rglob('*')):
     if p.is_file():z.write(p,p.relative_to(dest))
  with zipfile.ZipFile(archive)as z:
   assert z.testzip()==None
   assert hashlib.sha256(z.read(tag+'/pcb/PCB.epcb2')).hexdigest()==m[t]['sha']
if __name__=='__main__':
 assert __debug__ and re.fullmatch('order[0-9]+',sys.argv[1])
 main(home/sys.argv[1])







