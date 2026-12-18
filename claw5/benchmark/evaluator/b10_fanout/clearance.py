"""Quick screening on frozen B10. Does not replace native DRC."""
from fine import BASE, BUS, copper
import sys
import shapely as sh

def fixture():
    sys.path.insert(0,str(BASE))
    from place import P,pads,documents,table,mm,ox,oy
    from fanout import load
    P.update(load(BASE/'pos9.json'))
    rows=documents((BASE/'J245L/pcb/PCB.epcb2').read_text(encoding='utf8'))[-1][1]
    fixed=[]
    for ref,n,x,y,w,h,t,k in pads():
        fixed.append((n,0 if t else 1,sh.box(x-w/2,y-h/2,x+w/2,y+h/2),0,ref))
    for _,b in table(rows,'VIA'):
        if b['netName'] not in BUS:
            fixed.append((b['netName'],0,sh.Point((b['centerX']-ox)*mm,(b['centerY']-oy)*mm),b['viaDiameter']*.0127,'via'))
    for _,b in table(rows,'LINE'):
        if b['netName'] not in BUS:
            fixed.append((b['netName'],b['layerId'],sh.LineString([((b[k+'X']-ox)*mm,(b[k+'Y']-oy)*mm)for k in ('start','end')]),b['width']*.0127,'track'))
    return fixed,sh.STRtree([r[2] for r in fixed])

def conflicts(paths,fixture):
    lines,holes=copper(paths)
    objects=[(n,l,sh.LineString([(x,y),(u,v)]),w*.0127,'line') for n,l,x,y,u,v,w,_ in lines]
    objects.extend((n,0,sh.Point(x,y),25*.0127,'via')for n,x,y in holes)
    for rows,tree in [fixture,(objects,sh.STRtree([r[2]for r in objects]))]:
        for i,j in tree.query([r[2]for r in objects],predicate='dwithin',distance=.86).T:
            n,l,g,r,_=objects[i]
            m,k,h,s,t=rows[j]
            if n==m or (l and k and l!=k) or (rows is objects and j>=i):continue
            distance=g.distance(h)-r-s
            if distance<(.20321 if not k or not l else .17781):yield n,str(g),m,t,str(h),round(distance,5)

