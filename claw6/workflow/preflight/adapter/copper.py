"""Draw only measured Gerber copper. Does not modify a board or create routes."""
import argparse,sys,os,json,re
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument('folder',type=Path)
args=parser.parse_args()
sys.path.insert(0,str(Path(os.environ['CLAW5_HOME'])/'benchmark/evaluator'))
from score import copper
from bench import read,digest

root=args.folder
s=read(root/'score.json')
cam=root/s['tag']/'cam'
report=read(cam/'cam.json')
if digest(cam/'cam.json')!=s['cam']['sha256'] or s['pcb']!=report['source']:
    raise ValueError('wrong CAM')
task=read(root/'first/input/task.json')
ox,oy=task['origin_mm']
def point(x,y):
    return (round(x-ox,4),round(-y-oy,4))
def ring(poly):
    return 'M'+' '.join('%g,%g'%point(x,y) for x,y in poly.coords)+'Z'
layers={}
for layer in ['F']+(['In1','In2'] if task['layers']==4 else [])+['B']:
    f=cam/('board-'+layer+'_Cu.gbr')
    if digest(f)!=report['artifacts'][f.name]:raise ValueError(f)
    regions=[]
    for part in copper(f):
        if part.is_empty:continue
        if part.geom_type!='Polygon':raise ValueError('unsupported shape')
        g=part.simplify(.002,preserve_topology=True)
        regions.append(ring(g.exterior)+''.join(map(ring,g.interiors)))
    layers[layer]=regions
from drills import parse
drl=cam/'board-PTH.drl'
assert (drl.exists() and digest(drl)==report['artifacts'][drl.name]) or (not drl.exists() and not report['plated_drills'])
holes=[[*point(x,y),d,*point(u,v)] for x,y,u,v,d in (parse(drl.read_text()) if drl.exists() else [])]
if len(holes)!=report['plated_drills']:raise ValueError('wrong drill count')
with (root/'copper.json').open('x',encoding='utf8') as h:
    json.dump(dict(board=s['pcb'],layers=layers,holes=holes),h,allow_nan=False)
