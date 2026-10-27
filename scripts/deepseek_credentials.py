"""Reuse the current user's encrypted DS credential; never print the returned key."""
import os
from pathlib import Path
import re
import subprocess
if __package__:
    from .environment import configuration
else:
    from environment import configuration

def load_deepseek_api_key():
    if "DEEPSEEK_API_KEY" in os.environ:
        value = os.environ["DEEPSEEK_API_KEY"]
    else:
        settings = configuration()["deepseek"]
        key_file = Path(settings["key_file"])
        if not key_file.is_file():
            raise RuntimeError("DeepSeek encrypted credential is missing")
        command = ("$ErrorActionPreference='Stop'; "
                   "$secure=(Get-Content -LiteralPath $env:HARDWARE_CLAW2_KEY_FILE -Raw).Trim() | ConvertTo-SecureString; "
                   "$credential=[System.Management.Automation.PSCredential]::new('deepseek',$secure); "
                   "[Console]::Out.Write($credential.GetNetworkCredential().Password)")
        process = subprocess.run([settings["powershell"], "-NoProfile", "-NonInteractive", "-Command", command],
                                 env={**os.environ, "HARDWARE_CLAW2_KEY_FILE": str(key_file)},
                                 capture_output=True, text=True, encoding="utf-8", timeout=15,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        if process.returncode:
            raise RuntimeError("Cannot unlock DeepSeek credential for this Windows user")
        value = process.stdout.strip()
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]+", value):
        raise RuntimeError("DeepSeek credential is empty or has an unexpected format")
    return value
