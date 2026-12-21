"""Offline release checks. All image records are synthetic, never a real review."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "Designer"
ZIP = HERE.parent / f"Claw6-Designer-{HERE.name}.zip"
SHA256 = "f98c88858b411c740a098e7ed6ac48acb2b0e00e64a3c83833d81f03d1d3d86e"

sys.path.insert(0, str(SOURCE))
try:
    from board import viewed
    from evidence import measured
finally:
    sys.path.pop(0)


class DesignerRelease(unittest.TestCase):
    def test_download_matches_source(self):
        self.assertEqual(hashlib.sha256(ZIP.read_bytes()).hexdigest(), SHA256)
        with zipfile.ZipFile(ZIP) as archive:
            self.assertEqual(len(archive.namelist()), 24)
            self.assertEqual(len(set(archive.namelist())), 24)
            self.assertEqual(archive.read("Designer/LICENSE").decode("utf-8"), (HERE.parents[2] / "LICENSE").read_text(encoding="utf-8"))
            for entry in archive.namelist():
                self.assertEqual(entry, "Designer/" + Path(entry).name)
                self.assertEqual(archive.read(entry), (HERE / entry).read_bytes())
            version = json.loads(archive.read("Designer/package.json"))["version"]
            self.assertEqual("v" + version, HERE.name)

    def check_views(self, *, early=False, faces="FB", omit_second=False):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            log = folder / ".vision/lead/events.jsonl"
            log.parent.mkdir(parents=True)
            events = []
            for page in ("sheet-1.png", "sheet-2.png"):
                (folder / page).touch()
                if omit_second and page == "sheet-2.png":
                    continue
                events.append(dict(tag="sch", mode="png", png=page, items=[dict(id=page)]))
                events.append(dict(ack=page))
            if early:
                events[0], events[1] = events[1], events[0]
            items = [dict(id=face, face=face) for face in faces]
            events.append(dict(tag="board", side="FB", mode="board", items=items))
            events.extend(dict(ack=face) for face in faces)
            log.write_text("\n".join(map(json.dumps, events)), encoding="utf8")
            viewed(folder, ["board"])

    def test_full_review(self):
        self.check_views()

    def test_ack_before_image(self):
        with self.assertRaisesRegex(ValueError, "ack before image offer"):
            self.check_views(early=True)

    def test_missing_schematic_page(self):
        with self.assertRaisesRegex(ValueError, "missing schematic view"):
            self.check_views(omit_second=True)

    def test_double_sided_label_without_both_faces(self):
        for faces in ("F", "B"):
            with self.subTest(faces=faces), self.assertRaisesRegex(ValueError, "missing visual review"):
                self.check_views(faces=faces)

    def test_missing_failed_and_measured_results(self):
        cam = dict(source="current", opens=[], shorts=[], missing=[])
        ground = dict(source="current", ground={"GND": [dict(tied=[])]}, missing=[])
        complete = dict(cam=cam, ground=ground, planeIssues=[])
        self.assertEqual(measured({}, "current")["camStatus"], "UNKNOWN")
        error = dict(measurementError=dict(stage="cam"))
        self.assertEqual(measured(error, "current")["camStatus"], "ERROR")
        clean = measured(complete, "current")
        self.assertEqual((clean["camStatus"], clean["groundStatus"]), ("PASS", "PASS"))
        cam["shorts"] = [["SIG", "GND"]]
        ground["missing"] = ["J1.1"]
        failed = measured(complete, "current")
        self.assertEqual((failed["camStatus"], failed["groundStatus"]), ("FAIL", "FAIL"))

    def test_wrong_board(self):
        cam = dict(source="current", opens=[], shorts=[], missing=[])
        with self.assertRaisesRegex(ValueError, "CAM source mismatch"):
            measured(dict(cam=cam), "other")
        with self.assertRaisesRegex(ValueError, "ground source mismatch"):
            measured(dict(cam=cam, ground=dict(source="other")), "current")


if __name__ == "__main__":
    unittest.main()
