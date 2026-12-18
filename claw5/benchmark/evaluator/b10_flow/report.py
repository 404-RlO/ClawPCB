"""B10 projection report. Reuse the same saved-board and CAM evidence checks."""
import sys
from escape import HERE,read,candidate
sys.path.insert(0,str(HERE.parent/'b10_fanout'))
from fanout import load
from projection import readability
import review

def validate(dest,old,new):
    selection=load(dest/'selection.json')
    win=selection['valid'][0]
    assert candidate(**win['params'])==read(dest/'245-3.txt')
    for row,m in [(win['metrics'],new),(selection['baseline'],old)]:
        for k in ['crossings','fpc_hits','close_pairs','overlap_mm','turns','jogs','back','median_nn','min_nn','bus','via_deflection']:
            assert m[k]==row[k],(k,m[k],row[k])
    assert new['crossings']<=10 and new['overlap_mm']<old['overlap_mm']
    assert new['min_nn']>=old['min_nn'] and new['median_nn']>old['median_nn']
    assert new['close_pairs']<old['close_pairs'] and new['via_deflection']<old['via_deflection']
    assert new['gaps']==old['gaps'] and new['holes']==old['holes']==16
    assert not new['jogs'] and new['hv']>85

def viewer(html):
    from pathlib import Path
    return Path(__file__).with_name('viewer.html').read_text(encoding='utf-8-sig')

if __name__=='__main__':review.main(sys.modules[__name__])
