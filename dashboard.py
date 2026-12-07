from collections import deque
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from tkinter import Frame, Label, PhotoImage, TclError, Tk

from chart import METRICS, make_chart, draw_chart
from hardware_names import read_hardware_names
from measurements import read_cpu_and_memory, read_disks, system_drive
from version import VERSION
from windows_sensors import read_temperatures, temperature_text


BACKGROUND = "#4a263d"
PANEL = "#2c2133"
CREAM = "#ffe1bf"
ROSE = "#ff94b1"
TEXT = "#fff4ed"
MUTED = "#d6bbc9"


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
    window.geometry("940x650")
    window.resizable(False, False)
    window.config(bg=BACKGROUND)
    assets = Path(__file__).parent

    # Фон лежит под обычными виджетами Tkinter.
    try:
        sunset = PhotoImage(file=str(assets / "sunset.png"))
        Label(window, image=sunset, bg=BACKGROUND, bd=0).place(relx=0.5, rely=0.5, anchor="center")
    except TclError:
        pass

    title = Frame(window, bg=PANEL)
    title.pack(anchor="w", padx=30, pady=(24, 20))
    try:
        logo = PhotoImage(file=str(assets / "logo.png"))
        window.iconphoto(True, logo)
        Label(title, image=logo, bg=PANEL, bd=0).pack(side="left", padx=(9, 0), pady=5)
    except TclError:
        pass
    Label(title, text="СИСТЕМНЫЙ МОНИТОР", bg=PANEL, fg=CREAM,
          font=("Impact", 25), padx=14, pady=6).pack(side="left")

    indicators = Frame(window, bg="#67425c")
    indicators.pack(fill="x", padx=30)
    labels = {}
    models = {}
    for column, name in enumerate(METRICS):
        indicators.columnconfigure(column, weight=1, uniform="indicators")
        card = Frame(indicators, bg=PANEL)
        card.grid(row=0, column=column, sticky="nsew", padx=1, pady=1)
        number = Label(card, text="—", bg=PANEL, fg=TEXT, font=("Impact", 25))
        number.pack(anchor="w", padx=12, pady=(6, 0))
        Label(card, text=name, bg=PANEL, fg=ROSE, font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=12)
        model = Label(card, text="Определяю…", bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                      justify="left", wraplength=195, anchor="nw")
        model.pack(fill="x", padx=12, pady=(2, 8))
        labels[name] = number
        models[name] = model

    disk_label = Label(window, bg=PANEL, fg=MUTED, font=("Segoe UI", 10), padx=11, pady=4)
    disk_label.pack(anchor="w", padx=30, pady=(4, 10))

    temperatures = Frame(window, bg=PANEL, highlightbackground="#97697d", highlightthickness=1)
    temperatures.pack(fill="x", padx=30)
    Label(temperatures, text="Температуры", anchor="w", bg=CREAM, fg=PANEL,
          font=("Segoe UI", 11, "bold"), padx=10, pady=3).pack(fill="x")
    readings_frame = Frame(temperatures, bg=PANEL)
    readings_frame.pack(fill="x", padx=10, pady=4)
    Label(readings_frame, text="Читаю датчики…", bg=PANEL, fg=MUTED).pack(anchor="w")

    history_frame = Frame(window, bg=PANEL, highlightbackground="#97697d", highlightthickness=1)
    history_frame.pack(fill="both", expand=True, padx=30, pady=(10, 26))
    Label(history_frame, text="История за 60 секунд", anchor="w", bg=CREAM, fg=PANEL,
          font=("Segoe UI", 11, "bold"), padx=10, pady=3).pack(fill="x")
    legend = Frame(history_frame, bg=PANEL)
    legend.pack(anchor="w", padx=4, pady=3)
    for name, color in METRICS.items():
        Label(legend, text=f"● {name}", bg=PANEL, fg=color).pack(side="left", padx=6)
    chart = make_chart(history_frame)
    chart.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    history = {}
    for name in METRICS:
        history[name] = deque(maxlen=65)
    gpu_results = Queue()
    hardware_results = Queue()
    temperature_results = Queue()
    stopped = Event()
    gpu = None

    # Модели комплектующих читаются один раз и выводятся под процентами.
    def sample_hardware():
        hardware_results.put(read_hardware_names())

    def show_hardware():
        try:
            names = hardware_results.get_nowait()
        except Empty:
            window.after(250, show_hardware)
            return
        for name, description in names.items():
            models[name].config(text=description)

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
                          wraplength=window.winfo_width() - 84, justify="left")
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
    Thread(target=sample_hardware, daemon=True).start()
    Thread(target=sample_temperatures, daemon=True).start()
    window.after(1000, update_values)
    window.after(250, show_hardware)
    window.after(250, update_temperatures)
    window.after(50, animate_chart)
    try:
        window.mainloop()
    finally:
        stopped.set()
