# Builds the Windows release of Daedalus:
#   build\out\DaedalusSetup-<version>.exe   the installer (per-user by default, no admin; all-users optional)
#   build\out\Daedalus-<version>-win64.zip  the same files as a portable folder
# Layout installed (and zipped):
#   Daedalus.exe / Daedalus-cli.exe   launchers (runtime\pythonw.exe -m daedalus ...) with the icon and version
#   runtime\                          Python 3.11 with every requirement installed (a relocatable python.org build)
#   daedalus\  requirements*.txt  install.ps1  LICENSE  README.md  daedalus.ico  .update\build.json
# The in-app updater keeps working: it swaps the daedalus folder and pip-installs new requirements into runtime.
#
# Run on Windows 10/11 x64 with internet:   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
#   -Version 3.0.44   (default: daedalus\__init__.py)    -SkipInstaller   (folder + zip only)
#   -PythonVersion 3.11.9                                  -Keep            (reuse the downloaded runtime)
# Needs Inno Setup 6 for the installer (winget install JRSoftware.InnoSetup; GitHub's Windows runners have it).
param(
    [string]$Version = "",
    [string]$PythonVersion = "3.11.9",
    [switch]$SkipInstaller,
    [switch]$Keep
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
if (-not $Version) {
    $Version = ([regex]'__version__\s*=\s*"([^"]+)"').Match((Get-Content daedalus\__init__.py -Raw)).Groups[1].Value
}
if ($Version -notmatch '^\d+\.\d+\.\d+') { throw "Bad version '$Version'" }
$Build = Join-Path $Root "build"
$Stage = Join-Path $Build "Daedalus"
$Out = Join-Path $Build "out"
$Runtime = Join-Path $Stage "runtime"
$Py = Join-Path $Runtime "python.exe"
function Step($m) { Write-Host ""; Write-Host "== $m" -ForegroundColor Cyan }

Step "Daedalus $Version - staging in $Stage"
New-Item -ItemType Directory -Force -Path $Build, $Out | Out-Null
if (Test-Path $Stage) {
    if ($Keep -and (Test-Path $Py)) {
        Get-ChildItem $Stage -Force | Where-Object { $_.Name -ne "runtime" } | Remove-Item -Recurse -Force
    } else { Remove-Item -Recurse -Force $Stage }
}
New-Item -ItemType Directory -Force -Path $Stage | Out-Null

# ------------------------------------------------------------------ Python runtime
if (-not (Test-Path $Py)) {
    Step "Python $PythonVersion (python.org's relocatable NuGet build)"
    $pkg = Join-Path $Build "python-$PythonVersion.zip"
    if (-not (Test-Path $pkg)) {
        Invoke-WebRequest -UseBasicParsing -Uri "https://www.nuget.org/api/v2/package/python/$PythonVersion" -OutFile $pkg
    }
    $tmp = Join-Path $Build "python-unpack"
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
    Expand-Archive -Path $pkg -DestinationPath $tmp
    Move-Item (Join-Path $tmp "tools") $Runtime
    Remove-Item -Recurse -Force $tmp
}
$env:PYTHONNOUSERSITE = "1"
$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
& $Py -m ensurepip --upgrade | Out-Null
& $Py -m pip install -q --upgrade pip
if ($LASTEXITCODE) { throw "pip upgrade failed" }

Step "Packages (requirements.txt)"
& $Py -m pip install --no-warn-script-location --only-binary=:all: -r requirements.txt
if ($LASTEXITCODE) { throw "Installing requirements failed" }
Step "Optional packages (requirements-optional.txt - failures are fine)"
& $Py -m pip install --no-warn-script-location --only-binary=:all: -r requirements-optional.txt
if ($LASTEXITCODE) { Write-Host "  some optional packages didn't install" -ForegroundColor Yellow }

# ------------------------------------------------------------------ the app
Step "App files"
$files = git ls-files daedalus requirements.txt requirements-optional.txt LICENSE README.md install.ps1 install.bat docs
if (-not $files) { throw "git ls-files found nothing - build from a git checkout" }
foreach ($f in $files) {
    if ($f -match '(^|/)(__pycache__|tests?)/') { continue }
    $dst = Join-Path $Stage $f
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    Copy-Item -LiteralPath (Join-Path $Root $f) -Destination $dst
}
Copy-Item packaging\daedalus.ico (Join-Path $Stage "daedalus.ico")
# python -m daedalus from anywhere: the install folder is on the runtime's path
$site = & $Py -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
Set-Content -Encoding ascii -Path (Join-Path $site "daedalus-app.pth") -Value "..\..\.."
$commit = (git rev-parse HEAD).Trim()
New-Item -ItemType Directory -Force -Path (Join-Path $Stage ".update") | Out-Null
@{ version = $Version; commit = $commit; at = [int][double]::Parse((Get-Date -UFormat %s)); kind = "installer" } |
    ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $Stage ".update\build.json")

Step "Precompiling (faster first start)"
& $Py -m compileall -q -j 0 (Join-Path $Stage "daedalus") | Out-Null
& $Py -m compileall -q -j 0 $site | Out-Null

# ------------------------------------------------------------------ launchers
Step "Launchers (Daedalus.exe, Daedalus-cli.exe)"
$zig = Join-Path $Build "zig"
if (-not (Test-Path (Join-Path $zig "ziglang"))) {
    & $Py -m pip install -q --target $zig ziglang
    if ($LASTEXITCODE) { throw "Couldn't get the zig compiler" }
}
$v = $Version.Split(".")[0..2]
$rc = (Get-Content packaging\launcher.rc.in -Raw).Replace("@VER_COMMA@", ($v -join ",")).Replace("@VER@", $Version)
$rcPath = Join-Path $Build "launcher.rc"
Set-Content -Encoding ascii -Path $rcPath -Value $rc
Copy-Item packaging\daedalus.ico (Join-Path $Build "daedalus.ico") -Force
Copy-Item packaging\launcher.c (Join-Path $Build "launcher.c") -Force
Push-Location $Build
try {
    $env:PYTHONPATH = $zig
    & $Py -m ziglang cc -target x86_64-windows-gnu -municode -Os -s launcher.c launcher.rc -lshlwapi `
        "-Wl,--subsystem,windows" -o (Join-Path $Stage "Daedalus.exe")
    if ($LASTEXITCODE) { throw "Building Daedalus.exe failed" }
    & $Py -m ziglang cc -target x86_64-windows-gnu -municode -Os -s -DDAEDALUS_CONSOLE launcher.c launcher.rc -lshlwapi `
        -o (Join-Path $Stage "Daedalus-cli.exe")
    if ($LASTEXITCODE) { throw "Building Daedalus-cli.exe failed" }
} finally { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue; Pop-Location }

# ------------------------------------------------------------------ check it works
Step "Smoke test"
$env:QT_QPA_PLATFORM = "offscreen"
& $Py -c @"
import daedalus, build123d, OCP, PySide6, vtk, gmsh, mujoco, numba, scipy, skfem, ezdxf, openpyxl, shapely, reportlab
from daedalus.core.document import Document
from daedalus.ai.tools import ToolExecutor
d = Document(); ex = ToolExecutor(d)
assert not ex.run('add_sketch', {'plane': 'XY', 'entities': [{'type': 'rect', 'x': 0, 'y': 0, 'w': 20, 'h': 10}]})[1]
assert not ex.run('add_extrude', {'sketch': 'Sketch1', 'depth': 5})[1]
assert abs(d.mass_properties()['volume_mm3'] - 1000) < 1e-6, d.mass_properties()
print('runtime OK - Daedalus', daedalus.__version__)
"@
if ($LASTEXITCODE) { throw "Smoke test failed" }
& (Join-Path $Stage "Daedalus-cli.exe") --check --python-only
Remove-Item Env:QT_QPA_PLATFORM

# ------------------------------------------------------------------ zip + installer
$zip = Join-Path $Out "Daedalus-$Version-win64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Step "Portable zip"
$sevenZip = Get-Command 7z -ErrorAction SilentlyContinue
if ($sevenZip) { & 7z a -tzip -mx=7 $zip (Join-Path $Build "Daedalus") | Out-Null }
else { Compress-Archive -Path $Stage -DestinationPath $zip -CompressionLevel Optimal }

if (-not $SkipInstaller) {
    Step "Installer (Inno Setup)"
    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 not found - winget install JRSoftware.InnoSetup, or use -SkipInstaller" }
    & $iscc /Q "/DAppVersion=$Version" "/DSource=$Stage" "/O$Out" packaging\daedalus.iss
    if ($LASTEXITCODE) { throw "Inno Setup failed" }
}
Step "Done"
Get-ChildItem $Out | ForEach-Object { "{0,-40} {1,8:N0} MB" -f $_.Name, ($_.Length / 1MB) }
