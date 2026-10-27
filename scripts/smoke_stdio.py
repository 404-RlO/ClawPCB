"""Exercise the same stdio backend as VS Code with a deliberately sparse PATH."""
import asyncio
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.environment import ROOT
from claw2.processes import child_environment, stop_tree


async def main():
    env = child_environment()
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", MSYSTEM="CLAW2_TEST_POLLUTED_PARENT",
               VIRTUAL_ENV="C:/claw2-test-not-an-idf-env", IDF_PATH="C:/claw2-test-wrong-idf")
    env["PATH"] = str(Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "System32")
    process = await asyncio.create_subprocess_exec(str(ROOT / ".venv/Scripts/python.exe"), "-u", "-m", "claw2.server",
        cwd=ROOT, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE, creationflags=0x08000000, limit=1024 * 1024)
    try:
        async with asyncio.timeout(90):
            ready = json.loads(await process.stdout.readline())
            assert ready["event"] == "ready", ready
            process.stdin.write(json.dumps({"id": "stdio-build-check", "command": "build", "project": "button_led", "preview": False}).encode() + b"\n")
            await process.stdin.drain()
            while line := await process.stdout.readline():
                event = json.loads(line)
                if event["event"] in {"environment_start", "environment_end", "build_start", "finished", "error"}:
                    print(json.dumps({k: v for k, v in event.items() if k not in {"build", "answer"}}, ensure_ascii=False), flush=True)
                if event["event"] == "finished":
                    destination = ROOT / ".local/stdio-smoke-report.json"
                    destination.write_text(json.dumps(event, ensure_ascii=False, indent=2), "utf-8")
                    return 0 if event["status"] == "completed" else 1
                if event["event"] == "error":
                    return 1
            return 1
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            await stop_tree(process)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
