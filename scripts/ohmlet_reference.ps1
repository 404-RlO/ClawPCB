param(
    [ValidateSet('Setup', 'Verify', 'Preview', 'Status')]
    [string]$Action = 'Status',
    [ValidateRange(1024, 65535)]
    [int]$Port = 4173
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$lock = Get-Content -LiteralPath (Join-Path $projectRoot 'integrations/ohmlet-reference/upstream-lock.json') -Raw | ConvertFrom-Json
$referenceRoot = Join-Path $projectRoot '.local/references/ohmlet'
$toolchainRoot = Join-Path $projectRoot '.local/toolchains'
$runtimeRoot = Join-Path $toolchainRoot ('node-' + $lock.node.version + '-win-x64')
$node = Join-Path $runtimeRoot 'node.exe'
$npmCli = Join-Path $runtimeRoot 'node_modules/npm/bin/npm-cli.js'
$savedPath = $env:Path

function Assert-Hash {
    param([string]$Filename, [string]$Expected)
    if (-not (Test-Path -LiteralPath $Filename -PathType Leaf)) {
        throw "Missing required file: $Filename"
    }
    if ((Get-FileHash -LiteralPath $Filename -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected) {
        throw "SHA-256 mismatch: $Filename"
    }
}

function Assert-Reference {
    if (-not (Test-Path -LiteralPath (Join-Path $referenceRoot '.git'))) {
        throw 'Run scripts/ohmlet_reference.ps1 -Action Setup first.'
    }
    $head = & git -C $referenceRoot rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $head -ne $lock.commit) { throw 'Upstream commit differs from upstream-lock.json; no files were reset.' }
    $origin = & git -C $referenceRoot remote get-url origin
    if ($LASTEXITCODE -ne 0 -or $origin -ne $lock.repository) { throw 'Unexpected upstream remote.' }
    $dirty = & git -C $referenceRoot status --porcelain
    if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Upstream checkout has changes; preserve them before continuing.' }
    Assert-Hash (Join-Path $referenceRoot 'package-lock.json') $lock.package_lock_sha256
    Assert-Hash (Join-Path $referenceRoot 'LICENSE') $lock.license_sha256
    if (-not (Test-Path -LiteralPath $node)) { throw 'Pinned Node runtime missing; run Setup.' }
    $version = & $node --version
    if ($LASTEXITCODE -ne 0 -or $version -ne $lock.node.version) { throw 'Unexpected Node runtime version.' }
}

try {
    if ($Action -eq 'Setup') {
        New-Item -ItemType Directory -Path (Split-Path -Parent $referenceRoot) -Force | Out-Null
        if (-not (Test-Path -LiteralPath $referenceRoot)) {
            & git clone --no-checkout $lock.repository $referenceRoot
            if ($LASTEXITCODE -ne 0) { throw 'Clone failed.' }
            & git -C $referenceRoot checkout --detach $lock.commit
            if ($LASTEXITCODE -ne 0) { throw 'Pinned checkout failed.' }
        }
        if (-not (Test-Path -LiteralPath $node)) {
            New-Item -ItemType Directory -Path $toolchainRoot -Force | Out-Null
            $archive = Join-Path $toolchainRoot $lock.node.archive
            if (-not (Test-Path -LiteralPath $archive)) {
                Invoke-WebRequest -Uri $lock.node.url -OutFile $archive -UseBasicParsing
            }
            Assert-Hash $archive $lock.node.sha256
            if (Test-Path -LiteralPath $runtimeRoot) { throw 'Incomplete runtime directory exists; inspect it before installing.' }
            Expand-Archive -LiteralPath $archive -DestinationPath $toolchainRoot
        }
    }
    Assert-Reference
    $env:Path = $runtimeRoot + [IO.Path]::PathSeparator + $savedPath
    Push-Location -LiteralPath $referenceRoot
    try {
        if ($Action -eq 'Setup') {
            & $node $npmCli ci --no-audit --no-fund
            if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
            Assert-Reference
        } elseif ($Action -eq 'Verify') {
            $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
            $runDirectory = Join-Path $projectRoot ('.local/ohmlet-reproduction/' + $stamp)
            New-Item -ItemType Directory -Path $runDirectory | Out-Null
            $checks = @()
            # Run every upstream test. Isolate timing-sensitive routing tests in
            # their own process; keep their original 500ms/800ms assertions.
            $specifications = @(
                @{ name = 'test-routing'; arguments = @('run', 'test', '--', 'tests/wire-router.test.ts', '--fileParallelism=false') },
                @{ name = 'test-rest'; arguments = @('run', 'test', '--', '--exclude', 'tests/wire-router.test.ts', '--fileParallelism=false') },
                @{ name = 'typecheck'; arguments = @('run', 'typecheck') },
                @{ name = 'build'; arguments = @('run', 'build') }
            )
            foreach ($specification in $specifications) {
                $log = Join-Path $runDirectory ($specification.name + '.log')
                $npmArguments = $specification.arguments
                & $node $npmCli @npmArguments *> $log
                $code = $LASTEXITCODE
                Get-Content -LiteralPath $log -Tail 12
                $checks += @{ command = ('npm ' + ($npmArguments -join ' ')); exit_code = $code; log = $log }
            }
            $dirty = & git status --porcelain
            $report = @{
                commit = $lock.commit; node = $lock.node.version; checks = $checks
                upstream_unchanged = (-not [bool]$dirty); graphical_acceptance = 'pending_user'
                ai_api = 'not_invoked'; hardware_claw_integration = 'not_implemented'
                status = $(if (@($checks | Where-Object { $_.exit_code -ne 0 }).Count -or $dirty) { 'failed' } else { 'passed' })
            }
            $report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $runDirectory 'report.json') -Encoding utf8
            if (@($checks | Where-Object { $_.exit_code -ne 0 }).Count -or $dirty) { throw "Verification failed; see $runDirectory" }
            Write-Host "Verification passed: $runDirectory"
        } elseif ($Action -eq 'Preview') {
            if (-not (Test-Path -LiteralPath 'dist/index.html')) { throw 'Run Verify to build the preview first.' }
            Write-Host "ohmlet reference: http://127.0.0.1:$Port (Ctrl+C to stop)"
            & $node (Join-Path $referenceRoot 'node_modules/vite/bin/vite.js') preview --host 127.0.0.1 --port $Port --strictPort
            if ($LASTEXITCODE -ne 0) { throw 'Preview stopped with an error; check whether the port is occupied.' }
        } else {
            @{ repository = $lock.repository; commit = $lock.commit; path = $referenceRoot; node = $node; built = (Test-Path -LiteralPath 'dist/index.html') } | ConvertTo-Json
        }
    } finally { Pop-Location }
} finally { $env:Path = $savedPath }
