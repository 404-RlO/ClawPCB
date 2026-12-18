"""Local Tcl simulator, never a physical acceptance test."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from claw2 import probe
from support import approved_design


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.image = bytes(range(256)) + b"tail"
        self.commands = []
        self.answers = {
            0xE000ED00: [0x411FC231], 0xE0042000: [0x20000410],
            0xE000ED04: [0, probe.FLASH], 0xE000ED28: [0, 0],
        }
        server = await asyncio.start_server(self.respond, "127.0.0.1", 0)
        self.addCleanup(server.close)
        port = server.sockets[0].getsockname()[1]
        connect = asyncio.open_connection

        async def local(host, requested, **kw):
            self.assertEqual((host, requested), ("127.0.0.1", 6666))
            return await connect(host, port, **kw)

        self.enterContext(patch("claw2.probe.asyncio.open_connection", local))

    async def respond(self, reader, writer):
        try:
            while True:
                frame = await reader.readuntil(b"\x1a")
                command, address, width, count = frame[:-1].decode().split()
                self.commands.append(command)
                addr = int(address, 16)
                offset = addr - probe.FLASH
                data = self.answers.get(addr, self.image[offset:offset + int(count)])
                writer.write((" ".join(map(hex, data)) + "\x1a").encode())
                await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()

    async def test_compare_all_bytes_and_decode_fault(self):
        self.answers[0xE000ED28] = [0x8200, 0x40000000]
        result = await probe.inspect_target(self.image)
        self.assertEqual(result["status"], "flags")
        self.assertIn("BusFault", result["text"])
        self.assertEqual(self.commands, ["read_memory"] * 6)
        mismatch = await probe.inspect_target(self.image[:-1] + b"!")
        self.assertEqual(mismatch["first_difference"], hex(probe.FLASH + 259))
        self.assertNotIn("registers", mismatch)

    async def test_wrong_target_and_incomplete_frame(self):
        self.answers[0xE0042000] = [0x413]
        self.assertEqual((await probe.inspect_target(self.image))["status"], "wrong_target")
        self.assertEqual(len(self.commands), 2)
        self.answers[0xE000ED00] = []
        with self.assertRaises(ValueError):
            await probe.inspect_target(self.image)

    async def test_build_gate_and_receipts(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        project = root / "workspace/test"
        project.mkdir(parents=True)
        self.enterContext(patch("support.BOARD", probe.BOARD))
        self.enterContext(patch("claw2.probe.ROOT", root))
        store = self.enterContext(approved_design(root, project))
        revision = store.apply()["revision"]
        fw = probe.Firmware(probe.ProjectFiles(project, root), lambda *a, **kw: None)
        files = probe.outputs(fw.profile)
        (project / files["elf"]).parent.mkdir(parents=True)
        (project / files["elf"]).write_bytes(b"synthetic")
        (project / files["firmware"]).write_bytes(self.image)
        fw.built = {"artifacts": fw.artifact_hashes()}
        fw.save_build()
        with self.assertRaises(ValueError):
            await probe.snapshot(store, revision - 1)
        self.assertFalse(self.commands)
        event = await probe.snapshot(store, revision)
        record = json.loads(Path(event["path"]).read_text("utf-8"))
        self.assertEqual(record["status"], "matched")
        self.assertEqual(record["bin_sha256"], record["flash_sha256"])
        self.assertFalse(record["behavior_verified"])
        with patch("claw2.probe.inspect_target", side_effect=ConnectionRefusedError):
            blocked = await probe.snapshot(store, revision)
        self.assertEqual(blocked["status"], "blocked")
        self.assertNotEqual(event["path"], blocked["path"])
        (project / "src/main.cpp").write_text("// changed", "utf-8")
        with self.assertRaises(ValueError):
            await probe.snapshot(store, revision)
