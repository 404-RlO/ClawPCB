"""Synthetic contracts only. No benchmark export, design, KiCad job or agent."""
import ast,copy,os,tempfile,unittest
from unittest.mock import patch
import layout as L
from learn import D,save,load,sha,select
from pathlib import Path
T={'parts':[dict(ref=r,locked=False,pads=[dict(net='CLK')]) for r in ('U1','J1','C1')]+[dict(ref='H1',locked=True,pads=[])],'board_edges_bbox_mm':[0,0,40,40]}
S=dict(anchors=['J1','U1'],primary=['J1','U1'],constraints='fixture',priorities='fixture',pairs=[['U1.1','J1.1']])
def idea(x=12,y=3):
 return dict(concept=str(x),layers='F',channels='vertical',zones='two',place=[['J1',x,y,0,'F'],['U1',3,4,90,'B']])
def review():
 return dict(winner='ia',reason='x',tradeoff='y',fallback='z',reviews={n:dict(viewed=True,feasible=True,**{k:'ok' for k in L.CHECKS}) for n in ('ia','ib')})
class TestLayout(unittest.TestCase):
 def test_syntax(self):
  for f in D.glob('*.py'):ast.parse(f.read_text(encoding='utf-8-sig'))
 def test_distinct(self):
  a=idea();b=idea(16);b['place'][1][1]+=4
  self.assertFalse(L.different(T,a,b,S['primary']))
  self.assertFalse(L.different(T,a,idea(12.001),S['primary']))
  self.assertTrue(L.different(T,a,idea(19),S['primary']))
  self.assertFalse(L.different(T,a,idea(),S['primary']))
 def test_policy(self):
  for v in [dict(routes=[1]),dict(place=[['H1',2,2,0,'F']]),dict(place=[])]:
   with self.assertRaises(ValueError):L.validate(T,S,{**idea(),**v})
  self.assertEqual(len(select(T,{'endpoints':1,'reference':2,'clearance':3,'bypass':1})),3)
  self.assertFalse(select(T,{}))
 def test_decision(self):
  opts={n:(idea(x),{'eligible':True}) for n,x in [('ia',12),('ib',20)]}
  self.assertEqual(L.choose(T,S,opts,review()),idea()['place'])
  for k in ('viewed','feasible','return'):
   v=review();v['reviews']['ib'][k]=False
   with self.assertRaises(ValueError):L.choose(T,S,opts,v)
  opts['ia'][1]['eligible']=False
  with self.assertRaises(ValueError):L.choose(T,S,opts,review())
 def test_gate(self):
  def fixture(tag,files):
   p=Path(tag);p.mkdir();(p/'modules').mkdir()
   for f in files:save(p/'modules'/Path(f).name,load(Path(f)))
   save(p/'pads.json',{'J1':[['1','CLK',3,4,1,1,0,[1]]],'U1':[['1','CLK',0,0,1,1,0,[2]]]})
   for phase in ('refill','reopen'):save(p/(phase+'.json'),dict(violations=[],schematic_parity=[]))
   for k in ['F.svg','B.svg','draft.kicad_pcb']:save(p/k,'mock')
   save(p/'receipt.json',dict(hashes={str(f.relative_to(p)):sha(f) for f in p.rglob('*') if f.is_file()}))
  cwd=Path.cwd()
  with tempfile.TemporaryDirectory(dir=D) as tmp,patch.object(L,'transcribe',fixture),patch.object(L,'outside',return_value=[]):
   try:
    os.chdir(tmp);Path('input').mkdir();save(Path('input/task.json'),T)
    save(Path('experience.md'),'fixture');save(Path('strategy.json'),S)
    L.main('blank');save(Path('ia.json'),idea());L.main('preview','ia')
    self.assertEqual(load(Path('layout/ia/metrics.json'))['pairs'][0][-3:],[5,5,False])
    with self.assertRaises((ValueError,FileNotFoundError)):L.main('draw','R0','ia.json')
    save(Path('ib.json'),idea(20));L.main('preview','ib')
    save(Path('decision.json'),review());L.main('choose')
    with self.assertRaises(ValueError):L.main('draw','R0','ib.json')
    with self.assertRaises(ValueError):L.main('draw','local','ib.json')
    L.main('draw','R0','ia.json');L.checkcase(Path.cwd())
    L.main('draw','R1','ib.json')
    Path('view_ib/B.svg').write_text('tampered')
    with self.assertRaises(ValueError):L.checkcase(Path.cwd())
   finally:os.chdir(cwd)
if __name__=='__main__':unittest.main()
