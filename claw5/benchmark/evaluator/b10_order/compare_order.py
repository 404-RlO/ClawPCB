"""Validate the order search against saved B10-245 boards and the human reference."""
import sys
from orderbus import HERE,candidate,read,BUS
from projection import readability as project
from fanout import load
sys.path.insert(0,str(HERE.parent/'b10_fanout'))
import review

def readability(tracks,vias,nets):
    m=project(tracks,vias,nets)
    m['order']=[n[-1] for _,n in sorted((x,n)for n,l,x,y,u,v,*_ in tracks
        if n in nets and l==2 and x==u and min(y,v)<16<max(y,v))]
    return m

def validate(dest,old,new):
    selection=load(dest/'selection.json')
    win=selection['valid'][0]
    assert candidate(**win['params'])==read(dest/'245-3.txt')
    for measured,planned in [(old,selection['controls']['00']),(new,win['metrics'])]:
        for k in ['bus','crossings','fpc_hits','turns','jogs','holes','overlap_mm',
                  'close_pairs','min_nn','median_nn','via_deflection','back','order','span6','span8']:
            assert measured[k]==planned[k],(k,measured[k],planned[k])
    assert new['gaps']==old['gaps'] and new['holes']==old['holes']==16
    assert new['min_nn']>=old['min_nn'] and new['close_pairs']<=old['close_pairs']
    assert not new['jogs'] and not new['overlap_mm'] and new['hv']>85
    assert new['bus']>=75 and new['turns']<=58 and new['crossings']<=5

def viewer(html):
    return (HERE/'viewer.html').read_text(encoding='utf-8-sig')

if __name__=='__main__':
    review.main(sys.modules[__name__],run='order03',baseline='flow04',previous='flow-final')

