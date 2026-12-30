"""Build from a clean 64-bit Windows virtual environment and a fresh staging directory."""

import argparse
import hashlib
from importlib.metadata import distribution
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP_FILES = ("codex_quota_alert.py", "services.py", "power.py", "design.py", "interface.py", "reset_alerts.py")


def notices(destination):
    destination.mkdir()
    shutil.copyfile(HERE / "ThirdParty.txt", destination / "Readme.txt")
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", destination / "Python.txt")
    for package in ("qrcode", "colorama", "pywin32", "pyinstaller"):
        dist = distribution(package)
        for file in dist.files:
            if ".dist-info/licenses/" not in str(file):
                continue
            relative = str(file).split(".dist-info/licenses/", 1)[1]
            target = destination / package / relative
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(dist.locate_file(file), target)
    for license_name in ("GPL-3.0-only", "LGPL-3.0-only"):
        url = f"https://raw.githubusercontent.com/qt/qtbase/v6.11.3/LICENSES/{license_name}.txt"
        with urlopen(url, timeout=60) as response:
            body = response.read()
        if b"GENERAL PUBLIC LICENSE" not in body.upper():
            raise ValueError("Unexpected Qt license response")
        (destination / (license_name + ".txt")).write_bytes(body)


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--compiler", required=True, type=Path, help="Inno Setup 6 ISCC.exe")
    args.add_argument("--output", required=True, type=Path, help="A new build directory")
    options = args.parse_args()
    if sys.platform != "win32" or struct.calcsize("P") != 8 or sys.prefix == sys.base_prefix:
        raise SystemExit("Use a dedicated Windows x64 Python virtual environment.")
    compiler = options.compiler.resolve(strict=True)
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    source = output / "source"
    source.mkdir()
    for filename in APP_FILES:
        shutil.copyfile(ROOT / filename, source / filename)
    shutil.copyfile(HERE / "desktop.py", source / "desktop.py")
    subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"], cwd=ROOT, check=True)
    icon = output / "alerts.ico"
    subprocess.run([sys.executable, "-c",
                    "from interface import configure_app; from design import artwork, BLUE; "
                    "app = configure_app(); assert artwork('pulse','white',128,BLUE).save('../alerts.ico','ICO')"],
                   cwd=source, check=True)
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir", "--windowed", "--noupx",
        "--log-level", "WARN", "--name", "CodexAlerts", "--icon", str(icon),
        "--distpath", str(output / "dist"), "--workpath", str(output / "work"),
        "--specpath", str(output), "--exclude-module", "tkinter", str(source / "desktop.py"),
    ], cwd=source, check=True)
    app = output / "dist" / "CodexAlerts"
    notices(app / "Licenses")
    subprocess.run([str(app / "CodexAlerts.exe"), "--self-test"], timeout=45, check=True)
    subprocess.run([str(compiler), "/Qp", f"/DBuildDir={output}", str(HERE / "setup.iss")], check=True)
    installer = output / "CodexAlertsSetup.exe"
    digest = hashlib.sha256(installer.read_bytes()).hexdigest()
    installer.with_suffix(".exe.sha256").write_text(f"{digest}  {installer.name}\n", encoding="ascii")
    print("Built", installer.name, digest)


if __name__ == "__main__":
    main()
