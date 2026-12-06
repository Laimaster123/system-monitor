from ntpath import splitdrive
import platform

import psutil

from windows_gpu import monitor_gpu
from windows_sensors import read_windows_temperatures as read_temperatures


name = f"Windows {platform.release()}"


def preferred_disk(home_folder):
    return splitdrive(home_folder)[0].upper()


def disk_paths():
    disks = {}
    for partition in psutil.disk_partitions(all=False):
        drive, tail = splitdrive(partition.mountpoint)
        drive_type = set(partition.opts.split(","))
        if len(drive) == 2 and tail in ("\\", "/") and partition.fstype:
            if drive_type & {"fixed", "removable"}:
                disks[drive.upper()] = partition.mountpoint
    return disks
