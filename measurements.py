from time import time

import psutil


def read_disks(backend, home_folder):
    try:
        paths = backend.disk_paths(home_folder)
    except OSError:
        return {}

    disks = {}
    for name, path in paths.items():
        try:
            disks[name] = psutil.disk_usage(path)
        except OSError:
            # Съёмный диск могут отключить между поиском томов и замером.
            continue
    return disks


def uptime_text(boot_time):
    minutes = max(0, int((time() - boot_time) / 60))
    return f"Время работы   {minutes // 60} ч {minutes % 60:02d} мин"
