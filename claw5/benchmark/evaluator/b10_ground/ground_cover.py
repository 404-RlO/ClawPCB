"""Native negative control and copper coverage check for edited return networks."""
import sys
import shapely as sh
from stage import HOME,PCB,MM,read,table,parent,features,prepare,run_checked
from ground_cam import topology


def selected(base,probe):
    tracks=features(read(base/'project'/PCB))[1]
    if probe:
        info,planes,_=topology(probe)
        if info['shorts'] or info['missing'] or set(info['opens'])-{'GND'}:
            raise ValueError('unexpected stripped topology')
        cover=[sh.union_all(layer).buffer(.001) for layer in planes]
        for g in cover:
            sh.prepare(g)
    result=[]
    for k,n,l,a,b,w in tracks:
        if n!='GND':
            continue
        if probe and not cover[l-1].covers(sh.LineString([a,b]).buffer(w/2,quad_segs=24)):
            continue
        result.append(dict(keys=[k],old=[a,b],new=[],net=n,layer=l,width=round(w/MM,5)))
    return result


if __name__=='__main__':
    dest=HOME/sys.argv[1]
    prev,tag=sys.argv[2:4]
    strip=tag.endswith('strip')
    changes=selected(parent(dest,prev),None if strip else dest/(prev+'strip'))
    f,rows=prepare(dest,tag,prev,'strip' if strip else 'prune',changes)
    run_checked(f,rows)
