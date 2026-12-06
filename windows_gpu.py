from ctypes import (
    POINTER, Structure, WinDLL, byref, c_double, c_size_t, c_void_p, create_string_buffer, sizeof,
)
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, LPWSTR, WCHAR


PDH_MORE_DATA = 0x800007D2
PDH_NO_INSTANCE = 0x800007D1
PDH_FMT_DOUBLE = 0x00000200


class CounterValue(Structure):
    _fields_ = [("status", DWORD), ("value", c_double)]


class CounterItem(Structure):
    _fields_ = [("name", LPWSTR), ("data", CounterValue)]


class DisplayDevice(Structure):
    _fields_ = [
        ("size", DWORD),
        ("device_name", WCHAR * 32),
        ("description", WCHAR * 128),
        ("state_flags", DWORD),
        ("device_id", WCHAR * 128),
        ("device_key", WCHAR * 128),
    ]


pdh = WinDLL("pdh.dll")
pdh.PdhOpenQueryW.argtypes = (LPCWSTR, c_size_t, POINTER(HANDLE))
pdh.PdhAddEnglishCounterW.argtypes = (HANDLE, LPCWSTR, c_size_t, POINTER(HANDLE))
pdh.PdhCollectQueryData.argtypes = (HANDLE,)
pdh.PdhGetFormattedCounterArrayW.argtypes = (HANDLE, DWORD, POINTER(DWORD), POINTER(DWORD), c_void_p)
pdh.PdhCloseQuery.argtypes = (HANDLE,)
pdh.PdhGetFormattedCounterArrayW.restype = DWORD

enum_display_devices = WinDLL("user32.dll").EnumDisplayDevicesW
enum_display_devices.argtypes = (LPCWSTR, DWORD, POINTER(DisplayDevice), DWORD)
enum_display_devices.restype = BOOL


def display_adapters():
    cards = {}
    device = DisplayDevice()
    device.size = sizeof(device)
    index = 0
    while enum_display_devices(None, index, byref(device), 0):
        if device.device_id and not device.state_flags & 0x8:  # DISPLAY_DEVICE_MIRRORING_DRIVER
            adapter = device.device_key.rpartition("\\")[0] or device.device_id
            cards[adapter] = device.description
        index += 1
    return list(cards.values())


class GpuEngineCounters:
    def __init__(self):
        self.query = HANDLE()
        self.counter = HANDLE()

    def __enter__(self):
        if not pdh.PdhOpenQueryW(None, 0, byref(self.query)):
            path = r"\GPU Engine(*)\Utilization Percentage"
            pdh.PdhAddEnglishCounterW(self.query, path, 0, byref(self.counter))
        return self

    def __exit__(self, *exc):
        if self.query:
            pdh.PdhCloseQuery(self.query)

    def collect(self):
        return bool(self.counter and not pdh.PdhCollectQueryData(self.query))

    def read(self):
        if not self.collect():
            return None

        size, count = DWORD(), DWORD()
        read_array = pdh.PdhGetFormattedCounterArrayW
        status = read_array(self.counter, PDH_FMT_DOUBLE, byref(size), byref(count), None)
        if status == PDH_NO_INSTANCE:
            return 0
        if status != PDH_MORE_DATA:
            return None
        buffer = create_string_buffer(size.value)
        status = read_array(self.counter, PDH_FMT_DOUBLE, byref(size), byref(count), buffer)
        if status == PDH_NO_INSTANCE:
            return 0
        if status:
            return None

        engines = {}
        valid = not count.value
        for item in (CounterItem * count.value).from_buffer(buffer):
            if item.data.status not in (0, 1):  # PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA
                continue
            valid = True
            load = item.data.value
            if not load > 0:
                continue
            parts = (item.name or "").split("_", 2)
            if len(parts) != 3 or parts[0] != "pid" or not parts[1].isdigit():
                continue
            engine = parts[2]
            engines[engine] = engines.get(engine, 0) + load

        if not valid:
            return None
        return min(100, round(max(engines.values(), default=0), 1))


def monitor_gpu(publish, stopped):
    cards = display_adapters()
    with GpuEngineCounters() as counters:
        # Счётчик скорости рассчитывается по двум замерам одной сессии PDH.
        if counters.collect() and stopped.wait(0.25):
            return
        while not stopped.is_set():
            publish(cards, counters.read())
            stopped.wait(1)
