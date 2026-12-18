"""Install a pinned, isolated PlatformIO runtime without changing Agent dependencies."""
import json
from pathlib import Path
import subprocess
import sys
import venv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.environment import ROOT, configuration
from claw2.platformio import runtime_settings, CORE_VERSION
from claw2.processes import child_environment


def main():
    settings = runtime_settings()
    python = Path(settings["python"])
    environment = python.parent.parent
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(environment)
    env = child_environment()
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    subprocess.run([str(python), "-m", "pip", "install", "-r", str(ROOT / "requirements-platformio.lock.txt")],
                   env=env, check=True, creationflags=0x08000000 if sys.platform == "win32" else 0)
    version = subprocess.run([str(python), "-m", "platformio", "--version"], env=env, check=True,
                             capture_output=True, text=True, creationflags=0x08000000 if sys.platform == "win32" else 0)
    if "version " + CORE_VERSION not in version.stdout:
        raise RuntimeError("Installed PlatformIO version does not match the lock")
    config = ROOT / "configs/environment.local.json"
    document = configuration()
    document["platformio"] = settings
    temporary = config.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), "utf-8")
    temporary.replace(config)
    print("PlatformIO " + CORE_VERSION + " ready; board toolchains are installed on first build.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
