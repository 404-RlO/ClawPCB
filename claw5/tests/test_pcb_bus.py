import unittest
from scripts.pcb_bus import aligned_fanout, paired_field


class BusTests(unittest.TestCase):
    def test_each_pair_has_two_cathodes_one_via_and_two_separate_columns(self):
        data=paired_field()
        self.assertEqual(len(data['holes']),64)
        self.assertEqual(len(data['sites']),128)
        for left,right in zip(data['sites'][::2],data['sites'][1::2]):
            self.assertEqual(left['via'],right['via'])
            self.assertEqual(left['pins']['1'],right['pins']['1'])
            self.assertNotEqual(left['pins']['2'],right['pins']['2'])
            self.assertEqual((left['angle'],right['angle']),(180,0))
            self.assertLess(left['anode'],left['x'])
            self.assertGreater(right['anode'],right['x'])
            self.assertIn((left['pins']['1'],*left['via']),data['holes'])

    def test_reject_invalid_envelopes(self):
        for change in (dict(cols=3),dict(pitch=60),dict(rows=9),dict(diameter=55),
                       dict(pad=4),dict(row_width=26),dict(clearance=-1)):
            with self.assertRaises(ValueError):
                paired_field(**change)

    def test_common_bend_and_via_block(self):
        starts=[(0,0),(100,0)]
        ends=[(60,200),(160,200)]
        paths=aligned_fanout(starts,ends,[20,70],[(30,50)])
        self.assertEqual([p[1][1] for p in paths],[70,70])
        with self.assertRaises(ValueError):
            aligned_fanout(starts,ends,[20],[(30,50)])
        with self.assertRaises(ValueError):
            aligned_fanout(starts,ends[::-1],[70])

    def test_spacing_and_small_end_escape(self):
        with self.assertRaises(ValueError):
            aligned_fanout([(0,0),(10,0)],[(55,200),(65,200)],[40])
        with self.assertRaises(ValueError):
            aligned_fanout([(0,0)],[(30,80)],[45])
        self.assertEqual(aligned_fanout([(0,0)],[(0,160)],[30]),[[[0,0],[0,160]]])


    def test_neighbouring_clock_keeps_all_lanes_aligned(self):
        sources=[(285.2,730),(404.8,730)]
        targets=[(620,1204.8),(670,1204.8)]
        clock=([(420,1050),(542,1050),(570,1078),(570,1204.8)],8)
        with self.assertRaises(ValueError):
            aligned_fanout(sources,targets,[70],neighbours=[clock])
        result=aligned_fanout(sources,targets,[35,70],neighbours=[clock])
        self.assertEqual([r[1][1] for r in result],[765,765])

    def test_straight_lane_and_nonfinite(self):
        self.assertEqual(aligned_fanout([(0,0)],[(0,15)],[45]),[[[0,0],[0,15]]])
        with self.assertRaises(ValueError):
            aligned_fanout([(0,0)],[(50,150)],[float('nan')])
