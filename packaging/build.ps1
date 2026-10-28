# Сборка установщика: powershell -ExecutionPolicy Bypass -File packaging\build.ps1
# Нужны: Python с зависимостями из requirements.txt, PyInstaller, Inno Setup 6, Android SDK и ключ подписи.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot

# приложение для телефона: release-сборка, подписанная ключом из android\keystore.properties
if (-not $env:JAVA_HOME) { $env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr" }
Push-Location "$root\android"
.\gradlew.bat assembleRelease
Pop-Location

python -m PyInstaller "$root\packaging\tracklet.spec" --noconfirm --distpath "$root\dist" --workpath "$root\build\pyinstaller"

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 не найден" }

& $iscc "$root\packaging\tracklet.iss"
