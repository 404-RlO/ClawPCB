"""Portable launcher; machine location is outside the plugin, never credentials."""
import json
import os
from pathlib import Path
import sys


def main():
    locator = Path.home() / '.codex/hardware-claw2-location.json'
    location = os.environ.get('HARDWARE_CLAW2_ROOT')
    if not location and locator.is_file():
        location = json.loads(locator.read_text('utf-8'))['root']
    if not location:
        raise ValueError('请先运行project_claw2/scripts/install_codex_plugin.py，或设置HARDWARE_CLAW2_ROOT')
    root = Path(location).resolve()
    python = root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not (root / 'claw2/plugin_server.py').is_file() or not python.is_file():
        raise ValueError('project_claw2或其虚拟环境不存在，请更新本机插件定位配置')
    os.chdir(root)
    env = {k: v for k, v in os.environ.items() if not any(word in k.upper() for word in
           ('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN', 'CLI_TOKEN', 'LANGSMITH', 'LANGCHAIN_TRACING'))}
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8', LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false')
    os.execve(str(python), [str(python), '-u', '-m', 'claw2.plugin_server'], env)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('Hardware-CLAW启动失败：' + str(exc), file=sys.stderr)
        raise SystemExit(1)
