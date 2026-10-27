"""Real local compile without spending model tokens; does not start Wokwi."""
import asyncio
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from claw2.agent import run_build_task


async def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "button_led"
    result = await run_build_task(name, preview=False, sink=lambda event: print(json.dumps(event, ensure_ascii=False), flush=True))
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
