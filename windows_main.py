from sys import platform

from dashboard import run


def main():
    if platform != "win32":
        raise SystemExit("Системный монитор рассчитан на Windows.")
    run()


if __name__ == "__main__":
    main()
