from http.client import HTTPConnection, HTTPException
from math import isfinite
from os import environ
from pathlib import Path
import re
import json
import subprocess


READER = Path(__file__).resolve().parent / "temperature_reader/TemperatureReader.exe"

GPU_COUNTERS = r"""
$cards = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty Name)

$engines = @{}
$processGpu = @{}
$hasGpuCounters = $false
try {
    $engineRows = @(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -ErrorAction Stop)
    $hasGpuCounters = $true
} catch {
    $engineRows = @()
}
$engineRows |
    ForEach-Object {
        if ($_.Name -match '^pid_(\d+)_(.+)$') {
            $processId = $Matches[1]
            $engine = $Matches[2]
            $load = [Math]::Min(100, $_.UtilizationPercentage)
            $engines[$engine] += $load
            if ($load -gt 0 -and $load -gt $processGpu[$processId]) {
                $processGpu[$processId] = $load
            }
        }
    }

$gpuLoad = $null
if ($hasGpuCounters) {
    $gpuLoad = 0
    if ($engines.Count -gt 0) {
        $gpuLoad = [Math]::Min(100, ($engines.Values | Measure-Object -Maximum).Maximum)
    }
}

@{cards = $cards; gpu_load = $gpuLoad;
  gpu_processes = $processGpu; gpu_counters = $hasGpuCounters} |
    ConvertTo-Json -Compress -Depth 4
"""

EXTERNAL_SENSORS = r"""
$namespace = 'root\LibreHardwareMonitor'
$hardware = @(Get-CimInstance -Namespace $namespace -ClassName Hardware -ErrorAction SilentlyContinue)
$sensors = @(Get-CimInstance -Namespace $namespace -ClassName Sensor -Filter "SensorType = 'Temperature'" -ErrorAction SilentlyContinue)

$temperatures = @(foreach ($device in $hardware) {
    if ($device.HardwareType -eq 'Cpu' -or $device.HardwareType -like 'Gpu*') {
        $readings = @($sensors | Where-Object {
            $_.Parent -eq $device.Identifier -and $null -ne $_.Value
        })
        if ($readings.Count -gt 0) {
            @{
                id = $device.Identifier
                name = $device.Name
                type = $device.HardwareType
                value = ($readings | Measure-Object -Property Value -Maximum).Maximum
            }
        }
    }
})

@{temperatures = $temperatures} | ConvertTo-Json -Compress -Depth 4
"""


def read_command(command):
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8-sig",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=8,
            check=True,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def read_powershell(script):
    encoding = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    powershell = Path(environ.get("SystemRoot", r"C:\Windows"))
    powershell /= "System32/WindowsPowerShell/v1.0/powershell.exe"
    data = read_command([str(powershell), "-NoProfile", "-NonInteractive", "-Command", encoding + script])
    return data if isinstance(data, dict) else {}


def read_windows_sensors():
    readings = read_powershell(GPU_COUNTERS)
    return {
        "cards": readings.get("cards", []),
        "gpu_load": readings.get("gpu_load"),
        "gpu_processes": readings.get("gpu_processes", {}),
        "gpu_counters": readings.get("gpu_counters", False),
    }


# Локальный веб-интерфейс LibreHardwareMonitor
METRIC_LINE = re.compile(
    r'lhm_(cpu|gpu\w*)_temperature_celsius\s*\{(.*)\}\s+(\S+)(?:\s+\d+)?'
)


def parse_temperatures(metrics):
    temperatures = {}
    for line in metrics.splitlines():
        match = METRIC_LINE.fullmatch(line.strip())
        if not match:
            continue
        kind, tags, raw_value = match.groups()
        name = re.search(r'(?:^|[,\s])hardwareName\s*=\s*"([^"]+)"', tags)
        identifier = re.search(r'(?:^|[,\s])hardwareId\s*=\s*"([^"]+)"', tags)
        try:
            value = float(raw_value)
        except ValueError:
            continue
        if not isfinite(value):
            continue
        device_name = name[1] if name else kind.upper()
        device_id = identifier[1] if identifier else device_name
        if device_id not in temperatures or value > temperatures[device_id]["value"]:
            temperatures[device_id] = {
                "id": device_id,
                "name": device_name,
                "type": "Cpu" if kind == "cpu" else kind,
                "value": value,
            }
    return list(temperatures.values())


def read_local_temperatures():
    connection = HTTPConnection("127.0.0.1", 8085, timeout=1)
    try:
        connection.request("GET", "/metrics")
        with connection.getresponse() as response:
            if response.status in (401, 403):
                return [], "Веб-сервер LibreHardwareMonitor требует доступ"
            if response.status != 200:
                return [], f"LibreHardwareMonitor /metrics: HTTP {response.status}"
            temperatures = parse_temperatures(response.read().decode("utf-8-sig"))
    except (OSError, HTTPException, UnicodeError):
        return [], "Нет связи с LibreHardwareMonitor на 127.0.0.1:8085"
    finally:
        connection.close()
    if not temperatures:
        return [], "LibreHardwareMonitor не передал температуры ЦП или ГПУ"
    return temperatures, "Датчики LibreHardwareMonitor"


def sensor_rows(values):
    if not isinstance(values, list):
        return []
    return [
        row for row in values
        if isinstance(row, dict)
        and all(isinstance(row.get(key), str) for key in ("id", "name", "type"))
        and (row["type"] == "Cpu" or row["type"].lower().startswith("gpu"))
        and type(row.get("value")) in (int, float)
        and isfinite(row["value"])
    ]


def read_windows_temperatures():
    direct = read_command([str(READER)]) if READER.is_file() else None
    builtin = sensor_rows(direct)
    kinds = {row["type"] == "Cpu" for row in builtin}
    if kinds == {True, False}:
        return builtin, "Встроенные датчики LibreHardwareMonitor"

    # При отсутствии показаний используем датчики уже запущенного LibreHardwareMonitor.
    local, _ = read_local_temperatures()
    available = kinds | {row["type"] == "Cpu" for row in local}
    legacy = sensor_rows(read_powershell(EXTERNAL_SENSORS).get("temperatures")) if len(available) < 2 else []
    devices = {row["id"]: row for row in legacy + local}
    devices.update((row["id"], row) for row in builtin)
    temperatures = list(devices.values())
    if not temperatures:
        return [], "Температуры недоступны. Проверь драйвер PawnIO и доступ к датчикам."
    if not any(row["type"] == "Cpu" for row in temperatures):
        return temperatures, "ГПУ найден. Для температуры ЦП может потребоваться PawnIO."
    if not any(row["type"] != "Cpu" for row in temperatures):
        return temperatures, "ЦП найден. Драйвер ГПУ не передал температуру."
    return temperatures, "Датчики LibreHardwareMonitor"
