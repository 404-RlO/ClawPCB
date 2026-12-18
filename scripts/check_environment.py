"""Read-only checks: dependencies and decryptability, no model or simulation request."""
import json
from pathlib import Path
import sys
import tomllib
import importlib.util
import subprocess
from deepseek_credentials import load_deepseek_api_key
from environment import ROOT, configuration, vscode
sys.path.insert(0, str(ROOT))
from claw2.platformio import runtime_settings, CORE_VERSION
from claw2.processes import child_environment

def main():
    settings = configuration()
    pio = runtime_settings()
    try:
        pio_version = subprocess.run([pio["python"], "-m", "platformio", "--version"], env=child_environment(),
            capture_output=True, text=True, timeout=30, creationflags=0x08000000 if sys.platform == "win32" else 0)
        pio_ready = pio_version.returncode == 0 and "version " + CORE_VERSION in pio_version.stdout
    except (OSError, subprocess.TimeoutExpired):
        pio_ready = False
    try:
        credential_ready = bool(load_deepseek_api_key())
    except (RuntimeError, OSError):
        credential_ready = False
    mcp = tomllib.loads((ROOT / ".codex/config.toml").read_text("utf-8"))["mcp_servers"]["deepseek_delegate"]
    process = vscode(["--list-extensions", "--show-versions"])
    installed = {line.lower().split("@", 1)[0] for line in process.stdout.splitlines()}
    checks = {
        "deepseek_key_decryptable": credential_ready,
        "deepseek_mcp_node_exists": Path(mcp["command"]).is_file(),
        "deepseek_mcp_launcher_exists": Path(mcp["args"][0]).is_file(),
        "python_ready": sys.version_info >= (3, 11) and Path(settings["python"]).is_file(),
        "vscode_ready": process.returncode == 0,
        "official_wokwi_installed": settings["vscode"]["wokwi_extension"] in installed,
        "project2_bridge_installed": settings["vscode"]["bridge_extension"] in installed,
        "platformio_python_exists": Path(pio["python"]).is_file(),
        "platformio_core_ready": pio_ready,
        "langchain_available": importlib.util.find_spec("langchain") is not None,
        "deepseek_integration_available": importlib.util.find_spec("langchain_deepseek") is not None,
        "agent_panel_installed": "hardware-claw2.agent-panel" in installed,
    }
    report = {"checks": checks, "all_ready": all(checks.values()),
              "scope": "local environment only; no model/compile/simulation request", "main_agent_implemented": (ROOT / "claw2/agent.py").is_file()}
    output = ROOT / ".local/environment-report.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["all_ready"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
