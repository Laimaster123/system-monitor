from ntpath import splitdrive
from os import environ

import psutil


system_drive = environ.get("SystemDrive", "C:").upper()


def read_cpu_and_memory():
    cpu_percent = psutil.cpu_percent()
    memory_percent = psutil.virtual_memory().percent
    return cpu_percent, memory_percent


def read_disks():
    disks = {}
    for partition in psutil.disk_partitions():
        drive, tail = splitdrive(partition.mountpoint)
        if len(drive) != 2 or tail != "\\":
            continue
        options = partition.opts.split(",")
        if "fixed" not in options and "removable" not in options:
            continue
        try:
            percent = psutil.disk_usage(partition.mountpoint).percent
        except OSError:
            # Диск может исчезнуть между поиском томов и замером.
            continue
        disks[drive.upper()] = percent
    return disks
