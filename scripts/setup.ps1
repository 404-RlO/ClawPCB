$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    $configuration = Get-Content -LiteralPath 'configs/environment.local.json' -Raw | ConvertFrom-Json
    if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
        & $configuration.python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw '创建Python环境失败' }
    }
    & '.\.venv\Scripts\python.exe' -m pip install -r requirements.lock.txt
    if ($LASTEXITCODE -ne 0) { throw '安装依赖失败' }
    & '.\.venv\Scripts\python.exe' scripts/setup_platformio.py
    if ($LASTEXITCODE -ne 0) { throw '安装PlatformIO失败' }
    & '.\.venv\Scripts\python.exe' scripts/install_wokwi_bridge.py
    if ($LASTEXITCODE -ne 0) { throw '安装Wokwi桥接失败' }
    & '.\.venv\Scripts\python.exe' scripts/install_agent_panel.py
    if ($LASTEXITCODE -ne 0) { throw '安装Agent页面失败' }
    & '.\.venv\Scripts\python.exe' scripts/check_environment.py
    if ($LASTEXITCODE -ne 0) { throw '环境检查未通过，请查看.local/environment-report.json' }
    Write-Host '安装完成。在VS Code打开本目录，执行 Hardware-CLAW 2: 打开 Agent 页面。'
} finally { Pop-Location }
