"""Run isolated trials. Usage: python -B run_dual.py dual01 [--native]."""
from dual import *
import re
def complete(parts):
 return [[t for t in ts if t[0]not in TARGET]+u for u,ts in zip(parts,original)]
def choose():
 # Two plans: compact trunk, or extend the last two lanes past the shared SPI exits.
 out=[];reject=Counter()
 for variant,pitch,shift,via in product(['compact','joint'],[.44,.5,.55,.6],[35.1,35.5,35.9],[35.725,35.875,36.425]):
  for gap in ([.635,.64,.65] if variant=='compact'else [.94,.96,.98,.99]):
   y=52.72 if variant=='compact'else round(56.1-3*gap,5)
   lead=51.8 if variant=='compact'else round(y-gap,5)
   args=dict(pitch=pitch,shift=shift,gap=gap,entry=46.925,fan=33.375,via=via,lead=lead,y=y,side=52.475)
   trial=flatten(routes(**args))
   why=collision(trial)
   if why:reject[why[:26]]+=1;continue
   ctrl=group(trial,TARGET)
   all8=group(complete(trial),TARGET|SHARED)
   if ctrl['min_nn']<.8602 or ctrl['close_pairs']>2 or ctrl['overlap_mm'] or all8['overlap_mm']:
    reject['via or overlap']+=1;continue
   out.append(dict(plan=variant,args=args,ctrl=ctrl,all8=all8))
 def key(r):
  a=r['all8'];t=r['ctrl']
  return (a['crossings'],t['turns'],-t['span5'],-t['span4'],t['length'])
 return dict(rejected=dict(reject),valid=len(out),selected={v:min((r for r in out if r['plan']==v),key=key) for v in ['compact','joint']},candidates=out)
def write_board(dest,tag,trial):
 assert not collision(trial)
 raw=initial.read_text(encoding='utf8')
 data=read(initial)
 x=lambda v:round(ox+v/mm,5)
 y=lambda v:round(oy+v/mm,5)
 dump=lambda o:json.dumps(o,ensure_ascii=False,separators=(',',':'))
 replacements={'LINE':[dict(netName=n,layerId=l,startX=x(a),startY=y(b),endX=x(c),endY=y(d),width=w) for n,l,a,b,c,d,w,_ in trial[0]],'VIA':[dict(netName=n,centerX=x(a),centerY=y(b),viaDiameter=w,holeDiameter=h)for n,a,b,w,h in trial[1]]}
 # Recycle only unlocked original object slots, preserving all other records verbatim.
 body=[]
 for line in raw.splitlines(keepends=True):
  kind=next((k for k in replacements if line.startswith('{"type":"'+k+'"') and '"netName":' in line),None)
  if kind:
   h,tail=line.split('||',1)
   item=json.loads(tail.rstrip('|\n'))
   if item.get('netName') in TARGET:
    assert not item['locked']
    if not replacements[kind]:continue
    item.update(replacements[kind].pop(0))
    line=h+'||'+dump(item)+'|\n'
  body.append(line)
 assert not any(replacements.values())
 shutil.copytree(source/'J245L',dest/tag)
 f=dest/tag/'pcb/PCB.epcb2'
 f.write_text(''.join(body),encoding='utf8',newline='\n')
 rows=read(f); validate(rows)
 assert frozen(unpack(rows),set())==frozen(complete(trial),set())
 quality=analyze(f)
 print(tag,quality['geometry'],quality['counts'],quality['stairs']['count'],quality['direction']['hv_pct'],flush=True)
 assert quality['geometry']=='PASS' and quality['direction']['hv_pct']>85
 assert quality['counts']['short_between_bends']<=15 and quality['stairs']['count']<=17
 (dest/(tag+'-quality.json')).write_text(json.dumps(quality,indent=2))

def main():
 assert __debug__ and re.fullmatch('dual[0-9]+',sys.argv[1])
 dest=home/sys.argv[1];dest.mkdir()
 for name in 'base.py place.py pos9.json poses.json preflight.py make.py cam.py audit_h.py native_run.py rebuild-direct.js export.js'.split():
  shutil.copyfile(source/name,dest/name)
 shutil.copytree(source/'D-template-cam',dest/'D-template-cam')
 res=choose();res.update(baseline=sha(file),before_native=sha(initial))
 (dest/'search.json').write_text(json.dumps(res,indent=2))
 print('valid',res['valid'],res['rejected'],flush=True)
 tags=[]
 for key,tag in [('joint','J245L'),('compact','K245L')]:
  trial=res['selected'][key]
  print(key,trial['args'],trial['ctrl'],flush=True)
  write_board(dest,tag,flatten(routes(**trial['args'])))
  tags.append(tag)
 subprocess.run([sys.executable,'-B','make.py',*tags],cwd=dest,check=True)
 if '--native' in sys.argv:
  subprocess.run([sys.executable,'-B','native_run.py',*tags],cwd=dest,check=True)
if __name__=='__main__':main()
