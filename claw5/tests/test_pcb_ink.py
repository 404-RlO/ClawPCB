import unittest
import tempfile
from pathlib import Path
import zipfile
from shapely.geometry import Point, box
from scripts.pcb_ink import check, inspect


class InkTests(unittest.TestCase):
    def test_missing_or_partial_marker(self):
        data=check(box(0,0,1,1),box(2,0,3,1),box(4,0,5,1),
                   {'good':[.5,.5,.02],'edge':[.99,.5,.02]},.1)
        self.assertEqual(data['missing'],['edge'])
        self.assertEqual(data['status'],'BLOCK')

    def test_drill_can_hit_silk_even_if_mask_is_clear(self):
        data=check(box(0,0,1,1),box(2,0,3,1),Point(.9,.5).buffer(.2),{},.05)
        self.assertEqual(data['blocking'],['drill'])
        self.assertGreater(data['layers']['drill']['overlap_mm2'],0)
        self.assertEqual(data['layers']['drill']['nearby'][0]['center_mm'],[.9,.5])

    def test_threshold_and_invalid_inputs(self):
        args=(box(0,0,1,1),box(1.15,0,2,1),box(3,0,4,1),{})
        self.assertEqual(check(*args,.15)['status'],'REVIEW')
        self.assertEqual(check(*args,.16)['blocking'],['mask'])
        with self.assertRaises(ValueError):
            check(*args,float('nan'))
        with self.assertRaises(ValueError):
            check(args[0],args[1],Point(),{},.1)

    def test_native_zip_preserves_via_count_and_rejects_missing_plated_hole(self):
        def gerber(x):
            return ("G04 test*\n%FSLAX45Y45*%\n%MOMM*%\n%ADD10C,0.5*%\nD10*\n"
                    f"X{x}Y100000D03*\nM02*\n")
        def drill(x):
            return f"M48\nMETRIC,TZ\nT01C0.300\n%\nT01\nX{x}.0Y1.0\nM30\n"
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'cam.zip'
            for x in (3,4):
                with zipfile.ZipFile(path,'w') as z:
                    z.writestr('top.GTO',gerber(100000))
                    z.writestr('mask.GTS',gerber(200000))
                    z.writestr('Drill_PTH_Through.DRL',drill(3))
                    z.writestr('Drill_PTH_Through_Via.DRL',drill(x))
                if x==3:
                    result=inspect(path,{'K':[1,1,.04]},.1)
                    self.assertEqual((result['holes'],result['viaSubset'],result['status']),(1,1,'REVIEW'))
                else:
                    with self.assertRaisesRegex(ValueError,'subset'):
                        inspect(path,{},.1)
