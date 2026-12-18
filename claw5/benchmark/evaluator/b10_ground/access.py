"""B10 top ground copper access to a plated transition. Geometry proxy, not impedance."""
from pathlib import Path
import heapq
import sys
import math

import numpy as np
from numba import njit
import shapely as sh

from experiment import HOME, PCB, read, load, check, save, sha, build, original, table, pinmap
from ground_cam import topology, layers, features, pads
from reference_plane import distances
from lq14_board import designators


from pcb_plane import search

def terminals(include_shells=False, *, rows):
    smd,through = {},[]
    for ref,pin,net,x,y,w,h,t,kind,dw,dh in pads(rows):
        if net!='GND':
            continue
        if not t:
            smd[ref+'.'+pin] = (x,y)
        elif min(max(w,h)-max(dw,dh),min(w,h)-min(dw,dh))>.05 and (
                include_shells or not ref.startswith('USB')):
            through.append((x,y))
    check(len(smd)==68,'unexpected GND terminals')
    return smd,through


def legal_sites(folder,plane,other,via,xx,yy,rows):
    ink,mask = layers(folder,['GTO','GTS'])
    holes = [sh.box(x-w/2,y-h/2,x+w/2,y+h/2) for r,p,n,x,y,w,h,t,*_ in pads(rows) if t]
    obs = [sh.Point(x,y).buffer(.3175) for k,n,x,y in via]
    def raster(g):
        sh.prepare(g)
        return sh.contains_xy(g,xx,yy)
    # Whole via lands in existing copper, with margin to other nets, silk and openings.
    ok = raster(plane[0][0].buffer(-.34)) & raster(plane[1][0].buffer(-.34))
    for g in [sh.union_all(holes+obs+other[0]+other[1]).buffer(.56),
              ink.buffer(.35),mask.buffer(.38)]:
        ok &= ~raster(g)
    ok &= (xx>=1)&(xx<=99)&(yy>=1)&(yy<=59)
    return np.nonzero(ok)


def layout(rows):
    refs = designators(rows)
    return {refs[k]:tuple(b[key] for key in ('x','y','layerId','angle')) for k,b in table(rows,'COMPONENT')}


def access(folder, step=.05, propose=False, erosion=.04, include_shells=False, primary=False):
    rows = read(folder/'project'/PCB)
    ref = read(original('V')/PCB)
    check(layout(rows)==layout(ref) and pinmap(rows)==pinmap(ref),'layout or netlist mismatch')
    cam,plane,other = topology(folder)
    check(not cam['opens'] and not cam['shorts'] and not cam['missing'] and cam['nets']==108,'invalid copper')
    via,_ = features(rows)
    smd,through = terminals(include_shells, rows=rows)
    ground = [(x,y) for _,n,x,y in via if n=='GND']
    xx,yy = np.arange(0,100,step)[None,:],np.arange(0,60,step)[:,None]
    top = plane[0][0].buffer(-erosion)
    sh.prepare(top)
    copper = sh.contains_xy(top,xx,yy)
    exits = np.zeros_like(copper)
    for x,y in ground+through:
        exits[round(y/step),round(x/step)] = True
    check(np.all(copper[exits]),'lost exit')
    if propose:
        # Sample a 0.20 mm candidate grid. Retain full resolution for path lengths.
        stride = round(.20/step)
        iy,ix = legal_sites(folder,plane,other,via,xx[:,::stride],yy[::stride,:],rows)
        iy,ix = iy*stride,ix*stride
        if primary:
            main = max(sh.get_parts(plane[1][0].buffer(-.10)),key=lambda p:p.area)
            sh.prepare(main)
            allowed = sh.contains_xy(main,ix*step,iy*step)
            ix,iy = ix[allowed],iy[allowed]
        sites = np.array([ix*step,iy*step]).T
    paths = {}
    ranges = []
    for pin,(x,y) in smd.items():
        start = round(x/step),round(y/step)
        check(copper[start[1],start[0]],'lost terminal '+pin)
        d,field = search(copper,exits,start,step)
        check(math.isfinite(d),'unreachable '+pin)
        paths[pin] = round(d,4)
        if propose:
            ranges.append(np.minimum(d,field[iy,ix]))
    values = list(paths.values())
    info = dict(board=sha(folder/'project'/PCB),gerber=cam['gerber'],ground_vias=len(ground),
                include_shells=include_shells,plated_pads=len(through),step=step,erosion=erosion,paths=paths,
                median=float(np.median(values)),p90=float(np.percentile(values,90)),
                worst=max(values),over5=sum(d>5 for d in values))
    # Keep the historic first-transition fields for the original experiment.
    # A local copper patch can require additional transitions before the primary plane.
    result = distances(plane[0][0],plane[1][0],smd,ground+through,(0,0,100,60),step,erosion)
    info['main_plane'] = dict(p90=result['p90'], worst=result['worst'],
                              nonmain=result['nonmain'],
                              paths={k:v['mm'] for k,v in result['pins'].items()})
    if propose:
        info['options'] = len(sites)
        info['proposals'] = select(sites,np.array(ranges),paths,primary=primary)
    return info


def select(sites,ranges,paths,limit=12,primary=False):
    # Greedy reduction of squared distance above 3 mm, with a 1 mm² minimum score gain.
    current = np.array(list(paths.values()))
    weights = np.array([4. if primary and key.startswith(('FPC1.','U17.')) else 1. for key in paths])
    active = np.ones(len(sites),dtype=bool)
    result = []
    for _ in range(limit):
        new = np.minimum(ranges,current[:,None])
        score = (weights[:,None]*(np.maximum(0,current[:,None]-3)**2-np.maximum(0,new-3)**2)).sum(axis=0)
        score[~active] = 0
        if not score.size or score.max()<1:
            break
        j = int(score.argmax())
        gains = {pin:round(float(v),3) for pin,v in zip(paths,current-new[:,j]) if v>.01}
        result.append(dict(xy=sites[j].round(5).tolist(),gains=gains))
        current = new[:,j]
        active &= np.linalg.norm(sites-sites[j],axis=1)>=1.2
    return result


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    for name in sys.argv[2:]:
        f = HOME/'ground01'/name if name in ('V0','V1') else dest/name
        data = access(f,propose=name=='V1')
        print(name,'main plane p90 / worst',data['main_plane']['p90'],data['main_plane']['worst'],flush=True)
        print(name,'first transition',data['median'],data['p90'],data['worst'],data['over5'],flush=True)
        print([(p,d) for p,d in data['paths'].items() if p.startswith(('U17.','FPC1.'))],flush=True)
        print(data.get('proposals',''),flush=True)
        save(dest/(name+'-access.json'),data)
