from http.client import HTTPConnection, HTTPException
from math import isfinite
import re
import json
import subprocess


# Показания Windows и LibreHardwareMonitor
POWERSHELL = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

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

@{cards = $cards; gpu_load = $gpuLoad; temperatures = $temperatures;
  gpu_processes = $processGpu; gpu_counters = $hasGpuCounters} |
    ConvertTo-Json -Compress -Depth 4
"""


def read_windows_wmi():
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL],
            capture_output=True,
            encoding="utf-8-sig",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=8,
            check=True,
        )
        data = json.loads(result.stdout)
        if isinstance(data, dict):
            return data
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {"cards": [], "gpu_load": None, "temperatures": []}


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


def read_windows_sensors():
    readings = read_windows_wmi()
    local, status = read_local_temperatures()
    # Объединяем по идентификатору оборудования, а не только по типу ЦП или ГПУ.
    devices = {row["id"]: row for row in readings["temperatures"]}
    for row in local:
        devices[row["id"]] = row
    readings["temperatures"] = list(devices.values())
    readings["temperature_status"] = status
    if devices and not local:
        readings["temperature_status"] = "Датчики LibreHardwareMonitor (WMI)"
    if devices and len({row["type"] == "Cpu" for row in devices.values()}) == 1:
        readings["temperature_status"] += " · часть показаний недоступна"
    return readings
