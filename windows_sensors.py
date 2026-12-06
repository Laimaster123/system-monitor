from csv import reader as csv_reader
from http.client import HTTPConnection, HTTPException
from math import isfinite
from os import environ
from pathlib import Path
from time import monotonic
import re
import json
import subprocess

READER_DIR = Path(__file__).resolve().parent / "temperature_reader"
SYSTEM_DIR = Path(environ.get("SystemRoot", r"C:\Windows")) / "System32"
GPU_SENSOR_KINDS = {
    "gpu core": "core", "gpu": "core", "gpu package": "package",
    "gpu hot spot": "hotspot", "gpu vr soc": "soc_vr",
}
GPU_TEMPERATURE_PRIORITY = {"core": 4, "package": 3, "hotspot": 2, "soc_vr": 1}
_next_wmi_probe = 0.0

EXTERNAL_SENSORS = r"""
$namespace = 'root\LibreHardwareMonitor'
$hardware = @(Get-CimInstance -Namespace $namespace -ClassName Hardware -ErrorAction SilentlyContinue)
$sensors = @(Get-CimInstance -Namespace $namespace -ClassName Sensor -Filter "SensorType = 'Temperature'" -ErrorAction SilentlyContinue)

$temperatures = @(foreach ($device in $hardware) {
    if ($device.HardwareType -eq 'Cpu' -or $device.HardwareType -like 'Gpu*') {
        $readings = @($sensors | Where-Object {
            $_.Parent -eq $device.Identifier -and $null -ne $_.Value -and $_.Value -ne 0
        })
        $temperatureKind = 'cpu'
        if ($device.HardwareType -like 'Gpu*') {
            $core = @($readings | Where-Object Name -in @('GPU Core', 'GPU'))
            $package = @($readings | Where-Object Name -eq 'GPU Package')
            $hotspot = @($readings | Where-Object Name -eq 'GPU Hot Spot')
            if ($core.Count -gt 0) {
                $readings = $core
                $temperatureKind = 'core'
            } elseif ($package.Count -gt 0) {
                $readings = $package
                $temperatureKind = 'package'
            } elseif ($hotspot.Count -gt 0) {
                $readings = $hotspot
                $temperatureKind = 'hotspot'
            } else {
                $readings = @($readings | Where-Object Name -eq 'GPU VR SoC')
                $temperatureKind = 'soc_vr'
            }
        }
        if ($readings.Count -gt 0) {
            @{
                id = $device.Identifier
                name = $device.Name
                type = $device.HardwareType
                value = ($readings | Measure-Object -Property Value -Maximum).Maximum
                temperature_kind = $temperatureKind
            }
        }
    }
})

@{temperatures = $temperatures} | ConvertTo-Json -Compress -Depth 4
"""


def read_output(command, timeout):
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8-sig",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=timeout,
            check=True,
        )
        return result.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def read_command(command, timeout=8):
    try:
        return json.loads(read_output(command, timeout))
    except ValueError:
        return None


def read_powershell(script):
    encoding = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    powershell = SYSTEM_DIR / "WindowsPowerShell/v1.0/powershell.exe"
    data = read_command([str(powershell), "-NoProfile", "-NonInteractive", "-Command", encoding + script], timeout=4)
    return data if isinstance(data, dict) else {}


def read_builtin_temperatures():
    # В сборке и при запуске Python модуль находится в разных папках.
    for folder in (READER_DIR, READER_DIR / "bin/Release/net472/publish", READER_DIR / "bin/Release/net472"):
        reader = folder / "TemperatureReader.exe"
        if reader.is_file():
            return sensor_rows(read_command([str(reader)]))
    return []


def read_nvidia_temperatures():
    program_files = Path(environ.get("ProgramW6432", environ.get("ProgramFiles", r"C:\Program Files")))
    locations = (SYSTEM_DIR, program_files / "NVIDIA Corporation/NVSMI")
    for folder in locations:
        smi = folder / "nvidia-smi.exe"
        if smi.is_file():
            output = read_output([str(smi), "--query-gpu=uuid,name,temperature.gpu",
                                  "--format=csv,noheader,nounits"], timeout=2)
            break
    else:
        return []

    temperatures = []
    for fields in csv_reader(output.splitlines(), skipinitialspace=True):
        if len(fields) != 3:
            continue
        identifier, name, raw_value = fields
        try:
            value = float(raw_value)
        except ValueError:
            continue
        if identifier and name and isfinite(value) and value != 0:
            temperatures.append({"id": identifier, "name": name, "type": "GpuNvidia",
                                 "value": value, "temperature_kind": "core"})
    return temperatures


# Локальный веб-интерфейс LibreHardwareMonitor
METRIC_LINE = re.compile(
    r'lhm_(cpu|gpu\w*)_temperature_celsius\s*\{(.*)\}\s+(\S+)(?:\s+\d+)?'
)
METRIC_TAG = re.compile(r'(?:^|[,\s])"?(hardwareName|hardwareId|sensorName)"?\s*=\s*"([^"]+)"')


def parse_temperatures(metrics):
    temperatures = {}
    priorities = {}
    for line in metrics.splitlines():
        match = METRIC_LINE.fullmatch(line.strip())
        if not match:
            continue
        kind, tags, raw_value = match.groups()
        tags = dict(METRIC_TAG.findall(tags))
        sensor_name = tags.get("sensorName", "").casefold()
        if kind == "cpu":
            priority = int(sensor_name in ("cpu package", "core (tctl/tdie)", "core (tdie)"))
            temperature_kind = "cpu"
        else:
            temperature_kind = GPU_SENSOR_KINDS.get(sensor_name)
            if temperature_kind is None:
                continue
            priority = GPU_TEMPERATURE_PRIORITY[temperature_kind]
        try:
            value = float(raw_value)
        except ValueError:
            continue
        if not isfinite(value) or value == 0:
            continue
        device_name = tags.get("hardwareName", kind.upper())
        device_id = tags.get("hardwareId", device_name)
        previous = priorities.get(device_id, -1)
        if priority > previous or (priority == previous and value > temperatures[device_id]["value"]):
            priorities[device_id] = priority
            temperatures[device_id] = {
                "id": device_id,
                "name": device_name,
                "type": "Cpu" if kind == "cpu" else kind,
                "value": value,
                "temperature_kind": temperature_kind,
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
        and (row["type"] == "Cpu" or (row["type"].lower().startswith("gpu")
                                     and row.get("temperature_kind") in GPU_TEMPERATURE_PRIORITY))
        and type(row.get("value")) in (int, float)
        and isfinite(row["value"])
        and row["value"] != 0
    ]


def read_wmi_temperatures():
    global _next_wmi_probe
    if monotonic() < _next_wmi_probe:
        return []
    rows = sensor_rows(read_powershell(EXTERNAL_SENSORS).get("temperatures"))
    if not rows:
        # Отдельный LibreHardwareMonitor обычно не запущен. Не запускаем WMI при каждом замере.
        _next_wmi_probe = monotonic() + 30
    return rows


def model_key(name):
    return " ".join(name.casefold().replace("(r)", "").replace("(tm)", "").replace("®", "").replace("™", "").split())


def missing_readings(adapters, readings):
    models = [model_key(row["name"]) for row in readings if row["type"] != "Cpu"]
    if not models or not any(row["type"] == "Cpu" for row in readings):
        return True
    for name in adapters:
        model = model_key(name)
        if model not in models:
            return True
        models.remove(model)
    return False


def merge_readings(devices, readings):
    for row in readings:
        previous = devices.get(row["id"])
        if previous is None:
            devices[row["id"]] = row
        else:
            priority = GPU_TEMPERATURE_PRIORITY.get(row.get("temperature_kind"), 0)
            old_priority = GPU_TEMPERATURE_PRIORITY.get(previous.get("temperature_kind"), 0)
            if priority > old_priority:
                devices[row["id"]] = row


def add_nvidia_readings(temperatures, adapters):
    nvidia_adapters = [model_key(name) for name in adapters if "nvidia" in name.casefold()]
    core_models = [
        model_key(row["name"]) for row in temperatures
        if row["type"].lower() == "gpunvidia" and row.get("temperature_kind") == "core"
    ]
    for model in core_models:
        if model in nvidia_adapters:
            nvidia_adapters.remove(model)
    if core_models and not nvidia_adapters:
        return temperatures, False

    driver_rows = read_nvidia_temperatures()
    driver_models = [model_key(row["name"]) for row in driver_rows]
    replace = set()
    for model in driver_models:
        if driver_models.count(model) > core_models.count(model):
            replace.add(model)

    # Один набор замеров на модель, чтобы одна карта не появлялась дважды.
    result = [
        row for row in temperatures
        if row["type"].lower() != "gpunvidia" or model_key(row["name"]) not in replace
    ]
    result.extend(row for row in driver_rows if model_key(row["name"]) in replace)
    return result, bool(replace)


def read_windows_temperatures(adapters):
    devices = {}
    merge_readings(devices, read_builtin_temperatures())
    if missing_readings(adapters, devices.values()):
        local, _ = read_local_temperatures()
        merge_readings(devices, local)
    if missing_readings(adapters, devices.values()):
        merge_readings(devices, read_wmi_temperatures())

    temperatures, used_nvidia = add_nvidia_readings(list(devices.values()), adapters)
    if not temperatures:
        return [], "Нет показаний. Доступ зависит от датчиков и драйверов."
    if not any(row["type"] == "Cpu" for row in temperatures):
        return temperatures, "Датчик ЦП недоступен. Проверь доступ к PawnIO."
    if not any(row["type"] != "Cpu" for row in temperatures):
        return temperatures, "ЦП найден. Драйвер ГПУ не передал температуру."
    source = "Датчики LibreHardwareMonitor и NVIDIA" if used_nvidia else "Датчики LibreHardwareMonitor"
    return temperatures, source
