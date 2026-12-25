# Windows package of the flash tool: runs ON WINDOWS (GitHub Actions job `windows` of .github/workflows/flashtool-build.yml, or a Windows PC).
# Builds the UNSIGNED PyInstaller one-folder app, collects the licence texts, smoke-tests the packaged GUI (--self-test) and the packaged helper
# (a SIMULATED card = a regular file, through the real stdio protocol - no disk is enumerated or opened), compiles the Inno Setup installer and
# installs it into a scratch directory (current-user mode, no administrator rights needed), checks the installed files and uninstalls again.
# Nothing is signed and nothing touches a real disk; the signing option is a later, owner-controlled step (docs/FLASH_TOOL.md section 7).
# Usage: powershell -File flashtool\packaging\windows\build.ps1        Output: build\flashtool-windows\hifi-bridge-flash-<version>-windows-x64-setup.exe (+ .sha256)
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$Out = Join-Path $Repo 'build\flashtool-windows'
$env:PYTHONPATH = ''
$env:HIFI_REPO = $Repo
$Version = (python -c "import sys; sys.path.insert(0, r'$Repo\flashtool'); import hififlash; print(hififlash.__version__)").Trim()
if (-not $Version) { throw 'cannot read the version' }
if (Test-Path $Out) { Remove-Item -Recurse -Force $Out }
New-Item -ItemType Directory -Force -Path $Out | Out-Null

function Run($exe, [string[]]$a) { & $exe @a; if ($LASTEXITCODE -ne 0) { throw "$exe $($a -join ' ') failed ($LASTEXITCODE)" } }

Write-Host '### pyinstaller (one-folder)'
Run 'pyinstaller' @('--noconfirm', '--clean', '--log-level', 'WARN', '--distpath', "$Out\dist", '--workpath', "$Out\work", "$Repo\flashtool\packaging\hifi-bridge-flash.spec")
$App = "$Out\dist\hifi-bridge-flash"
foreach ($f in 'hifi-bridge-flash.exe', 'hififlash-helper.exe') { if (-not (Test-Path "$App\$f")) { throw "$f missing" } }

Write-Host '### licences'
Run 'python' @("$Repo\flashtool\packaging\collect_licenses.py", "$App\licenses")
foreach ($f in 'LGPL-3.0.txt', 'GPL-3.0.txt', 'THIRD_PARTY_NOTICES.txt', 'LICENSE-hifi-bridge.txt') { if ((Get-Item "$App\licenses\$f").Length -eq 0) { throw "$f empty" } }
if (-not (Select-String -Path "$App\licenses\THIRD_PARTY_NOTICES.txt" -Pattern 'LGPL-3.0' -Quiet)) { throw 'LGPL notice missing' }
if (-not (Get-ChildItem "$App\_internal\PySide6" -Filter 'Qt6Core.dll' -Recurse)) { throw 'Qt6Core.dll must stay a separate DLL (LGPL)' }

Write-Host '### smoke test: GUI (offscreen self-test)'
$env:QT_QPA_PLATFORM = 'offscreen'
$p = Start-Process -FilePath "$App\hifi-bridge-flash.exe" -ArgumentList '--self-test', '--lang', 'de' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "GUI self-test exit code $($p.ExitCode)" }

Write-Host '### smoke test: helper (simulated card, real protocol)'
# the helper's manifest says requireAdministrator: GitHub runners are administrators, so it starts; it is only asked to --version here.
& "$App\hififlash-helper.exe" --version
if ($LASTEXITCODE -ne 0) { throw 'helper --version failed' }
$Smoke = "$Out\smoke"; New-Item -ItemType Directory -Force -Path $Smoke | Out-Null
Run 'python' @("$Repo\flashtool\packaging\linux\smoke_helper.py", "$App\hififlash-helper.exe", $Smoke)
Remove-Item -Recurse -Force $Smoke

Write-Host '### Inno Setup installer (unsigned)'
$iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if (-not $iscc) { throw 'Inno Setup (ISCC.exe) not found on this machine' }
# the .iss reads ..\..\..\dist\hifi-bridge-flash: provide it where the script expects it
$Dist = Join-Path $Repo 'dist'
if (Test-Path $Dist) { Remove-Item -Recurse -Force $Dist }
New-Item -ItemType Directory -Force -Path $Dist | Out-Null
Copy-Item -Recurse $App "$Dist\hifi-bridge-flash"
Run $iscc @("/DAppVersion=$Version", "/O$Out", '/Qp', "$Repo\flashtool\packaging\windows\installer.iss")
Remove-Item -Recurse -Force $Dist
$Setup = Join-Path $Out "hifi-bridge-flash-$Version-windows-x64-setup.exe"
if (-not (Test-Path $Setup)) { throw "installer not produced: $Setup" }

Write-Host '### installer scratch test (current user, scratch directory)'
$Scratch = Join-Path $env:RUNNER_TEMP 'hifi-flash-install'
if (-not $env:RUNNER_TEMP) { $Scratch = Join-Path $env:TEMP 'hifi-flash-install' }
$ip = Start-Process -FilePath $Setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', "/DIR=$Scratch", '/NOICONS', '/TASKS=""' -Wait -PassThru
if ($ip.ExitCode -ne 0) { throw "installer exit code $($ip.ExitCode)" }
foreach ($f in 'hifi-bridge-flash.exe', 'hififlash-helper.exe', 'licenses\THIRD_PARTY_NOTICES.txt') { if (-not (Test-Path "$Scratch\$f")) { throw "installed file missing: $f" } }
$un = Get-ChildItem $Scratch -Filter 'unins*.exe' | Select-Object -First 1
$up = Start-Process -FilePath $un.FullName -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
if ($up.ExitCode -ne 0) { throw "uninstaller exit code $($up.ExitCode)" }

$h = (Get-FileHash -Algorithm SHA256 $Setup).Hash.ToLower()
Set-Content -Encoding ascii -NoNewline -Path "$Setup.sha256" -Value ("$h  " + (Split-Path $Setup -Leaf) + "`n")
Write-Host "package ok (UNSIGNED): $Setup  sha256 $h"
