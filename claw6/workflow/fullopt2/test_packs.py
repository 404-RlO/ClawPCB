"""Synthetic manifests only. No board export, benchmark enrollment or training."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import packs
from global_skill import evolve

class Packs(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=patch.object(packs,'ROOT',Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)
        self.v1=self.make('K01',0)
        self.v2=self.make('N001',1)
        packs.original_inventory().parent.mkdir()
        packs.original_inventory().write_text('id,split\nK01,dev\nP123,heldout\n')

    def make(self,key,index,**changes):
        parent=packs.ROOT/'benchmarks'/packs.PACKS[index]
        f=parent/'blind/dev'/(key+'.zip')
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_bytes(key.encode())
        row=dict(id=key,split='dev',sha256=packs.sha(f),file=f.relative_to(parent).as_posix(),
                 layers=2,level=1,tier='core',air=70,reference_air=0,refill=[0,0,0],reopen=[0,0,0])
        row.update(changes)
        (parent/'manifest.json').write_text(json.dumps(dict(cases=[row])))
        return row

    def test_mixed(self):
        cases=packs.select_cases(['N001','K01'],set())
        self.assertEqual([c['pack'] for c in cases],list(reversed(packs.PACKS)))
        cases[1].pop('pack')
        self.assertEqual(packs.packet(cases[1]).read_bytes(),b'K01')
        packs.packet(cases[0]).write_bytes(b'changed')
        with self.assertRaises(ValueError):packs.packet(cases[0])

    def test_exclusions(self):
        for seen in [{'N001'},{self.v2['sha256']}]:
            with self.assertRaises(ValueError):packs.select_cases(['N001'],seen)
        for key,params in [('P123',{}),('K01',dict(sha256='a'*64)),('N001',dict(sha256=self.v1['sha256'])),
                           ('N001',dict(file='../bad.zip')),('N001',dict(split='heldout'))]:
            self.make(key,1,**params)
            with self.assertRaises(ValueError):packs.select_cases([key],set())

    def test_reference_air(self):
        for updates in [dict(reference_air=1),dict(refill=[0,1,0]),dict(reopen=[5,2,0]),dict(reopen=None)]:
            self.make('N001',1,tier='repair',**updates)
            with self.assertRaises(ValueError):packs.select_cases(['N001'],set())
        self.make('N001',1,tier='repair',refill=[8,0,0],reopen=[0,0,0])
        self.assertEqual(packs.select_cases(['N001'],set())[0]['tier'],'repair')
        self.make('K01',0,reference_air=1)
        with self.assertRaises(ValueError):packs.select_cases(['K01'],set())

    def test_diagnostic(self):
        self.make('N001',1,tier='repair')
        case,=packs.select_cases(['N001'],set())
        initial=evolve([], [dict(layers=2,tier='core',events=['clearance'])])
        self.assertEqual(evolve(initial,[dict(case,events=['cam'])]),initial)
