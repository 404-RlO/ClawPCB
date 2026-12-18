"""Read-only measurements on four frozen variants, no design search."""
from grade import *
import statistics,math
from collections import Counter
old=B.parent/'fullstudy01'
D=B/'comparison'
def diff(a,b):return round(a-b,3)
def readrow(i,label):
 v=read(D/(i+'-'+label+'.json'));src=old if label in ('old','reference') else B
 w=src/'evaluation'/i/v['r'];q=read(w/'summary.json');m=q['metrics']
 z=(w/'projection.json')
 proj=read(z)['traces'] if z.exists() else {}
 def ratio(arr):
  den=sum(a for a,b in arr);return round(100*sum(b for a,b in arr)/den,2) if den else None
 pins=v['P'];F=v['F'];vias=v['via'];g=vias.get('GND',0)
 xy=lambda r:[p[2:4] for p in pins if p[0]==r]
 def dist(a,b):
  return min((round(math.dist(x,y),3) for x in xy(a) for y in xy(b)),default=None)
 groups=collections.defaultdict(list)
 for n,l,width,length,pts in v['T']+v['extra']:groups[n].append((l,width,length))
 nets={n:dict(length=round(sum(a[2] for a in ts),4),minWidth=min(a[1] for a in ts),layers=sorted({a[0]+1 for a in ts}),vias=vias.get(n,0),coverage=ratio([proj[n]]) if n in proj else None) for n,ts in groups.items()}
 results=dict(tag=v['r'],length=round(sum(a[3] for a in v['T']+v['extra']),3),extras=len(v['extra']),bends=m['straight_bends'],arcs=m['arcs'],gndVia=g,otherVia=len(v['V'])-g,via=len(v['V']),vip=v['vip'],coverage=ratio(list(proj.values())),signals=nets,zones=v['Z'],back=sum(x[4] for x in F.values()),visible=sum(x[5] for x in F.values()),errors=q['pre']['reopen'],types=q['types'],geometry=q['pre']['geometry_issues'],probe=q['cam']['probes'] if q['cam'] else None,cam=[len(q['cam'][k]) for k in ['opens','shorts','missing']] if q['cam'] else None,ground={n:len(a) for n,a in q['ground']['ground'].items()} if q['ground'] else None,nearestCap=m['nearestCap'],diagnostic=None)
 alt=src/'diagnostic'/i/v['r']/'grade/cam/cam.json'
 if alt.exists():
  val=read(alt);assert val['source']==q['pre']['checked_board'];results['diagnostic']=[len(val[k]) for k in ('opens','shorts','missing')]
 if i=='K02':
  pts=[F['D'+str(j)][1:3] for j in range(1,6)];cx=(v['bb'][0]+v['bb'][2])/2;cy=(v['bb'][1]+v['bb'][3])/2
  rad=[math.hypot(x-cx,y-cy) for x,y in pts];theta=sorted(math.degrees(math.atan2(y-cy,x-cx))%360 for x,y in pts)
  results['radius_span']=round(max(rad)-min(rad),4);results['angle_error']=round(max(abs(((b-a)%360)-72) for a,b in zip(theta,theta[1:]+theta[:1])),4)
 if i=='P181':
  results['pitch']=[round(math.dist(F['KSW'+str(n)][1:3],F['KSW'+str(n+1)][1:3]),3) for n in range(25,29)]
  rs=[p for p in pins if p[0].startswith('C') and p[1]=='/5V0']
  distances=[min(math.dist(a[2:4],c[2:4]) for c in rs) for a in pins if a[0].startswith('LED') and a[1]=='/5V0']
  results['ledCap']=[round(statistics.median(distances),2),round(max(distances),2)] if distances and rs else []
 pairs={'K10':[('C2.1','U1.14'),('C3.1','J2.1'),('C3.1','U1.12')],'P096':[('U1.2','C26.1'),('U1.3','C27.1'),('U1.21','C28.1'),('U1.13','C29.1'),('U1.16','C30.1')],'P219':[('U1.5','C1.1'),('U4.5','C5.1'),('U6.5','C8.1')],'P181':[('C1.1','F1.1'),('C3.1','U1.39')]}
 results['cap']={a+'-'+b:dist(a,b) for a,b in pairs.get(i,[])}
 return results
if __name__=='__main__':
 freeze=read(B/'freeze.json')
 data={}
 for s in freeze['rows']:
  i=s['id'];data[i]={k:readrow(i,k) for k in ('old','before','best','reference')}
  a,z=[read(D/(i+'-'+lab+'.json')) for lab in ['before','best']]
  data[i]['moved']=[r for r in a['F'] if a['F'][r][1:5]!=z['F'][r][1:5]]
  print(i,[(x['length'],x['via'],x['coverage']) for x in list(data[i].values())[:4]],'moved',len(data[i]['moved']))
 (B/'metrics.json').write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf8')
