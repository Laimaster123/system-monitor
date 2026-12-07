import json
from os import environ
from pathlib import Path

import psutil

from measurements import system_drive
from windows_sensors import read_output


HARDWARE_QUERY = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
$drive = $env:SystemDrive.Substring(0, 1)
$disk = Get-Partition -DriveLetter $drive | Get-Disk
@{
    cpu = @(Get-CimInstance Win32_Processor | Select-Object -ExpandProperty Name)
    gpu = @(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name)
    ram = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity, SMBIOSMemoryType, PartNumber)
    disk = @($disk | ForEach-Object {
        if ($_.Model) { $_.Model } else { $_.FriendlyName }
    })
} | ConvertTo-Json -Compress -Depth 3
"""

MEMORY_TYPES = {
    20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 27: "LPDDR",
    28: "LPDDR2", 29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5",
}


def unique_names(values):
    names = []
    for value in values:
        if not isinstance(value, str):
            continue
        name = " ".join(value.split())
        if name and name not in names:
            names.append(name)
    return names


def memory_label(modules):
    capacity = 0
    types = []
    part_numbers = []
    for module in modules:
        capacity += int(module.get("Capacity") or 0)
        types.append(MEMORY_TYPES.get(module.get("SMBIOSMemoryType")))
        part = module.get("PartNumber")
        if isinstance(part, str) and part.strip().lower() not in ("unknown", "none", "not specified"):
            part_numbers.append(part)
    if not capacity:
        capacity = psutil.virtual_memory().total
    lines = [" · ".join([f"{capacity / 1024**3:.1f} ГиБ"] + unique_names(types))]
    lines.extend(unique_names(part_numbers))
    return "\n".join(lines)


def read_hardware_names():
    system = Path(environ.get("SystemRoot", r"C:\Windows"))
    powershell = system / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = [str(powershell), "-NoProfile", "-NonInteractive", "-Command", HARDWARE_QUERY]
    try:
        info = json.loads(read_output(command, timeout=12))
    except ValueError:
        info = {}
    if not isinstance(info, dict):
        info = {}

    return {
        "ЦП": "\n".join(unique_names(info.get("cpu", []))) or "Модель недоступна",
        "ГПУ": "\n".join(unique_names(info.get("gpu", []))) or "Модель недоступна",
        "ОЗУ": memory_label(info.get("ram", [])),
        "Системный диск": "\n".join(unique_names(info.get("disk", []))) or system_drive,
    }
