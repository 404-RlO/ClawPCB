"""Choose a third variant with limits on geometry outside the module."""
from screen import *

def balance():
 before=impact(original)
 valid=[];tried=0
 for pitch,shift,side in product([.41,.43,.45,.47,.52,.55,.6],[35.6,36.6,37.35],[52.44,52.55,52.68,52.72,52.76,52.8]):
  args=dict(y=53.13,fan=33.375,gap=.99,entry=46.925,lead=52.14,via=35.725,pitch=pitch,side=side,shift=shift,outer=37.8,chamfer=True,clear_clock=True)
  a=flatten(routes(**args));tried+=1
  if collision(a):continue
  imp=impact(a)
  if any(imp[k]>before[k] for k in ['external','external_overlap','signal']):continue
  ctrl=group(a,TARGET);all8=group(complete(a),TARGET|SHARED)
  if ctrl['span5']<10 or ctrl['close_pairs']>2 or all8['crossings']>14 or all8['overlap_mm']:continue
  valid.append(dict(args=args,impact=imp,ctrl=ctrl,all8=all8))
 valid.sort(key=lambda t:(t['impact']['external'],t['impact']['external_overlap'],-t['ctrl']['parallel_pct']))
 return dict(before=before,tried=tried,valid=len(valid),candidates=valid,selected=valid[0])
def run(dest):
 tag='T245L'
 assert not (dest/tag).exists()
 res=balance()
 (dest/'balance.json').write_text(json.dumps(res,indent=2))
 print('accepted',res['valid'],res['selected']['args'],flush=True)
 write_board(dest,tag,flatten(routes(**res['selected']['args'])))
 subprocess.run([sys.executable,'-B','make.py',tag],cwd=dest,check=True)
 if '--native' in sys.argv:
  subprocess.run([sys.executable,'-B','native_run.py',tag],cwd=dest,check=True)
if __name__=='__main__':
 assert __debug__ and re.fullmatch('dual[0-9]+',sys.argv[1])
 run(home/sys.argv[1])
