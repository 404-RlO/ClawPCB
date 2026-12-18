"""B10 adapter for one extra supply via."""
import sys
import shapely as sh
from experiment import HOME,PCB,read,load,table,MM,check,run_checked
from branches import inputs
from stage import prepare,parent
from ground_cam import features,layers
from pcb_supply import proposals


def plan(folder,net='VDD'):
    rows=read(folder/'project'/PCB)
    tracks,objects=inputs(rows)
    via,_=features(rows)
    sites={(x,y)for k,n,x,y in via if n==net}
    ink,mask=layers(folder,['GTO','GTS'])
    no_via=[ink.buffer(.345),mask.buffer(.375)]
    no_via.extend(g.buffer(.555) for _,_,kind,g in objects if kind in ('edge','via','hole','arc'))
    no_via.extend(g.buffer(.55) for n,l,kind,g in objects if n!=net and kind=='pad')
    no_via.extend(sh.LineString([a,b]).buffer(.55+w/2) for k,n,l,a,b,w in tracks if n!=net)
    exclusion=sh.union_all(no_via)
    sh.prepare(exclusion)
    return proposals(tracks,objects,net,sites,exclusion)


if __name__=='__main__':
    d=HOME/sys.argv[1]
    prev=sys.argv[2]
    opts=plan(parent(d,prev))
    print(len(opts),opts[:1],flush=True)
    if len(sys.argv)>3:
        check(len(opts)>0,'no candidates')
        trial,rows=prepare(d,sys.argv[3],prev,'feed',paths=[opts[0]])
        run_checked(trial,rows)
