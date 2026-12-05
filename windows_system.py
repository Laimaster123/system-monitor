from ntpath import splitdrive
import platform

import psutil

from windows_sensors import read_windows_sensors as read_sensors
from windows_sensors import read_windows_temperatures as read_temperatures


name = f"Windows {platform.release()}"
has_sensors = True
process_metrics = ("ЦП", "ГПУ", "ОЗУ", "Диск")


def preferred_disk(home_folder):
    return splitdrive(home_folder)[0].upper()


def disk_paths(home_folder):
    disks = {}
    for partition in psutil.disk_partitions(all=False):
        drive, tail = splitdrive(partition.mountpoint)
        drive_type = set(partition.opts.split(","))
        if len(drive) == 2 and tail in ("\\", "/") and partition.fstype:
            if drive_type & {"fixed", "removable"}:
                disks[drive.upper()] = partition.mountpoint
    return disks
