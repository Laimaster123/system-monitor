from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from version import VERSION


def main():
    source = Path(__file__).resolve().parent
    os_name = platform.system()
    if os_name == "Windows":
        entry, asset, mode = "windows_main.py", "sunset_pointer.cur", "--onefile"
        output_name = f"SystemMonitor-{VERSION}-Windows-{platform.machine()}.exe"
    elif os_name == "Darwin":
        entry, asset, mode = "macos_main.py", "sunset_pointer.png", "--onedir"
        output_name = f"SystemMonitor-{VERSION}-macOS-{platform.machine()}.zip"
    else:
        sys.exit("Сборка поддерживается на Windows и macOS.")

    releases = source / "dist"
    releases.mkdir(exist_ok=True)
    artifact = releases / output_name
    with tempfile.TemporaryDirectory(prefix="monitor-build-") as directory:
        temp = Path(directory)
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed",
             mode, "--name", "SystemMonitor",
             "--add-data", f"{source / 'sunset.png'}:.",
             "--add-data", f"{source / asset}:.",
             "--distpath", str(temp / "dist"), "--workpath", str(temp / "work"),
             "--specpath", str(temp), str(source / entry)],
            cwd=source, check=True,
        )
        if os_name == "Windows":
            artifact.write_bytes((temp / "dist/SystemMonitor.exe").read_bytes())
        else:
            subprocess.run(
                ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                 str(temp / "dist/SystemMonitor.app"), str(artifact)],
                check=True,
            )
    print(artifact)


if __name__ == "__main__":
    main()
