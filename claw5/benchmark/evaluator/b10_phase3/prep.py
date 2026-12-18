from place import *
import shapely as sh
from itertools import pairwise
from cam import artwork
import numpy as np
P.update(json.loads((root/'pos9.json').read_text()))
records=[l.split() for l in Path('../phase1/grid9.txt').read_text().splitlines() if l.startswith("P ")]
ids={v[2]:v[1]for v in records}
grid=[]
for row,(n,net,x,y,w,h,t,k) in zip(records,pads(),strict=True):
 assert (row[-1],row[2])==(n,net or '-')
 grid.append(' '.join(row[:3]+list(map(str,[round(x-.025,6),y,w,h,t]))+row[-2:]))
pairs={}
for i,y,path,head1,head2 in [
 (1,27.7,[(17.7,27.7),(24.7,27.7),(29.2,32.2),(35,32.2),(36.7,33.9),(36.7,43),(37.7,44),(40.75,44),(41.75,43),(41.75,38.008)],[(14.462,25.4),(15.4,25.4)],[(14.462,27.6),(15.65,27.6),(16.25,28.2)]),
 (2,41.45,[(17,41.45),(19.5,41.45),(20,40.95),(20,39.39)],[(14.462,40.4),(15.95,40.4)],[(14.462,42.6),(15.7,42.6),(16.35,41.95)])]:
 a=sh.LineString(path)
 b=a.offset_curve(.5,join_style='mitre')
 p=head1+path;q=head2+list(b.coords)[1:]
 delta=sh.LineString(q).length-sh.LineString(p).length
 p[0]=(p[0][0]-delta/2,p[0][1])
 q[0]=(q[0][0]+delta/2,q[0][1])
 for sign,chain in zip(['P','N'],[p,q]):
  net='USB_D'+sign+str(i)
  chain=[(round(x,6),round(y,6))for x,y in chain]
  line=sh.LineString(chain)
  ds=sorted((line.distance(sh.box(x-w/2,y-h/2,x+w/2,y+h/2))-.1016,part,m,x,y)for part,m,x,y,w,h,t,k in pads()if m!=net)
  print(net,chain[0],line.length,ds[:2])
  assert ds[0][0]>.195 and abs(chain[0][0]-14.462)<.5
  pairs[net]=chain
  for (x,y),(u,v) in pairwise(chain):grid.append(f'L {ids[net]} {x-.025} {y} {u-.025} {v}')
 print('pair',sh.LineString(p).distance(sh.LineString(q)))
assert len(grid)>450
for name in ['grid9.txt','grid.txt']:Path(name).write_text('\n'.join(grid)+'\n')
Path('pairs.json').write_text(json.dumps(pairs))
ink=artwork('D-template','GTO')
mask=ink.buffer(.306)
sh.prepare(mask)
y,x=np.mgrid[:601,:1001]
result=sh.contains_xy(mask,x*.1+.025,y*.1)
print('blocked',result.sum())
Path('ink-mask.bin').write_bytes(result.astype('uint8').tobytes())

