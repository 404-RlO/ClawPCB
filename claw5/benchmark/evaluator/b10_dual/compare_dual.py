"""Audit the three native trials and build a standalone review from actual geometry."""
from screen import *
from PIL import Image,ImageDraw,ImageFont
labels={'before':'245 原版','compact':'紧凑版','joint':'协同版','balanced':'平衡版','human':'人工参考'}
def collect(dest):
 summary={};boards={}
 search=load(dest/'search.json'); balance=load(dest/'balance.json')
 assert search['baseline']==sha(file) and search['before_native']==sha(initial)
 for name,folder,tag in [('before',source,'J245L'),('compact',dest,'K245L'),('joint',dest,'J245L'),('balanced',dest,'T245L'),('human',home/'phase2','Reference')]:
  f=folder/tag/'pcb/PCB.epcb2'
  data=read(f); parts=unpack(data); quality=analyze(f)
  assert pinmap(data)==nets
  poses={refs[k]:[a['x'],a['y'],a['angle'],a['layerId']]for k,a in table(data,'COMPONENT')}
  P.update({n:[round((x-ox)*mm,5),round((y-oy)*mm,5),a]for n,(x,y,a,l)in poses.items()})
  boards[name]=dict(tracks=parts[0],vias=parts[1],pads=list(pads()))
  r=summary[name]=dict(board_sha256=sha(f),counts=quality['counts'],stairs=quality['stairs']['count'],hv=quality['direction']['hv_pct'],long=quality['direction']['long_count'],control=group(parts,TARGET),module=group(parts,TARGET|SHARED),camera=group(parts,CAM))
  if name=='human':
   assert sha(f)==load(home/'order-final/metrics.json')['scores']['Reference']['sha']
   r['changed_poses']=[n for n,pose in load(source/'poses.json').items() if poses[n]!=pose]
   continue
  validate(data)
  r['outside']=impact(parts)
  r['fixed_counts']=[sum(c.values())for c in frozen(parts)]
  assert r['camera']==summary['before']['camera']
  assert quality['geometry']=='PASS' and r['hv']>85
  assert r['counts']==load(folder/(tag+'-saved-quality.json'))['counts']
  r['verification']=verify(folder,tag,f)
  meta=load(folder/(tag+'-summary.json'))
  assert meta['checks']['save']['drc']['checkedAt']<meta['checks']['reopen']['drc']['checkedAt']
  for step in ('save','reopen'):
   result=load(folder/(tag+'-'+step+'.json'))['value']
   assert all(not result['drc'][k]for k in ['totalCount','failedItems','violations'])
   assert all(not result[t]['total']and not result[t]['hasMore']and not result[t]['items']for t in ('ratlines','second'))
  r['format']=load(folder/(tag+'-format.json'))['value']['summary']
  assert not r['format']['error']
  if name!='before':
   planned=balance['selected'] if name=='balanced'else search['selected'][name]
   assert frozen(parts,set())==frozen(complete(flatten(routes(**planned['args']))),set())
   assert r['control']==planned['ctrl'] and r['module']==planned['all8']
   assert meta['silk_cam']['overlap_drill']==4 and meta['silk_cam']['mask_area_mm2']==evidence['silk']['mask_area_mm2']
  print(name,r['hv'],r['control']['parallel_pct'],r['module']['crossings'],r['outside']['external'],r['outside']['external_overlap'],r['verification']['cam']['ground_components'])
 return summary,boards
def chart(dest,metrics,boards):
 # Physical aspect ratio, +y up. Each panel has the same scale and origin.
 S=2
 im=Image.new('RGB',(1800*S,950*S),'#0a1524');d=ImageDraw.Draw(im)
 def text(x,y,st,sz=21,fg='#dce9f8',bold=False):
  font=ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd'if bold else '')+'.ttc',sz*S)
  d.text((round(x*S),round(y*S)),st,font=font,fill=fg,anchor='lm')
 text(45,43,'B10   /   LCD 与 U13 协同集束',30,bold=True)
 text(990,43,'顶层',22,'#ff7968');text(1070,43,'底层',22,'#59baff');text(1150,43,'过孔',22,'#ffda84')
 text(1240,43,'五根控制线 · 同比例 · 隐藏其他网络',21)
 for col,key in enumerate(['before','balanced','human']):
  left=34+col*586
  d.rounded_rectangle((left*S,89*S,(left+562)*S,915*S),radius=20*S,fill='#132438')
  m=metrics[key]['control'];board=boards[key]
  text(left+25,132,labels[key],27,bold=True)
  text(left+25,183,'平行占比',21,'#a8c1d9')
  text(left+132,182,f"{m['parallel_pct']:.2f}%",30,'#63ebce',True)
  text(left+297,183,f"五线并行  {m['span5']:.2f} mm",20)
  def xy(x,y):return (round((left+33+(x-31)*16)*S),round((229+(58-y)*16)*S))
  def dot(x,y,r,fill):
   x,y=xy(x,y);r*=16*S;d.ellipse((x-r,y-r,x+r,y+r),fill=fill)
  for l,colr in [(2,'#5dbaff'),(1,'#ff7968')]:
   for n,k,x,y,u,v,w,a in board['tracks']:
    if k==l and n in TARGET:
     d.line([xy(x,y),xy(u,v)],fill=colr,width=4*S)
     dot(x,y,.12,colr);dot(u,v,.12,colr)
  for ref,n,x,y,w,h,t,shape in board['pads']:
   if n in TARGET:
    d.rounded_rectangle([xy(x-w/2,y+h/2),xy(x+w/2,y-h/2)],radius=2*S,fill='#ffe2a1')
  for n,x,y,w,h in board['vias']:
   if n in TARGET:dot(x,y,.34,'#ffda84');dot(x,y,.21,'#0a1524')
  text(left+25,827,f"转弯  {m['turns']}       过孔  {m['vias']}       跨层交叉  {m['crossings']}",22)
  text(left+25,876,f"控制线总长  {m['length']:.2f} mm",21,'#a8c1d9')
 im.resize((1800,950),Image.Resampling.LANCZOS).save(dest/'compare.png')

def main(dest):
 assert __debug__
 m,b=collect(dest)
 assert not m['human']['changed_poses']
 chart(dest,m,b)
 (dest/'metrics.json').write_text(json.dumps(m,indent=2))
 data=json.dumps(dict(m=m,b=b,labels=labels),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
 html=(here/'viewer.html').read_text(encoding='utf-8-sig').replace('@@',data)
 (dest/'index.html').write_text(html,encoding='utf8')
if __name__=='__main__':
 assert re.fullmatch('dual[0-9]+',sys.argv[1])
 main(home/sys.argv[1])
