$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'

Write-Host "==> Checking Python environment..."
python --version

Write-Host "==> Installing/Updating PyInstaller..."
python -m pip install --upgrade pyinstaller

Write-Host "==> Preparing build arguments..."
$iconPath = Join-Path $PSScriptRoot "app.ico"
$args = @(
  "-m", "PyInstaller",
  "--noconfirm",
  "--clean",
  "--onefile",
  "--windowed",
  "--name", "LLMHardwareChecker"
)
if (Test-Path $iconPath) {
  Write-Host "Icon detected: $iconPath"
  $args += @("--icon", $iconPath)
} else {
  Write-Host "No app.ico found, using default icon."
}
$args += "llm_hardware_checker_gui.py"

Write-Host "==> Building GUI executable..."
python @args

Write-Host "==> Build completed"
Write-Host "Executable path: .\dist\LLMHardwareChecker.exe"
