"""Small, board-independent regression cases for blank starts and strict comparisons."""
from pathlib import Path
import sys
import unittest
import shapely as sh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pcb_plane import plane_gate,redundant_bridges
from pcb_pair import pair
from pcb_branch import diagonal_excess
from pcb_transfer import receipts


class TransferTests(unittest.TestCase):
    def test_parallel_corridor_around_obstacle(self):
        # Different lengths, positions and port names from any stored routing run.
        start=[(1.,2.,1.2,1.),(1.,4.,1.2,1.)]
        end=[(16.,6.,.32,2.),(16.5,6.,.32,2.)]
        block=sh.box(7,2,10,6)
        a,b=map(sh.LineString,pair(start,end,block))
        self.assertAlmostEqual(a.length,b.length,places=4)
        self.assertGreater(a.distance(b),.39)
        self.assertGreater(min(a.distance(block),b.distance(block)),.29)
        self.assertAlmostEqual(a.coords[-1][0],16.)

    def test_invalid_pitch(self):
        with self.assertRaisesRegex(ValueError,'pitch'):
            pair([(0,1,1,1),(0,3,1,1)],[(8,4,.2,2),(8.3,4,.2,2)],sh.box(4,6,5,7))

    def test_local_patch_with_no_alternate_exit(self):
        top=sh.union_all([sh.box(0,0,3,2),sh.box(4,0,9,2)])
        bottom=sh.union_all([sh.box(1,0,6,2),sh.box(7,0,13,4)])
        via=[(2,1),(5,1),(8,1)]
        reports=[dict(pins={'X':{'via':[(8,1)]}})]
        self.assertEqual(redundant_bridges(top,bottom,via,[],reports),[])
        joined=sh.box(0,0,10,2)
        self.assertEqual(redundant_bridges(joined,bottom,via,[],reports),[via[:2]])
        reports.append(dict(pins={'X':{'via':via}}))
        self.assertFalse(redundant_bridges(joined,bottom,via,[],reports))

    def test_no_improvement_by_sacrificing_one_pin(self):
        def case(a,b):
            return dict(step=.1,erosion=.01,nonmain=[],pins={'A':{'mm':a},'B':{'mm':b}})
        self.assertEqual(plane_gate(case(10,1),case(1,2)),['B'])
        self.assertEqual(plane_gate(case(10,1),case(1,1)),[])
        with self.assertRaisesRegex(ValueError,'grids'):
            plane_gate(case(10,1),dict(case(10,1),step=.05))

    def test_diagonal_concentration(self):
        self.assertGreater(diagonal_excess([(0,0),(2,2)]),diagonal_excess([(0,0),(1,1),(2,1),(3,2)]))

    def test_no_files_no_success(self):
        with self.assertRaises(FileNotFoundError):
            receipts(Path(__file__).parent/'missing-receipts')

