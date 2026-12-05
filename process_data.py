import time
from threading import Lock

import psutil


PROCESS_SCAN_LOCK = Lock()


# Снимок процессов и расчёт нагрузки между двумя замерами
class ProcessSampler:
    def __init__(self):
        self.previous = {}
        self.previous_time = None
        self.cpu_count = psutil.cpu_count() or 1
        self.names = {}

    def read(self, metric, gpu_loads):
        with PROCESS_SCAN_LOCK:
            return self.take_snapshot(metric, gpu_loads)

    def take_snapshot(self, metric, gpu_loads):
        stamp = time.monotonic()
        elapsed = stamp - self.previous_time if self.previous_time is not None else 0
        current = {}
        rows = []
        names = {}

        clear_cache = getattr(psutil.process_iter, "cache_clear", None)
        if clear_cache is not None:
            clear_cache()
        for process in psutil.process_iter():
            if process.pid == 0 or (metric == "ГПУ" and str(process.pid) not in gpu_loads):
                continue
            try:
                # Время запуска отличает новый процесс от старого с тем же PID.
                with process.oneshot():
                    key = (process.pid, process.create_time())
                    value = self.measure(process, key, metric, gpu_loads, current, elapsed)
                    name = self.names.get(key)
                    if value is not None and value > 0:
                        if name is None:
                            try:
                                name = process.name()
                            except (psutil.AccessDenied, psutil.ZombieProcess):
                                pass
                        rows.append((key, name or f"PID {process.pid}", value))
                    if name:
                        names[key] = name
            except (psutil.Error, OSError):
                continue

        self.previous = current
        self.previous_time = stamp
        self.names = names
        rows.sort(key=lambda row: (-row[2], row[0]))
        return stamp, rows

    def measure(self, process, key, metric, gpu_loads, current, elapsed):
        if metric == "ГПУ":
            return gpu_loads.get(str(process.pid), 0)
        if metric == "ОЗУ":
            return process.memory_info().rss / 1024**2
        if metric == "ЦП":
            times = process.cpu_times()
            counter = times.user + times.system
        else:
            counters = process.io_counters()
            if counters.read_bytes < 0 or counters.write_bytes < 0:
                return None
            counter = counters.read_bytes + counters.write_bytes

        current[key] = counter
        if key not in self.previous or elapsed <= 0:
            return None
        rate = max(0, counter - self.previous[key]) / elapsed
        if metric == "ЦП":
            return min(100, rate / self.cpu_count * 100)
        return rate / 1024**2
