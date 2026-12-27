param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Desktop = $PSScriptRoot
$Dist = Join-Path $Desktop 'dist'
$Wheels = Join-Path $Desktop 'wheels'

New-Item -ItemType Directory -Force -Path $Dist, $Wheels | Out-Null
python -m pip install --disable-pip-version-check -r (Join-Path $Desktop 'requirements-desktop.txt')
python -m build --wheel --no-isolation --outdir $Wheels $Root
if ($LASTEXITCODE -ne 0) { throw 'Core wheel build failed.' }
python -m PyInstaller --clean --noconfirm (Join-Path $Desktop 'KimiQuant.spec') --distpath $Dist --workpath (Join-Path $Desktop 'build-extreme')
if ($LASTEXITCODE -ne 0) { throw 'Desktop build failed.' }

if (-not $SkipInstaller) {
    $Candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
    )
    $Iscc = $Candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $Iscc) {
        throw 'Inno Setup 6 was not found. Install it or use -SkipInstaller.'
    }
    & $Iscc (Join-Path $Desktop 'installer\KimiQuant.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Installer build failed.' }
}

Write-Host "BUILD_OK $Dist"
