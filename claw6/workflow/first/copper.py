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
        if part.geom_type!='Polygon':raise ValueError('unsupported shape')
        g=part.simplify(.002,preserve_topology=True)
        regions.append(ring(g.exterior)+''.join(map(ring,g.interiors)))
    layers[layer]=regions
sizes,holes={},[]
for line in (cam/'board-PTH.drl').read_text().splitlines():
    if m:=re.fullmatch(r'T(\d+)C([\d.]+)',line):sizes[m[1]]=float(m[2])
    elif m:=re.fullmatch(r'T(\d+)',line):dia=sizes[m[1]]
    elif m:=re.fullmatch(r'X([-\d.]+)Y([-\d.]+)',line):
        holes.append([*point(*map(float,m.groups())),dia])
if len(holes)!=report['plated_drills']:raise ValueError('wrong drill count')
with (root/'copper.json').open('x',encoding='utf8') as h:
    json.dump(dict(board=s['pcb'],layers=layers,holes=holes),h,allow_nan=False)
