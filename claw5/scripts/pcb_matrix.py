"""Generate a regular multiplexed LED field in mil. Local positive Y points down."""
import argparse
import json
from pathlib import Path


def field(cols=16,rows=8,pitch=90,x0=300,y0=100,pad=14.8,offset=40):
    if not (2<=cols<=16 and 2<=rows<=8 and pitch>=85 and pad>=14 and 2*pad<=pitch-30 and
            min(offset,pitch-offset)>=36):
        raise ValueError('Unsupported matrix size or pad-to-via spacing')
    sites=[]
    lines=[]
    for i in range(rows):
        y=y0+(rows-1-i)*pitch
        for j in range(cols):
            x=x0+j*pitch
            net='LROW'+str(i)
            row_pin=[x-pad,y]
            col_pin=[x+pad,y]
            via=[x-pad,y+offset]
            sites.append(dict(row=i,col=j,x=x,y=y,via=via,pins={'1':net,'2':'COL'+str(j)}))
            lines.append([net,1,8,[row_pin,via]])
            if j:
                lines.append([net,2,12,[[via[0]-pitch,via[1]],via]])
            if i:
                lines.append(['COL'+str(j),1,8,[col_pin,[col_pin[0],y+pitch]]])
    return dict(sites=sites,lines=lines)


def fanout(data,targets,starts,clearance=6,diameter=24,width=8):
    # Validate each candidate against every via, not just its own column.
    from shapely.geometry import LineString, Point
    sites=sorted((s for s in data['sites'] if s['row']==0),key=lambda s:s['col'])
    if len(sites)!=len(targets):
        raise ValueError('Missing or surplus column endpoints')
    obstacles=[Point(s['via']) for s in data['sites']]
    fixed=[]
    routes=[]
    for site,(u,v) in zip(sites,targets):
        x=2*site['x']-site['via'][0]
        y=site['y']
        for lead in starts:
            h=y+lead+abs(u-x)
            if lead<=0 or h>=v:
                continue
            pts=[[x,y],[x,y+lead],[u,h],[u,v]] if x!=u else [[x,y],[u,v]]
            path=LineString(pts)
            if any(path.distance(p)<clearance+(diameter+width)/2 for p in obstacles):
                continue
            if any(path.distance(p)<clearance+width for p in fixed):
                continue
            routes.append([site['pins']['2'],1,width,pts])
            fixed.append(path)
            break
        else:
            raise ValueError('No safe fanout for '+site['pins']['2'])
    return routes


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--rows',type=int,default=8)
    cli.add_argument('--cols',type=int,default=16)
    cli.add_argument('--pitch',type=int,default=90)
    cli.add_argument('--out',type=Path,required=True)
    a=cli.parse_args()
    data=field(a.cols,a.rows,a.pitch)
    with a.out.open('x',encoding='utf8') as f:
        json.dump(data,f,indent=2)


if __name__=='__main__':
    main()
