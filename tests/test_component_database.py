import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from scripts.component_database import (
    DEFAULT_DATABASE, build_index, digest, import_catalog, read_json, search, validate, write_json,
)


class ComponentDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.db = self.root / "database"
        self.db.mkdir()
        shutil.copytree(DEFAULT_DATABASE / "schemas", self.db / "schemas")
        for name in ("sources.json", "candidates.json"):
            shutil.copyfile(DEFAULT_DATABASE / name, self.db / name)
        self.source = self.root / "catalog.json"
        self.snapshot = {"checked_on": "2026-10-27", "items": [{
            "id": "test-part", "name": "Test part", "kind": "part", "category": "Test",
            "pins": ["VCC", "GND", "DATA"], "pin_map": {},
            "docs": "https://docs.wokwi.com/parts/test-part", "simulator": "builtin",
        }]}
        write_json(self.source, self.snapshot)
        import_catalog(self.db, self.source, "2026-10-30")
        build_index(self.db)
        self.meta = self.db / "parts/test-part/meta.json"

    def test_refresh_preserves_enrichment_and_stages_upstream_changes(self):
        item = read_json(self.meta)
        item["notes"] = ["Human-reviewed explanation"]
        item["electrical"]["supply_voltage"] = "3.3 V; pending evidence review"
        write_json(self.meta, item)
        previous = digest(self.meta)
        self.assertEqual(import_catalog(self.db, self.source)["preserved"], 1)
        self.assertEqual(digest(self.meta), previous)
        changed = copy.deepcopy(self.snapshot)
        changed["items"][0]["pins"].append("INT")
        write_json(self.source, changed)
        self.assertEqual(import_catalog(self.db, self.source)["incoming"], 1)
        self.assertEqual(digest(self.meta), previous)
        incoming = self.db / "incoming" / digest(self.source) / "test-part.json"
        self.assertIn("INT", read_json(incoming)["definition"]["pins"])
        build_index(self.db)
        self.assertEqual(validate(self.db)["parts"], 1)

    def test_candidates_are_opt_in_and_never_runtime_available(self):
        self.assertEqual(search(self.db, "EEPROM"), [])
        hits = search(self.db, "EEPROM", include_candidates=True)
        self.assertTrue(hits)
        self.assertTrue(all(h["status"] == "candidate" and h["runtime_available"] is False for h in hits))
        self.assertEqual(read_json(self.db / "index.json")["count"], 1)

    def test_changed_metadata_requires_index_rebuild(self):
        item = read_json(self.meta)
        item["aliases"] = ["测试器件"]
        write_json(self.meta, item)
        with self.assertRaisesRegex(ValueError, "Index is stale"):
            validate(self.db)
        build_index(self.db)
        validate(self.db)
        self.assertEqual(search(self.db, "测试器件")[0]["id"], "test-part")

    def test_passed_claim_requires_evidence_and_source_must_exist(self):
        item = read_json(self.meta)
        item["verification"]["simulation"]["state"] = "passed"
        item["source_ids"] = ["unknown-source"]
        write_json(self.meta, item)
        with self.assertRaisesRegex(ValueError, "requires evidence"):
            validate(self.db, check_index=False)
        item["verification"]["simulation"]["state"] = "not_checked"
        write_json(self.meta, item)
        with self.assertRaisesRegex(ValueError, "unknown source"):
            validate(self.db, check_index=False)

    def test_assets_cannot_escape_or_change_without_hash_update(self):
        outside = self.root / "outside.wasm"
        outside.write_bytes(b"outside")
        item = read_json(self.meta)
        item["assets"]["files"] = [{"role": "wasm", "path": "../../../outside.wasm", "sha256": digest(outside)}]
        write_json(self.meta, item)
        with self.assertRaisesRegex(ValueError, "escapes"):
            validate(self.db, check_index=False)
        asset = self.meta.parent / "test.wasm"
        asset.write_bytes(b"before")
        item["assets"]["files"] = [{"role": "wasm", "path": "test.wasm", "sha256": digest(asset)}]
        write_json(self.meta, item)
        asset.write_bytes(b"after")
        with self.assertRaisesRegex(ValueError, "changed asset"):
            validate(self.db, check_index=False)

    def test_duplicate_or_unsafe_ids_fail_before_creating_entries(self):
        duplicate = copy.deepcopy(self.snapshot)
        duplicate["items"].append(duplicate["items"][0])
        write_json(self.source, duplicate)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            import_catalog(self.db, self.source)
        unsafe = copy.deepcopy(self.snapshot)
        unsafe["items"][0]["id"] = "../escape"
        write_json(self.source, unsafe)
        with self.assertRaisesRegex(ValueError, "identifier"):
            import_catalog(self.db, self.source)

    def test_source_snapshot_is_preserved_and_tampering_is_detected(self):
        record = read_json(self.meta)
        archive = self.db / "snapshots" / (record["provenance"]["snapshot_sha256"] + ".json")
        self.assertEqual(archive.read_bytes(), self.source.read_bytes())
        archive.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "source snapshot missing or changed"):
            validate(self.db, check_index=False)


if __name__ == "__main__":
    unittest.main()
