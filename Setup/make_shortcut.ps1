# Creates "Medical Records Uploader.lnk" in the project folder.
# The shortcut starts the program with the exact pythonw.exe that has the
# program's packages (selenium, pytesseract, pdf2image, Pillow), with no
# console window. Run this again after Python is reinstalled or updated to a
# new version: double-click Setup\make_shortcut.bat.

$ErrorActionPreference = "Stop"
$root   = Split-Path -Parent $PSScriptRoot
$script = Join-Path $root "app\medical_records_uploader.py"
$check  = "import sys, selenium, pytesseract, pdf2image, PIL; print(sys.executable)"

# Find a Python that can import every package the program needs.
$python = $null
foreach ($cmd in @("python", "py")) {
    try {
        $out = & $cmd -c $check 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { $python = ($out | Select-Object -Last 1).Trim(); break }
    } catch { }
}
if (-not $python) {
    Write-Host "No Python with the program's packages was found. Run Setup\setup.bat first." -ForegroundColor Red
    exit 1
}
$pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) {
    Write-Host "Found $python, but there is no pythonw.exe next to it." -ForegroundColor Red
    exit 1
}

$link = Join-Path $root "Medical Records Uploader.lnk"
$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($link)
$sc.TargetPath       = $pythonw
$sc.Arguments        = '"' + $script + '"'
$sc.WorkingDirectory = Join-Path $root "app"
$sc.IconLocation     = "$pythonw,0"
$sc.Description      = "Medical Records Uploader (SIS Complete)"
$sc.Save()

Write-Host "Shortcut created: $link"
Write-Host "It starts:        $pythonw"
Write-Host "To pin it: right-click the shortcut > Show more options > Pin to taskbar (or Pin to Start)."
