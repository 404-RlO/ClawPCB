"""Read-only regression on archived data and in-memory faults. Never resubmit a board."""
import json,os,sys,unittest,contextlib
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/'adapter'))
import guard,drills,tempfile,shutil,subprocess
os.environ.setdefault('CLAW5_HOME',str(Path(__file__).resolve().parents[2].parent/'claw5'))
base=here.parent.parent if here.parent.name in ['workflow','runs'] else Path(os.environ['CLAW6_HOME'])
k16=base/'runs/mcu01/work/K16R'
k13=base/'runs/mcu02/work/K13R'
k05=base/'runs/mcu03/work/K05R'

@contextlib.contextmanager
def cd(d):
 orig=Path.cwd();os.chdir(d)
 try:yield
 finally:os.chdir(orig)
def data():
 return guard.get('plan.json'),guard.get('input/task.json'),guard.get('modules/lead.json'),{0:guard.get('local-courts.json'),180:guard.get('local-courts-180.json')},guard.get('dispatch.json')['contract']
class Checks(unittest.TestCase):
 def test_observed_errors_on_unmodified_previous_board(self):
  with self.subTest(board='K16R'):
   load=lambda f:guard.get(k16/f)
   d=guard.inspect_role('power',load('plan.json'),load('input/task.json'),load('modules/power.json'),{0:load('local-courts.json'),180:load('local-courts-180.json')},load('dispatch.json')['contract'])
   self.assertEqual(set(d['issues']),{'courtyard overlap D1 / U1','courtyard overlap JP5 / MH2'})
   self.assertEqual(d['awaiting_fill'],['GND'])
   self.assertEqual(d['missing'],['U2'])
   self.assertEqual(load('score.json')['types']['error'],{'courtyards_overlap':2})
 def test_current_anchors_and_lead(self):
  with cd(k13):
   for who in ('@plan','lead'):
    r=guard.run(who)
    self.assertEqual((r['issues'],r['missing']),([],[]))
 def test_wrong_side_and_180(self):
  with cd(k13):
   p,t,m,lib,c=data()
   p['anchor']['D8']=[1610,530,180]
   self.assertTrue(any(set(v['parts'])=={'D8','D10'} for v in guard.inspect_role('lead',p,t,m,lib,c)['hits']))
   lib[180]['B']={'D8':lib[180]['F'].pop('D8')}
   self.assertFalse(guard.inspect_role('lead',p,t,m,lib,c)['hits'])
 def test_mounting_hole_and_missing_shape(self):
  with cd(k13):
   p,t,m,lib,c=data()
   p['anchor']['D9']=[*t['permanent']['H1']['center'],0]
   del lib[0]['F']['U1']
   r=guard.inspect_role('lead',p,t,m,lib,c)
   self.assertIn('U1',r['missing'])
   self.assertTrue(any('H1' in v['parts'] for v in r['hits']))
 def test_via_keepout_and_missing_line(self):
  with cd(k13):
   p,t,m,lib,c=data()
   m['vias'].append(['GND',2381.8898,1299.2126])
   m['routes']=[r for r in m['routes'] if r[0]!='LED9']
   faults=guard.inspect_role('lead',p,t,m,lib,c)['issues']
   self.assertTrue(any(s.startswith('via keepout') for s in faults))
   self.assertTrue(any(s.startswith('split terminals LED9') for s in faults))
 def testDistance(self):
  with cd(k13):
   p,t,m,lib,c=data()
   p['near']=[['D9','1','U1','15',0.1]]
   self.assertTrue(any(z.startswith('exceeds assigned distance') for z in guard.inspect_role('lead',p,t,m,lib,c)['issues']))
 def test_plated_slots(self):
  features=drills.parse((k05/'grade01/cam/board-PTH.drl').read_text())
  self.assertEqual(len(features),31)
  self.assertEqual(sum((x,y)!=(u,v) for x,y,u,v,d in features),4)
  self.assertIn((72.7,-117.886),[(round(x,4),round(y,4)) for x,y in drills.centers(features)])
  with self.assertRaises(ValueError):drills.parse('METRIC\nX120Y130')
 def test_through_hole(self):
  p=guard.get(k05/'plan.json');t=guard.get(k05/'input/task.json')
  m=dict(place={'J_P1':[450,1400,0]},routes=[['/1.1',2,10,[250,1400],[250,1600]]],vias=[])
  p['ports']=[['/1.1','gpio','lead',2,250,1600,10]];p['near']=[]
  c={'pads':{'J_P1.1':{'net':'/1.1','owner':'gpio'}}}
  def errors():return guard.inspect_role('gpio',p,t,m,{0:{}},c)['issues']
  self.assertEqual(errors(),[])
  t['parts']['J_P1']['pads'][0][5]=0
  self.assertTrue(any(z.startswith('split terminals') for z in errors()))
  p['roles']['gpio']['copper']=[[245,1300,600,1600]]
  self.assertTrue(any(z.startswith('outside copper') for z in errors()))
 def test_native_regressions(self):
  for src,role,expected in [(k16,'power','courtyards_overlap'),(k13,'audio','hole_clearance'),(k05,'gpio','tracks_crossing')]:
   with self.subTest(board=str(src)),tempfile.TemporaryDirectory(dir=Path.cwd(),prefix='local-check-') as tmp:
    d=Path(tmp);(d/'modules').mkdir();(d/'input').mkdir()
    shutil.copytree(here/'adapter',d/'adapter')
    shutil.copytree(base/'workflow/first',d/'tool')
    for file in ['input/task.json','plan.json',f'modules/{role}.json']:shutil.copyfile(src/file,d/file)
    t=guard.get(d/'input/task.json')
    if (src/'case.json').exists():shutil.copyfile(src/'case.json',d/'case.json')
    else:(d/'case.json').write_text(json.dumps(dict(case='K16',origin_mm=t['origin_mm'],fixed=[*t['fixed'],*t['permanent']],permanent=list(t['permanent']))))
    (d/'public.json').write_text('{"place":{},"routes":[],"vias":[]}')
    def check():
     return json.loads(subprocess.check_output(['node',str(d/'adapter/native.cjs'),role],cwd=d,encoding='utf8'))
    if src==k05:
     self.assertFalse(check()['errors'])
     shutil.copyfile(src/'first/modules/lead.json',d/'public.json')
    result=check()
    self.assertEqual([v['type'] for v in result['errors']],[expected]*(1 if src==k05 else 2))
    self.assertEqual(result['rules'],t['source']['board.kicad_pro'])
if __name__=='__main__':unittest.main(verbosity=2)
