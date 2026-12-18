"""Regression checks only. No benchmark is exported, run, or enrolled."""
import json,os,sys,tempfile,unittest,subprocess
from pathlib import Path
import global_skill as g
class Full(unittest.TestCase):
 def setUp(self):
  g.RUN.mkdir(exist_ok=True)
 def test_skill_lifecycle(self):
  sample=dict(tier='core',layers=2,events=['clearance','clearance'])
  bank=g.evolve([], [sample])
  self.assertEqual((bank[0]['seen'],bank[0]['score'],bank[0]['level']),(1,1,'candidate'))
  self.assertEqual(g.evolve(bank,[dict(sample,tier='review')]),bank)
  active=g.evolve(bank,[sample])
  self.assertEqual((active[0]['score'],active[0]['level']),(1.72,'active'))
  task=dict(layers=2,parts=[dict(ref='U1',pads=[dict(net='CLK')])])
  hints=g.choose(task,{'reference':2},active)
  self.assertIn(active[0]['text'],hints)
  self.assertLessEqual(len(hints),240)
  for _ in range(6):active=g.evolve(active,[])
  self.assertFalse(active)
 def test_scope(self):
  with tempfile.TemporaryDirectory(dir=g.ROOT/'runs') as tmp:
   d=Path(tmp);f=d/'input';f.mkdir()
   t=dict(version='fullpcb-v1',movable=1,schematic='s.kicad_sch',pcb='b',project='p',parts=[dict(locked=False,pads=[dict(net='A')])])
   for n in ['b','p']:(f/n).write_text('test')
   with self.assertRaises(ValueError):g.source(d,t)
   (f/t['schematic']).write_text('test')
   with self.assertRaises(ValueError):g.source(d,dict(t,movable=0))
   with self.assertRaises(ValueError):g.circuit(d,t,{})
   c=dict.fromkeys(['function','power','interfaces','return','decoupling','mechanical'],'test')
   c.update(sheets=g.source(d,t),critical={'A':'test'})
   log=d/'.vision/lead/events.jsonl';log.parent.mkdir(parents=True)
   log.write_text(json.dumps(dict(tag='sch',png='s.png',items=[dict(id='test')]))+'\n')
   with self.assertRaises(ValueError):g.circuit(d,t,dict(circuit=c))
   with log.open('a') as f2:f2.write('{"ack":"test"}\n')
   g.circuit(d,t,dict(circuit=c))
   (f/t['schematic']).write_text('changed')
   with self.assertRaises(ValueError):g.circuit(d,t,dict(circuit=c))
 def test_rounds(self):
  with tempfile.TemporaryDirectory(dir=g.RUN,prefix='unit-') as tmp:
   d=Path(tmp);g.save(d/'batch.json',dict(version='fullopt2',cases=[]))
   s=subprocess.run([sys.executable,'-B',str(g.ROOT/'workflow/fullopt2/seal.py'),'test'],env={**os.environ,'CLAW6_BATCH':d.name},capture_output=True,text=True,check=True)
   self.assertIn('R106',s.stdout)
 @unittest.skipUnless((g.RUN/'fullstudy02/batch.json').is_file(), 'requires private fullstudy02 run')
 def test_real_full_inputs(self):
  d=g.RUN/'fullstudy02';meta=g.load(d/'batch.json');rows=g.load(d/'freeze.json')['rows']
  obs=[]
  for s,r in zip(meta['cases'],rows):
   self.assertEqual(s['id'],r['id'])
   c=d/s['id'];t=g.load(c/'input/task.json')
   self.assertTrue(g.source(c,t))
   tier=next(v['tier'] for v in g.load(g.ROOT/'benchmarks/fullpcb-v1/manifest.json')['cases'] if v['id']==s['id'] and v['split']=='dev')
   obs.append(g.extract(d,dict(s,tier=tier),r))
  self.assertEqual(len(obs),6)
  self.assertEqual(g.evolve([], [dict(obs[0],tier='review')]),[])
  bank=[]
  for _ in range(10000):bank=g.evolve(bank,obs)
  self.assertLessEqual(len(bank),16);self.assertLessEqual(sum(x['level']=='active' for x in bank),8)
  for _ in range(6):bank=g.evolve(bank,[])
  self.assertFalse(bank)
 def test_end_to_end_fixture(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory(dir=g.RUN,prefix='unit-') as tmp:
   d=Path(tmp);b=d/'fake';c=b/'EXAMPLE';(c/'feedback').mkdir(parents=True)
   obs={'layers':2,'tier':'extension','id':'EXAMPLE'}
   g.save(b/'batch.json',dict(training='schematic-first',generation=1,parent=None,skillBank=[],cases=[obs]))
   g.save(c/'best.json',dict(lessons={'cam':'遇到跨网报告先核原始桥接关系并保留异常。'}))
   g.save(c/'feedback/R0.json',dict(cam=dict(opens=['X'],shorts=[],missing=[]),errors={},metrics=dict(vias=1)))
   rows=[dict(id='EXAMPLE',rounds=[dict(tag='R0',mode='initial')])]
   g.save(b/'freeze.json',dict(files={},rows=rows))
   g.publish_bank(b,g.load(b/'batch.json'),rows)
   with patch.object(g,'RUN',d):
    self.assertEqual(g.prior()['generation'],2)
    self.assertEqual(g.prior()['skillBank'][0]['seen'],1)
    (b/'SKILL.md').write_text('tamper')
    with self.assertRaises(ValueError):g.prior()
if __name__=='__main__':unittest.main()

