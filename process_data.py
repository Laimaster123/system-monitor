import time

import psutil


# Снимок процессов и расчёт нагрузки между двумя замерами
class ProcessSampler:
    def __init__(self):
        self.previous = {}
        self.previous_time = None
        self.cpu_count = psutil.cpu_count() or 1

    def read(self, metric, gpu_loads):
        stamp = time.monotonic()
        elapsed = stamp - self.previous_time if self.previous_time is not None else 0
        current = {}
        rows = []

        clear_cache = getattr(psutil.process_iter, "cache_clear", None)
        if clear_cache is not None:
            clear_cache()
        for process in psutil.process_iter(["name", "create_time"]):
            try:
                # Время запуска отличает новый процесс от старого с тем же PID.
                created = process.info["create_time"]
                if created is None or process.pid == 0:
                    continue
                key = (process.pid, created)
                value = self.measure(process, key, metric, gpu_loads, current, elapsed)
                if value is not None and value > 0:
                    name = process.info["name"] or f"PID {process.pid}"
                    rows.append((key, name, value))
            except (psutil.Error, OSError):
                continue

        self.previous = current
        self.previous_time = stamp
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
