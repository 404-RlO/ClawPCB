"""Trusted PlatformIO/SCons hook, copied into confirmed ESP-IDF projects."""
Import("env")  # noqa: F821 -- provided by PlatformIO
from pathlib import Path
import os
import subprocess


def merge_firmware(source, target, env):
    board = env.BoardConfig()
    package = env.PioPlatform().get_package_dir("tool-esptool") or env.PioPlatform().get_package_dir("tool-esptoolpy")
    if not package:
        raise RuntimeError("PlatformIO esptool package is missing")
    executable = Path(package) / ("esptool.exe" if os.name == "nt" else "esptool")
    script = Path(package) / "esptool.py"
    launcher = [str(executable)] if executable.is_file() else [env.subst("$PYTHONEXE"), str(script)]
    command = launcher + ["--chip", board.get("build.mcu"), "merge-bin",
               "-o", str(Path(env.subst("$BUILD_DIR")) / "firmware.merged.bin"),
               "--flash-mode", board.get("build.flash_mode", "dio"),
               "--flash-size", board.get("upload.flash_size", "4MB")]
    images = list(env.get("FLASH_EXTRA_IMAGES", [])) + [(env.subst("$ESP32_APP_OFFSET"), str(target[0]))]
    for offset, filename in images:
        command += [str(offset) if isinstance(offset, str) else hex(offset), env.subst(str(filename))]
    subprocess.run(command, check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)


env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", merge_firmware)  # noqa: F821
