from sys import platform

from dashboard import run


if __name__ == "__main__":
    if platform == "win32":
        import windows_system as system
    else:
        import macos_system as system

    run(system)
