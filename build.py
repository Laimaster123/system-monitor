from pathlib import Path
from os import environ
import platform
from shutil import which
import subprocess
import sys
import tempfile

from version import VERSION


def main():
    source = Path(__file__).resolve().parent
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        sys.exit("Для сборки нужна Windows x64.")

    inno_folder = Path(environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6"
    compiler = which("ISCC") or inno_folder / "ISCC.exe"
    if not Path(compiler).is_file():
        sys.exit("Установи Inno Setup 6, чтобы собрать установщик.")

    releases = source / "dist"
    releases.mkdir(exist_ok=True)
    name = f"SystemMonitor-{VERSION}-Windows-AMD64-Setup"
    with tempfile.TemporaryDirectory(prefix="monitor-build-") as directory:
        temp = Path(directory)
        reader = temp / "temperature_reader"
        subprocess.run(
            ["dotnet", "publish", str(source / "temperature_reader/TemperatureReader.csproj"),
             "-c", "Release", "-o", str(reader)],
            check=True,
        )
        # Проверяем JSON от того же модуля, который попадёт в .exe.
        subprocess.run(
            [sys.executable, "-c",
             "import json, subprocess, sys; "
             "assert isinstance(json.loads(subprocess.check_output([sys.argv[1]], timeout=20)), list)",
             str(reader / "TemperatureReader.exe")],
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onedir",
             "--name", "SystemMonitor", "--uac-admin",
             "--add-data", f"{source / 'sunset.png'}:.",
             "--add-data", f"{reader}:temperature_reader",
             "--distpath", str(temp / "dist"), "--workpath", str(temp / "work"),
             "--specpath", str(temp), str(source / "windows_main.py")],
            cwd=source, check=True,
        )
        subprocess.run(
            [str(compiler), f"/DAppVersion={VERSION}", f"/DAppFiles={temp / 'dist/SystemMonitor'}",
             f"/O{releases}", f"/F{name}", str(source / "installer.iss")],
            check=True,
        )
    print(releases / f"{name}.exe")


if __name__ == "__main__":
    main()
