from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from version import VERSION


def main():
    source = Path(__file__).resolve().parent
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        sys.exit("Для сборки нужна Windows x64.")

    releases = source / "dist"
    releases.mkdir(exist_ok=True)
    artifact = releases / f"SystemMonitor-{VERSION}-Windows-AMD64.exe"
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
            [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onefile",
             "--name", "SystemMonitor",
             "--add-data", f"{source / 'sunset.png'}:.",
             "--add-data", f"{source / 'sunset_pointer.cur'}:.",
             "--add-data", f"{reader}:temperature_reader",
             "--distpath", str(temp / "dist"), "--workpath", str(temp / "work"),
             "--specpath", str(temp), str(source / "windows_main.py")],
            cwd=source, check=True,
        )
        artifact.write_bytes((temp / "dist/SystemMonitor.exe").read_bytes())
    print(artifact)


if __name__ == "__main__":
    main()
