param([string]$ProviderDirectory = (Join-Path $HOME 'vision3d-triposr'))

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$backendPython = Join-Path $root '.venv\Scripts\python.exe'
$backendEnv = Join-Path $root 'backend\.env'

function Invoke-Checked([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with code $LASTEXITCODE." }
}

if (-not (Test-Path -LiteralPath $backendPython) -or -not (Test-Path -LiteralPath $backendEnv)) {
    throw 'Run scripts/setup-windows.ps1 first.'
}
if (-not (Get-Command cl.exe -ErrorAction SilentlyContinue)) {
    throw 'Run this from Visual Studio Developer PowerShell with the x64 C++ build tools loaded.'
}
Invoke-Checked $backendPython @('-c', 'import platform; import sys; sys.exit(platform.machine().lower() not in ("amd64", "x86_64"))')

$ProviderDirectory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ProviderDirectory)
New-Item -ItemType Directory -Path $ProviderDirectory -Force | Out-Null
$source = Join-Path $ProviderDirectory 'TripoSR'
if (-not (Test-Path -LiteralPath (Join-Path $source '.git'))) {
    Invoke-Checked 'git.exe' @('clone', '-q', 'https://github.com/VAST-AI-Research/TripoSR.git', $source)
}
Invoke-Checked 'git.exe' @('-C', $source, 'checkout', '-q', '107cefd')

$python = Join-Path $ProviderDirectory 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Invoke-Checked $backendPython @('-m', 'venv', (Join-Path $ProviderDirectory 'venv'))
}
Invoke-Checked $python @('-m', 'pip', 'install', '--upgrade', 'pip')
Invoke-Checked $python @('-m', 'pip', 'install', '-r', (Join-Path $root 'backend\local_triposr\requirements.txt'))
$originalPath = $env:Path
try {
    $env:Path = "$(Split-Path -Parent $python);$originalPath"
    Invoke-Checked $python @('-m', 'pip', 'install', '--no-build-isolation', 'git+https://github.com/tatsy/torchmcubes.git@a9ac95aa329957ba646e7bb057f85fdfa77f38')
} finally {
    $env:Path = $originalPath
}
Invoke-Checked $python @('-c', 'import torch; import torchmcubes; import moderngl; moderngl.create_standalone_context(require=330).release()')
Invoke-Checked $python @('-c', 'import rembg; rembg.new_session("u2net"); from huggingface_hub import hf_hub_download; [hf_hub_download("stabilityai/TripoSR", name) for name in ("config.yaml", "model.ckpt")]')

$configuredPath = $ProviderDirectory.Replace('\', '/')
if (-not (Select-String -LiteralPath $backendEnv -Pattern '^\s*(?:export\s+)?LOCAL_TRIPOSR_HOME\s*=' -Quiet)) {
    Add-Content -LiteralPath $backendEnv -Encoding utf8 -Value ('{0}LOCAL_TRIPOSR_HOME="{1}"' -f "`n", $configuredPath)
} else {
    Write-Host "Existing LOCAL_TRIPOSR_HOME was kept. Installed model directory is $configuredPath."
}

Write-Host 'TripoSR dependencies and weights are installed. Restart Vision3D and generate a test GLB.'
