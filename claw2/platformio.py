"""Pinned build profiles shared by design, compiler, catalog and environment checks."""
import configparser
import copy
import os
from pathlib import Path
import re

from scripts.environment import ROOT, configuration

CORE_VERSION = "6.2.0"
ENVIRONMENT = "claw"
PICO_PLATFORM = "https://github.com/maxgerhardt/platform-raspberrypi.git#5d4561a05e3b212660ac6fdd3fbfb328d1988aa1"


def _profile(platform, board, framework, target, extension, **options):
    return dict(platform=platform, board=board, framework=framework, target=target,
                extension=extension, options=options)


PROFILES = {
    "wokwi-arduino-uno": _profile("platformio/atmelavr@5.3.0", "uno", "arduino", "atmega328p", "hex"),
    "wokwi-arduino-nano": _profile("platformio/atmelavr@5.3.0", "nanoatmega328new", "arduino", "atmega328p", "hex"),
    "wokwi-arduino-mega": _profile("platformio/atmelavr@5.3.0", "megaatmega2560", "arduino", "atmega2560", "hex"),
    "wokwi-attiny85": _profile("platformio/atmelavr@5.3.0", "attiny85", "arduino", "attiny85", "hex", **{"board_build.f_cpu": "8000000L"}),
    "board-st-nucleo-c031c6": _profile("platformio/ststm32@20.0.0", "nucleo_c031c6", "arduino", "stm32c031c6", "bin"),
    "board-st-nucleo-l031k6": _profile("platformio/ststm32@20.0.0", "nucleo_l031k6", "arduino", "stm32l031k6", "bin"),
    "board-stm32-bluepill": _profile("platformio/ststm32@20.0.0", "bluepill_f103c8", "arduino", "stm32f103c8", "bin"),
    "wokwi-pi-pico": _profile(PICO_PLATFORM, "pico", "arduino", "rp2040", "uf2", **{"board_build.core": "earlephilhower"}),
    "board-pi-pico-2": _profile(PICO_PLATFORM, "rpipico2", "arduino", "rp2350", "uf2", **{"board_build.core": "earlephilhower"}),
    "board-pi-pico-2w": _profile(PICO_PLATFORM, "rpipico2w", "arduino", "rp2350", "uf2", **{"board_build.core": "earlephilhower"}),
}
for _part, _board, _target in (
    ("board-esp32-devkit-c-v4", "esp32dev", "esp32"),
    ("board-esp32-s2-devkitm-1", "esp32-s2-saola-1", "esp32s2"),
    ("board-esp32-s3-devkitc-1", "esp32-s3-devkitc-1", "esp32s3"),
    ("board-esp32-c3-devkitm-1", "esp32-c3-devkitm-1", "esp32c3"),
    ("board-esp32-c6-devkitc-1", "esp32-c6-devkitc-1", "esp32c6"),
):
    PROFILES[_part] = _profile("platformio/espressif32@8.0.0", _board, "espidf", _target, "bin")


def profile(board):
    try:
        return copy.deepcopy(PROFILES[board])
    except (KeyError, TypeError) as exc:
        raise ValueError("此开发板尚无PlatformIO构建配置") from exc


def runtime_settings():
    settings = configuration().get("platformio", {})
    python = ROOT / ".local/platformio-venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    result = {"python": str(python), "core_dir": str(Path.home() / ".platformio"),
              "build_jobs": 4, "build_timeout": 3600, **settings}
    if type(result["build_jobs"]) is not int or not 1 <= result["build_jobs"] <= 16:
        raise ValueError("platformio.build_jobs须为1至16的整数")
    if type(result["build_timeout"]) is not int or not 60 <= result["build_timeout"] <= 7200:
        raise ValueError("platformio.build_timeout须为60至7200秒的整数")
    return result


def outputs(build):
    directory = ".pio/build/" + ENVIRONMENT + "/"
    firmware = "firmware.merged.bin" if build["framework"] == "espidf" else "firmware." + build["extension"]
    return {"firmware": directory + firmware, "elf": directory + "firmware.elf"}


def board_attributes(build):
    """Match Wokwi flash capacity to the pinned PlatformIO board manifest."""
    if build["framework"] != "espidf":
        return {}
    capacity = "8" if build["board"] in {"esp32-s3-devkitc-1", "esp32-c6-devkitc-1"} else "4"
    return {"flashSize": capacity}


def project_configuration(build):
    source = "main" if build["framework"] == "espidf" else "src"
    lines = ["; Managed by the confirmed hardware plan.", "[platformio]", "default_envs = " + ENVIRONMENT,
             "src_dir = " + source, "extra_configs = claw-libraries.ini", "", "[env:" + ENVIRONMENT + "]"]
    lines += [key + " = " + build[key] for key in ("platform", "board", "framework")]
    lines += [key + " = " + value for key, value in build["options"].items()]
    if build["framework"] == "espidf":
        lines += ["extra_scripts = post:claw_platformio.py"]
    return "\n".join(lines) + "\n"


LIBRARIES = "; Registry libraries only: owner/name@exact-version, one per line.\n[env:claw]\nlib_deps =\n"


def validate_libraries(content):
    """Allow library declarations without overriding locked board/build options."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(content)
        if parser.defaults() or parser.sections() != ["env:claw"] or set(parser["env:claw"]) != {"lib_deps"}:
            raise ValueError("库配置仅允许[env:claw]下的lib_deps")
        for line in parser["env:claw"]["lib_deps"].splitlines():
            if line.strip() and not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_. -]+@[0-9]+(?:\.[0-9]+){1,3}(?:[-+][A-Za-z0-9_.-]+)?", line.strip()):
                raise ValueError("库依赖须使用owner/name@精确版本；本地代码放入lib目录")
    except configparser.Error as exc:
        raise ValueError("库配置INI格式无效") from exc


def esp_hook():
    return Path(__file__).with_name("platformio_hook.py").read_text("utf-8")
