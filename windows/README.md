# Build the Windows installer

Use a Windows x64 machine with Python 3.13 and Inno Setup 6. The release build used Python 3.13.14, PyInstaller 6.22.3 and Inno Setup 6.7.4. Run these commands from the repository root in PowerShell. Adjust the path to your Inno Setup compiler as needed.

```powershell
py -3.13 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install --only-binary=:all: -r requirements.txt pyinstaller==6.22.3
$compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
& $python .\windows\build.py --compiler $compiler --output .\build
```

Use a fresh output directory for each build. The script copies the six app modules and the desktop entry point to staging, runs offline tests, builds the icon, collects the runtime and downloads the Qt license texts from the matching upstream tag. A self-test exercises Qt, QR generation and Windows encryption with synthetic data. The output includes `CodexAlertsSetup.exe` and `CodexAlertsSetup.exe.sha256`.

Setup installs the application in `%LOCALAPPDATA%\Programs\CodexQuotaAlert`. The installed executable supports `--self-test` for an offline check and `--check` for a read-only check of Codex usage. Both return an exit code. The scheduled task uses `--watch`. Only the app checks quotas, and the installer leaves settings in the separate data directory.

To validate installation without replacing the normal task, compile a separate test installer using the same build directory.

```powershell
$stage = (Resolve-Path .\build).Path
& $compiler "/DBuildDir=$stage" /DSmokeTest .\windows\setup.iss
```

Install `PackagingTest.exe` without opening the settings window. Its separate **Codex Alerts Packaging Test** task runs only the offline self-test. Check its result, then remove the test install in Windows Settings.

For a release, review the staged content and verify its checksum. Publish only the setup executable and checksum as GitHub Release assets. Keep local build files, user settings and logs private.
