"""Real compiler matrix with isolated scaffolds; no model, user confirmations or simulator."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.environment import ROOT
from claw2.platformio import PROFILES, profile, project_configuration, outputs, esp_hook, LIBRARIES
from claw2.build_profile import MINIMAL_PROJECT, DEFAULT_MAIN
from claw2.firmware import Firmware
from claw2.projects import ProjectFiles


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--board", action="append", choices=sorted(PROFILES))
    arguments = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    directory = ROOT / ".local/platformio-checks" / stamp
    directory.mkdir(parents=True)
    report = {"scope": "isolated compiler fixtures; no model, confirmations, simulation or physical hardware", "boards": []}
    for board in arguments.board or PROFILES:
        build = profile(board)
        project = directory / "projects" / board
        project.mkdir(parents=True)
        artifacts = outputs(build)
        files = {"hardware.json": json.dumps({"board": board, "build": build}), "platformio.ini": project_configuration(build),
                 "claw-libraries.ini": LIBRARIES, "diagram.json": "{}",
                 "wokwi.toml": '[wokwi]\nversion=1\nfirmware="' + artifacts["firmware"] + '"\nelf="' + artifacts["elf"] + '"\n'}
        if build["framework"] == "espidf":
            files.update({"CMakeLists.txt": MINIMAL_PROJECT, "main/CMakeLists.txt": DEFAULT_MAIN,
                          "main/main.c": '#include "freertos/FreeRTOS.h"\n#include "freertos/task.h"\nvoid app_main(void) { while (1) vTaskDelay(pdMS_TO_TICKS(1000)); }\n',
                          "sdkconfig.defaults": 'CONFIG_IDF_TARGET="' + build["target"] + '"\n', "claw_platformio.py": esp_hook()})
        else:
            files["src/main.cpp"] = '#include <Arduino.h>\nvoid setup() {}\nvoid loop() { delay(1000); }\n'
        for name, text in files.items():
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8")
        run = project / ".run"
        run.mkdir()
        def emit(kind, **data):
            with (run / "events.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"event": kind, **data}, ensure_ascii=False) + "\n")
        print("START " + board, flush=True)
        compiler = Firmware(ProjectFiles(project, run), emit)
        try:
            result = await compiler.build()
            if result["exit_code"] == 0:
                compiler.restore_build()
                result["cache_reuse_verified"] = True
                result["artifacts"] = compiler.build_artifacts(compiler.artifact_hashes())
        except Exception as exc:
            result = {"exit_code": None, "error": str(exc) or type(exc).__name__, "type": type(exc).__name__}
        result.update(board=board, project=str(project), events=str(run / "events.jsonl"))
        report["boards"].append(result)
        (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
        print(json.dumps({k: result.get(k) for k in ("board", "exit_code", "seconds", "error")}, ensure_ascii=False), flush=True)
    print("REPORT " + str(directory / "report.json"), flush=True)
    return 0 if all(r["exit_code"] == 0 for r in report["boards"]) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
