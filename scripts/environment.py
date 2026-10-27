"""Machine configuration and VS Code process entry point; no task/Agent logic."""
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]

def configuration():
    return json.loads((ROOT / "configs/environment.local.json").read_text("utf-8"))

def vscode(arguments):
    settings = configuration()["vscode"]
    executable = Path(settings["executable"])
    cli = Path(settings["cli_script"])
    if not cli.is_file():
        candidates = sorted(executable.parent.glob("*/resources/app/out/cli.js"), key=lambda p: p.stat().st_mtime, reverse=True)
        cli = candidates[0] if candidates else cli
    if not executable.is_file() or not cli.is_file():
        raise RuntimeError("VS Code executable or CLI script is missing")
    env = {k: v for k, v in os.environ.items() if not any(x in k.upper() for x in ("API_KEY", "API_TOKEN", "ACCESS_TOKEN", "CLI_TOKEN"))}
    env["ELECTRON_RUN_AS_NODE"] = "1"
    return subprocess.run([str(executable), str(cli), *arguments], env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=30,
                          creationflags=subprocess.CREATE_NO_WINDOW)
