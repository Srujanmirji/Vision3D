param([string]$PythonExecutable)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent

function Invoke-Checked([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with code $LASTEXITCODE." }
}

if (-not $PythonExecutable) {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $PythonExecutable = 'py.exe'
        $pythonArgs = @('-3.13')
    } else {
        $PythonExecutable = 'python.exe'
        $pythonArgs = @()
    }
} else {
    $pythonArgs = @()
}

if ((& node.exe --version) -notmatch '^v24\.') { throw 'Install Node.js 24 and reopen PowerShell.' }
Get-Command corepack.cmd -ErrorAction Stop | Out-Null

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Invoke-Checked $PythonExecutable ($pythonArgs + @('-c', 'import sys; sys.exit(sys.version_info[:2] != (3, 13))'))
    Invoke-Checked $PythonExecutable ($pythonArgs + @('-m', 'venv', (Join-Path $root '.venv')))
}
Invoke-Checked $python @('-c', 'import sys; sys.exit(sys.version_info[:2] != (3, 13))')
Invoke-Checked $python @('-m', 'pip', 'install', '-r', (Join-Path $root 'backend\requirements-dev.txt'))

$backendEnv = Join-Path $root 'backend\.env'
$frontendEnv = Join-Path $root 'frontend\.env.local'
if (-not (Test-Path -LiteralPath $backendEnv)) {
    Copy-Item -LiteralPath (Join-Path $root 'backend\.env.example') -Destination $backendEnv
}
if (-not (Test-Path -LiteralPath $frontendEnv)) {
    Copy-Item -LiteralPath (Join-Path $root 'frontend\.env.example') -Destination $frontendEnv
}

Push-Location (Join-Path $root 'frontend')
try {
    Invoke-Checked 'corepack.cmd' @('pnpm', 'install', '--frozen-lockfile')
    Invoke-Checked 'corepack.cmd' @('pnpm', 'build')
} finally {
    Pop-Location
}
if (-not (Test-Path -LiteralPath (Join-Path $root 'frontend\.next\BUILD_ID') -PathType Leaf)) {
    throw 'The frontend build did not produce a Next.js BUILD_ID.'
}

Write-Host 'Vision3D is built. Start it with node scripts/start-local.mjs.'
