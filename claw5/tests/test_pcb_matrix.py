import unittest
from collections import Counter
from scripts.pcb_matrix import field, fanout


class MatrixTests(unittest.TestCase):
    def test_full_field(self):
        data=field()
        cells=data['sites']
        self.assertEqual(len(cells),128)
        self.assertEqual(len({tuple(s['via']) for s in cells}),128)
        self.assertEqual(len({tuple(s['pins'].items()) for s in cells}),128)
        for s in cells:
            self.assertEqual(s['pins'],{'1':'LROW'+str(s['row']),'2':'COL'+str(s['col'])})
            self.assertEqual(s['via'][0],s['x']-14.8)
            self.assertEqual(s['via'][1]-s['y'],40)
        self.assertEqual(Counter(l for n,l,w,pts in data['lines']),{1:240,2:120})

    def test_small_and_bad_pitch(self):
        a=field(8,4,95)
        self.assertEqual(len(a['sites']),32)
        self.assertEqual(len(a['lines']),32+7*4+3*8)
        for kwargs in [dict(cols=17),dict(rows=9),dict(offset=15),dict(pitch=70)]:
            with self.assertRaises(ValueError):
                field(**kwargs)

    def test_fanout_avoids_vias(self):
        data=field(11,8)
        targets=[(620+50*i,1204.8) for i in range(11)]
        with self.assertRaisesRegex(ValueError,'COL8'):
            fanout(data,targets,[30])
        lines=fanout(data,targets,[30,80])
        self.assertEqual([p[3][1][1] for p in lines],[760]*8+[810]*3)
