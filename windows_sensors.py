from csv import reader as csv_reader
import json
from math import isfinite
from os import environ
from pathlib import Path
import subprocess


READER_DIR = Path(__file__).resolve().parent / "temperature_reader"
GPU_LABELS = {
    "package": " (кристалл)",
    "hotspot": " (горячая точка)",
}
GPU_TYPES = ("GpuNvidia", "GpuAmd", "GpuIntel")


def read_output(command, timeout):
    try:
        result = subprocess.run(
            command, capture_output=True, encoding="utf-8-sig", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=timeout, check=True,
        )
        return result.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def read_builtin_temperatures():
    for folder in (READER_DIR, READER_DIR / "bin/Release/net472/publish"):
        executable = folder / "TemperatureReader.exe"
        if executable.is_file():
            try:
                readings = json.loads(read_output([str(executable)], timeout=8))
            except ValueError:
                return []
            if isinstance(readings, list):
                return readings
    return []


def read_nvidia_temperatures():
    system = Path(environ.get("SystemRoot", r"C:\Windows"))
    programs = Path(environ.get("ProgramW6432", environ.get("ProgramFiles", r"C:\Program Files")))
    paths = (system / "System32/nvidia-smi.exe", programs / "NVIDIA Corporation/NVSMI/nvidia-smi.exe")
    for executable in paths:
        if not executable.is_file():
            continue
        command = [str(executable), "--query-gpu=name,temperature.gpu", "--format=csv,noheader,nounits"]
        output = read_output(command, timeout=2)
        readings = []
        for fields in csv_reader(output.splitlines(), skipinitialspace=True):
            if len(fields) != 2:
                continue
            name, value = fields
            try:
                degrees = float(value)
            except ValueError:
                continue
            if isfinite(degrees) and degrees != 0:
                readings.append((f"ГПУ: {name}", degrees))
        if readings:
            return readings
    return []


# Модуль датчиков возвращает JSON. Окно получает только имя и градусы.
def read_temperatures():
    sensor_rows = read_builtin_temperatures()
    cpu = None
    gpu_rows = []
    nvidia_rows = []
    nvidia_needs_core = False
    for sensor in sensor_rows:
        if not isinstance(sensor, dict):
            continue
        degrees = sensor.get("value")
        if not isinstance(degrees, (int, float)) or not isfinite(degrees) or degrees == 0:
            continue
        device_type = sensor.get("type")
        if device_type == "Cpu":
            if cpu is None or degrees > cpu:
                cpu = degrees
        elif device_type in GPU_TYPES:
            kind = sensor.get("temperature_kind")
            if kind == "soc_vr":
                continue
            suffix = GPU_LABELS.get(kind, "")
            name = sensor.get("name", "Видеокарта")
            row = (f"ГПУ: {name}{suffix}", degrees)
            if device_type == "GpuNvidia":
                nvidia_rows.append(row)
                if kind != "core":
                    nvidia_needs_core = True
            else:
                gpu_rows.append(row)

    # Драйвер NVIDIA полезен, если встроенный модуль не увидел ядро.
    if not nvidia_rows or nvidia_needs_core:
        driver_rows = read_nvidia_temperatures()
        if driver_rows and len(driver_rows) >= len(nvidia_rows):
            nvidia_rows = driver_rows

    gpu_rows.extend(nvidia_rows)
    if not gpu_rows:
        gpu_rows.append(("ГПУ", None))
    return [("ЦП", cpu)] + gpu_rows


def temperature_text(name, degrees):
    if degrees is None:
        return f"{name}   — нет данных"
    return f"{name}   {degrees:.1f} °C"
