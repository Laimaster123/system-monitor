from collections import deque
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from tkinter import Frame, Label, LabelFrame, Tk

from chart import METRICS, make_chart, draw_chart
from measurements import read_cpu_and_memory, read_disks, system_drive
from version import VERSION
from windows_sensors import read_temperatures, temperature_text


BACKGROUND = "#171320"
PANEL = "#231d2e"
TEXT = "#f4eaf3"
MUTED = "#c5b5c8"


def load_color(percent):
    shade = round(100 + 155 * (100 - percent) / 100)
    return f"#ff{shade:02x}{shade:02x}"


def temperature_color(degrees):
    if degrees < 40:
        return "#83c7ff"
    if degrees < 75:
        return "#89e8a9"
    return "#ff797d"


def run():
    from windows_gpu import monitor_gpu

    window = Tk()
    window.title(f"Системный монитор · {VERSION}")
    window.geometry("860x610")
    window.minsize(650, 500)
    window.config(bg=BACKGROUND)

    indicators = Frame(window, bg=BACKGROUND)
    indicators.pack(fill="x", padx=16, pady=(15, 0))
    labels = {}
    for name in METRICS:
        card = LabelFrame(indicators, text=name, bg=PANEL, fg=TEXT,
                          font=("Segoe UI", 11), padx=10, pady=5)
        card.pack(side="left", fill="both", expand=True, padx=4)
        number = Label(card, text="—", bg=PANEL, fg=TEXT, font=("Segoe UI", 21, "bold"))
        number.pack(anchor="w")
        labels[name] = number

    disk_label = Label(window, bg=BACKGROUND, fg=MUTED, font=("Segoe UI", 10))
    disk_label.pack(anchor="w", padx=20, pady=(4, 8))

    temperatures = LabelFrame(window, text="Температуры", bg=PANEL, fg=TEXT,
                              font=("Segoe UI", 11), padx=10, pady=4)
    temperatures.pack(fill="x", padx=20)
    readings_frame = Frame(temperatures, bg=PANEL)
    readings_frame.pack(fill="x")
    Label(readings_frame, text="Читаю датчики…", bg=PANEL, fg=MUTED).pack(anchor="w")

    history_frame = LabelFrame(window, text="История за 60 секунд", bg=PANEL, fg=TEXT,
                               font=("Segoe UI", 11), padx=8, pady=5)
    history_frame.pack(fill="both", expand=True, padx=20, pady=(10, 14))
    legend = Frame(history_frame, bg=PANEL)
    legend.pack(anchor="w")
    for name, color in METRICS.items():
        Label(legend, text=f"● {name}", bg=PANEL, fg=color).pack(side="left", padx=6)
    chart = make_chart(history_frame)
    chart.pack(fill="both", expand=True)

    history = {}
    for name in METRICS:
        history[name] = deque(maxlen=65)
    gpu_results = Queue()
    temperature_results = Queue()
    stopped = Event()
    gpu = None

    def update_value(name, percent, now):
        history[name].append((now, percent))
        if percent is None:
            labels[name].config(text="—", fg=MUTED)
        else:
            labels[name].config(text=f"{percent:.1f} %", fg=load_color(percent))

    # Показатели и история обновляются раз в секунду.
    def update_values():
        nonlocal gpu
        now = monotonic()
        cpu, memory = read_cpu_and_memory()
        update_value("ЦП", cpu, now)
        update_value("ОЗУ", memory, now)

        while not gpu_results.empty():
            gpu = gpu_results.get_nowait()
        update_value("ГПУ", gpu, now)

        disks = read_disks()
        update_value("Системный диск", disks.get(system_drive), now)
        parts = []
        for drive, percent in disks.items():
            parts.append(f"{drive}  {percent:.1f} %")
        disk_label.config(text="Тома  " + "   ·   ".join(parts) if parts else "Тома  ·  нет данных",
                          wraplength=window.winfo_width() - 40, justify="left")
        window.after(1000, update_values)

    # Чтение датчиков работает в фоне, чтобы окно отвечало во время замера.
    def sample_temperatures():
        while not stopped.is_set():
            temperature_results.put(read_temperatures())
            stopped.wait(5)

    def update_temperatures():
        try:
            readings = temperature_results.get_nowait()
        except Empty:
            window.after(250, update_temperatures)
            return
        for label in readings_frame.winfo_children():
            label.destroy()
        for name, degrees in readings:
            color = MUTED if degrees is None else temperature_color(degrees)
            Label(readings_frame, text=temperature_text(name, degrees), bg=PANEL,
                  fg=color, font=("Segoe UI", 10)).pack(anchor="w")
        window.after(250, update_temperatures)

    def animate_chart():
        draw_chart(chart, history, monotonic())
        window.after(50, animate_chart)

    Thread(target=monitor_gpu, args=(gpu_results, stopped), daemon=True).start()
    Thread(target=sample_temperatures, daemon=True).start()
    window.after(1000, update_values)
    window.after(250, update_temperatures)
    window.after(50, animate_chart)
    try:
        window.mainloop()
    finally:
        stopped.set()
