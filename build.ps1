# Build installer\AITokenSaver_Setup.exe: icon -> PyInstaller -> Inno Setup.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python tools\make_icon.py
python -m PyInstaller --noconfirm --clean --windowed --name AITokenSaver --icon assets\app.ico `
    --exclude-module tkinter --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtQuick `
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtCharts --exclude-module PySide6.QtMultimedia `
    --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtSql --exclude-module PySide6.QtSvg `
    run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$iscc = (Get-ChildItem "$env:LOCALAPPDATA\Programs\Inno Setup*\ISCC.exe", "C:\Program Files*\Inno Setup*\ISCC.exe" `
    -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
if (-not $iscc) { throw "Inno Setup not found (winget install JRSoftware.InnoSetup)" }
& $iscc installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Get-Item installer\AITokenSaver_Setup.exe | Select-Object Name, @{n = "MB"; e = { [int]($_.Length / 1MB) } }
