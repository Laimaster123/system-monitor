from sys import platform


def main():
    if platform != "win32":
        raise SystemExit("Системный монитор рассчитан на Windows.")

    import windows_system
    from dashboard import run

    run(windows_system)


if __name__ == "__main__":
    main()
