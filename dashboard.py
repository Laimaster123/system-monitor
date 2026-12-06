from collections import deque
import csv
from datetime import datetime
from os.path import expanduser
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic, time
from tkinter import Canvas, Frame, Label, PhotoImage, TclError, Tk, Toplevel
from tkinter import filedialog, font, messagebox, ttk

import psutil

from chart import HistoryChart, METRICS
from measurements import read_disks, uptime_text
from controls import ActionButton, set_pointer
from updates import check_updates
from version import VERSION
from windows_sensors import model_key


SIDEBAR = "#261b2b"
CARD = "#2c2133"
CREAM = "#ffe1bf"
ROSE = "#ff94b1"
WHITE = "#fff4ed"
MUTED = "#c9aec3"
BORDER = "#79546e"
TRACK = "#4a354e"
APP_DIR = Path(__file__).resolve().parent


# Цвета показателей
def load_color(percent):
    shade = round(85 + 170 * (100 - percent) / 100)
    return f"#ff{shade:02x}{shade:02x}"


def temperature_color(degrees):
    if degrees < 40:
        return "#83c7ff"
    if degrees < 75:
        return "#89e8a9"
    return "#ff797d"


def percent_text(percent):
    if percent is None:
        return "—"
    return f"{percent:g}%"


def gpu_temperature_rows(adapters, readings):
    gpu_sensors = [sensor for sensor in readings if sensor["type"] != "Cpu"]
    rows = []
    for name in adapters:
        for index, sensor in enumerate(gpu_sensors):
            if model_key(name) == model_key(sensor["name"]):
                rows.append(temperature_row(name, sensor))
                gpu_sensors.pop(index)
                break
        else:
            rows.append((name, None))
    for sensor in gpu_sensors:
        rows.append(temperature_row(sensor["name"], sensor))
    return rows


def temperature_row(name, sensor):
    suffixes = {"hotspot": " · горячая точка", "package": " · кристалл", "soc_vr": " · питание SoC"}
    name += suffixes.get(sensor.get("temperature_kind"), "")
    return name, sensor["value"]


# Карточка компонента
class MetricCard(Frame):
    def __init__(self, parent, name, subtitle, heading_font, value_font, small_font):
        super().__init__(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        self.name = Label(self, text=name, bg=CARD, fg=WHITE, font=heading_font)
        self.name.pack(anchor="w", padx=12, pady=(8, 0))

        self.number = Label(self, text="—", bg=CARD, fg=WHITE, font=value_font)
        self.number.pack(anchor="w", padx=10)

        self.note = Label(self, text=subtitle, bg=CARD, fg=MUTED, font=small_font)
        self.note.pack(anchor="w", padx=12)
        self.bar = Canvas(self, height=6, bg=TRACK, highlightthickness=0)
        self.bar.pack(fill="x", padx=12, pady=(7, 9))
        self.fill = self.bar.create_rectangle(0, 0, 0, 6, outline="", fill=ROSE)
        self.position = 0
        self.target = 0

    def update_value(self, value):
        self.number.config(text=percent_text(value))
        if value is None:
            self.name.config(fg=WHITE)
            self.target = 0
        else:
            self.target = value
            self.name.config(fg=load_color(value))

    def animate(self):
        difference = self.target - self.position
        if abs(difference) < 0.1:
            self.position = self.target
        else:
            self.position += difference * 0.18
        self.bar.coords(self.fill, 0, 0, self.bar.winfo_width() * self.position / 100, 6)


def run(backend):
    display_delay = 1.1
    # Состояние и история измерений
    def record(name, value, stamp):
        cards[name].update_value(value)
        history[name].append((stamp, value))


    def update_values():
        stamp = monotonic()
        memory = psutil.virtual_memory()
        record("ЦП", psutil.cpu_percent(), stamp)
        record("ОЗУ", memory.percent, stamp)
        update_disks(stamp)
        cards["ОЗУ"].note.config(text=f"Доступно {memory.available / 1024**3:.1f} ГиБ")

        uptime.config(text=uptime_text(boot_time))
        root.after(1000, update_values)


    # Локальные диски и история каждого тома
    def update_disks(stamp):
        nonlocal disk_usage, selected_disk
        disk_usage = read_disks(backend.disk_paths)
        for name, samples in disk_history.items():
            if name not in disk_usage and samples and samples[-1][1] is not None:
                samples.append((stamp, None))
        for name, usage in disk_usage.items():
            if name not in disk_history:
                disk_history[name] = deque(maxlen=150)
            disk_history[name].append((stamp, usage.percent))

        choices = sorted(disk_usage)
        if tuple(disk_picker["values"]) != tuple(choices):
            disk_picker.config(values=choices)
        disk_picker.config(state="readonly" if choices else "disabled")
        if selected_disk not in disk_usage:
            selected_disk = (choices or [""])[0]
            if home_disk in disk_usage:
                selected_disk = home_disk
            disk_picker.set(selected_disk)
        show_disk()


    def select_disk(event):
        nonlocal selected_disk
        selected_disk = disk_picker.get()
        show_disk()


    def show_disk():
        card = cards["Диск"]
        disk = disk_usage.get(selected_disk)
        if disk is None:
            card.name.config(text="Диск")
            card.note.config(text="Нет доступных томов")
            card.update_value(None)
        else:
            card.name.config(text=f"Диск {selected_disk}")
            card.note.config(text=f"{disk.free / 1024**3:.1f} из {disk.total / 1024**3:.1f} ГиБ свободно")
            card.update_value(disk.percent)
        legend_labels["Диск"].config(text=f"●  {card.name.cget('text')}")


    def chart_history(data):
        disks = disk_history if frozen_time is None else frozen_disks
        return {**data, "Диск": disks.get(selected_disk, ())}


    def update_temperature(label, value, empty_text):
        if value is None:
            label.config(text=empty_text, fg=MUTED)
        else:
            label.config(text=f"{value:.1f} °C", fg=temperature_color(value))


    def redraw_temperatures():
        readings = latest_sensors["temperatures"]
        cpu_value = max((sensor["value"] for sensor in readings if sensor["type"] == "Cpu"), default=None)
        empty_text = "Нет данных" if latest_sensors["temperature_status"] else "—"
        update_temperature(cpu_temperature, cpu_value, empty_text)
        rows = gpu_temperature_rows(latest_sensors["cards"], readings) or [("ГПУ", None)]
        previous_count = len(gpu_rows)
        while len(gpu_rows) < len(rows):
            name_label = Label(thermal_row, bg=CARD, fg=WHITE, font=small_font)
            value_label = Label(thermal_row, bg=CARD, fg=MUTED, font=heading_font)
            row = len(gpu_rows) + 1
            name_label.grid(row=row, column=0, sticky="w")
            value_label.grid(row=row, column=1, sticky="e")
            gpu_rows.append((name_label, value_label))
        while len(gpu_rows) > len(rows):
            for label in gpu_rows.pop():
                label.destroy()
        for (name_label, value_label), (name, value) in zip(gpu_rows, rows):
            name_label.config(text=name)
            update_temperature(value_label, value, empty_text)
        if previous_count != len(rows):
            root.after_idle(arrange)


    # Опрос Windows вне потока интерфейса
    def publish_gpu(adapters, load):
        gpu_results.put((monotonic(), adapters, load))


    def update_gpu():
        root.after(100, update_gpu)
        try:
            stamp, adapters, load = gpu_results.get_nowait()
        except Empty:
            return

        record("ГПУ", load, stamp)
        cards["ГПУ"].note.config(text="Нет показаний" if load is None else "Самый загруженный блок")
        if adapters != latest_sensors["cards"]:
            latest_sensors["cards"] = adapters
            redraw_temperatures()
            refresh_details()


    def read_temperatures(adapters):
        try:
            result = backend.read_temperatures(adapters)
        except (OSError, RuntimeError, ValueError):
            result = [], "Не удалось обновить показания датчиков"
        temperature_results.put(result)


    def update_temperatures():
        if temperature_results.empty():
            root.after(200, update_temperatures)
            return

        temperatures, status = temperature_results.get()
        latest_sensors["temperatures"] = temperatures
        latest_sensors["temperature_status"] = status
        redraw_temperatures()
        cooling_note.config(text=status)
        refresh_details()
        root.after(5000, start_temperature_reading)


    def start_temperature_reading():
        Thread(target=read_temperatures, args=(latest_sensors["cards"],), daemon=True).start()
        root.after(200, update_temperatures)


    # Кнопки графика
    def select_metric(name):
        nonlocal selected_metric
        selected_metric = name
        for label, button in metric_buttons.items():
            active = label == name
            button.set_style(ROSE if active else TRACK, SIDEBAR if active else WHITE)
        chart_title.config(text="История нагрузки" if name == "Обзор" else f"История · {name}")
        for metric, label in legend_labels.items():
            label.config(fg=METRICS[metric] if metric in chart_names() else MUTED)


    def select_period(seconds):
        nonlocal period
        period = seconds
        for number, button in period_buttons.items():
            active = number == seconds
            button.set_style(ROSE if active else TRACK, SIDEBAR if active else WHITE)


    def toggle_pause():
        nonlocal frozen_time, frozen_history, frozen_disks
        if frozen_time is None:
            frozen_time = monotonic() - display_delay
            frozen_history = {name: list(samples) for name, samples in history.items()}
            frozen_disks = {name: list(samples) for name, samples in disk_history.items()}
            pause_button.set_style(ROSE, SIDEBAR, "Продолжить график")
        else:
            frozen_time = None
            frozen_history = None
            frozen_disks = None
            pause_button.set_style(TRACK, WHITE, "Пауза графика")


    def chart_names():
        if selected_metric == "Обзор":
            return chart_metrics
        return [selected_metric]


    def animate():
        if frozen_time is None:
            end = monotonic() - display_delay
            data = history
        else:
            end = frozen_time
            data = frozen_history

        chart.draw(chart_history(data), end, period, chart_names(),
                   auto_scale=selected_metric != "Обзор", scale_key=(selected_metric, selected_disk))

        for card in cards.values():
            card.animate()
        root.after(33, animate)


    def export_history():
        end = frozen_time if frozen_time is not None else monotonic() - display_delay
        data = frozen_history if frozen_history is not None else history
        data = chart_history(data)
        measurements = []
        for name in chart_names():
            series_name = name
            if name == "Диск" and selected_disk:
                series_name = f"Диск {selected_disk}"
            for stamp, value in data[name]:
                if end - period <= stamp <= end and value is not None:
                    measurements.append((stamp, series_name, value))
        if not measurements:
            messagebox.showinfo("История", "В выбранном интервале пока нет показаний.")
            return

        filename = filedialog.asksaveasfilename(defaultextension=".csv",
                                                initialfile="monitor.csv",
                                                filetypes=[("Файл CSV", "*.csv")])
        if not filename:
            return

        try:
            with open(filename, "w", encoding="utf-8-sig", newline="") as output:
                writer = csv.writer(output, delimiter=";")
                writer.writerow(["Время", "Компонент", "Значение (%)"])
                for stamp, name, value in sorted(measurements):
                    wall_time = datetime.fromtimestamp(clock_offset + stamp)
                    writer.writerow([wall_time.isoformat(sep=" ", timespec="milliseconds"),
                                     name, f"{value:g}".replace(".", ",")])
        except OSError as error:
            messagebox.showerror("Экспорт", str(error))
        else:
            messagebox.showinfo("Экспорт", f"Сохранено измерений: {len(measurements)}")


    # Сведения по отдельным датчикам
    def refresh_details():
        if details_window is None or not details_window.winfo_exists():
            return
        adapters = ", ".join(latest_sensors["cards"]) or "Нет данных"
        lines = [f"Графические адаптеры\n{adapters}", "", "Температуры"]
        readings = latest_sensors["temperatures"]
        for sensor in readings:
            if sensor["type"] == "Cpu":
                lines.append(f'{sensor["name"]}   {sensor["value"]:.1f} °C')
        for name, value in gpu_temperature_rows(latest_sensors["cards"], readings):
            temperature = "Нет данных" if value is None else f"{value:.1f} °C"
            lines.append(f"{name}   {temperature}")
        if len(lines) == 3:
            lines.append("Нет доступных показаний")
        detail_text.config(text="\n".join(lines))


    def open_details():
        nonlocal details_window, detail_text
        if details_window is None or not details_window.winfo_exists():
            details_window = Toplevel(root)
            details_window.title("Оборудование и датчики")
            details_window.config(bg=CARD)
            set_pointer(details_window)
            detail_text = Label(details_window, bg=CARD, fg=WHITE, font=body_font,
                                justify="left", wraplength=460)
            detail_text.pack(padx=22, pady=20, anchor="w")
            refresh_details()
        details_window.lift()


    # Размещение окна
    def make_panel():
        return Frame(backdrop, bg=CARD, highlightbackground=BORDER, highlightthickness=1)


    def position(panel, left, top, width, height):
        backdrop.coords(panel, left, top)
        backdrop.itemconfigure(panel, width=width, height=height)


    def arrange(event=None):
        width, height = backdrop.winfo_width(), backdrop.winfo_height()
        if background is not None:
            backdrop.coords(background_id, width / 2, min(height / 2, height - 460))

        margin, gap, nav_width = 16, 11, 182
        left = margin + nav_width + gap
        space = width - left - margin
        position(nav_id, margin, margin, nav_width, nav.winfo_reqheight())
        system_width = int(space * 0.69)
        position(system_id, left, margin, system_width, 94)
        position(disks_id, left + system_width + gap, margin, space - system_width - gap, 94)

        card_width = (space - 3 * gap) // 4
        for index, name in enumerate(cards):
            position(card_windows[name], left + index * (card_width + gap), 124, card_width, 122)
        cooling_height = max(89, cooling.winfo_reqheight())
        graph_top = 257 + cooling_height + gap
        position(cooling_id, left, 257, space, cooling_height)
        position(graph_id, left, graph_top, space, max(1, height - graph_top - margin))


    def action(parent, title, function, color=TRACK, foreground=WHITE, anchor="center"):
        return ActionButton(parent, title, function, color, foreground, anchor, small_font)


    root = Tk()
    root.title(f"Системный монитор · {VERSION}")
    root.geometry("1160x740")
    root.minsize(1000, 665)
    root.config(bg=SIDEBAR)
    set_pointer(root)

    installed_fonts = font.families(root)
    display_face = "Impact" if "Impact" in installed_fonts else "Arial"
    body_face = "Segoe UI" if "Segoe UI" in installed_fonts else "Arial"
    heading_font = (body_face, 11, "bold")
    body_font = (body_face, 11)
    small_font = (body_face, 9)
    value_font = (display_face, 27)

    backdrop = Canvas(root, bg="#69435f", highlightthickness=0)
    backdrop.pack(fill="both", expand=True)
    try:
        background = PhotoImage(file=str(APP_DIR / "sunset.png"))
    except TclError:
        background = None
    if background is not None:
        background_id = backdrop.create_image(0, 0, image=background)

    nav = Frame(backdrop, bg=SIDEBAR, highlightbackground=BORDER, highlightthickness=1)
    nav_id = backdrop.create_window(0, 0, window=nav, anchor="nw")
    nav.columnconfigure(0, weight=1)
    Label(nav, text="СИСТЕМНЫЙ\nМОНИТОР", bg=SIDEBAR, fg=CREAM,
          font=(display_face, 21, "bold"), justify="left").grid(
        row=0, column=0, sticky="w", padx=12, pady=(16, 14))
    metric_buttons = {}
    chart_metrics = ["ЦП", "ГПУ", "ОЗУ", "Диск"]
    for row, name in enumerate(["Обзор"] + chart_metrics, start=1):
        button = action(nav, name, lambda metric=name: select_metric(metric), anchor="w")
        button.grid(row=row, column=0, sticky="ew", padx=10, pady=(0, 5))
        metric_buttons[name] = button
    action(nav, "Оборудование", open_details, anchor="w").grid(
        row=len(metric_buttons) + 1, column=0, sticky="ew", padx=10, pady=(8, 11))
    nav.bind("<Configure>", lambda event: backdrop.itemconfigure(nav_id, height=nav.winfo_reqheight()))

    system = make_panel()
    system_id = backdrop.create_window(0, 0, window=system, anchor="nw")
    Label(system, text="Система", bg=CARD, fg=CREAM, font=(display_face, 18)).pack(
        anchor="w", padx=12, pady=(5, 0))
    system_name = backend.name
    system_text = (f"{system_name}   /   {psutil.cpu_count()} лог. процессоров   /   "
                   f"{psutil.virtual_memory().total / 1024**3:.1f} ГиБ ОЗУ")
    Label(system, text=system_text, bg=CARD, fg=WHITE, font=body_font).pack(
        anchor="w", padx=12, pady=(2, 0))
    uptime = Label(system, text="Время работы   —", bg=CARD, fg=CREAM, font=heading_font)
    uptime.pack(anchor="w", padx=12, pady=(3, 5))

    disks_panel = make_panel()
    disks_id = backdrop.create_window(0, 0, window=disks_panel, anchor="nw")
    Label(disks_panel, text="Диски", bg=CARD, fg=CREAM, font=(display_face, 18)).pack(
        anchor="w", padx=12, pady=(5, 0))
    disk_picker = ttk.Combobox(disks_panel, state="disabled", width=13, font=body_font)
    disk_picker.pack(anchor="w", padx=12, pady=(5, 0))
    disk_picker.bind("<<ComboboxSelected>>", select_disk)

    cards = {}
    card_windows = {}
    for name, note in [("ЦП", "Процессор"), ("ГПУ", "Графический процессор"),
                       ("ОЗУ", "Оперативная память"), ("Диск", "Диск домашней папки")]:
        card = MetricCard(backdrop, name, note, heading_font, value_font, small_font)
        cards[name] = card
        card_windows[name] = backdrop.create_window(0, 0, window=card, anchor="nw")
    cooling = make_panel()
    cooling_id = backdrop.create_window(0, 0, window=cooling, anchor="nw")
    Label(cooling, text="Температуры", bg=CARD, fg=CREAM, font=heading_font).pack(
        anchor="w", padx=12, pady=(5, 0))
    thermal_row = Frame(cooling, bg=CARD)
    thermal_row.pack(fill="x", padx=12, pady=3)
    cpu_temperature = Label(thermal_row, text="—", bg=CARD, fg=MUTED, font=heading_font)
    cpu_name = Label(thermal_row, text="ЦП", bg=CARD, fg=WHITE, font=small_font)
    gpu_rows = []
    thermal_row.columnconfigure(0, weight=1)
    cpu_name.grid(row=0, column=0, sticky="w")
    cpu_temperature.grid(row=0, column=1, sticky="e")
    cooling_note = Label(cooling, text="Ожидание датчиков…",
                         anchor="w", bg=CARD, fg=MUTED, font=small_font)
    cooling_note.pack(fill="x", padx=12, pady=(0, 5))

    graph = make_panel()
    graph_id = backdrop.create_window(0, 0, window=graph, anchor="nw")
    graph_header = Frame(graph, bg=CARD)
    graph_header.pack(fill="x", padx=9, pady=(6, 4))
    chart_title = Label(graph_header, text="История нагрузки", bg=CARD, fg=CREAM,
                        font=(display_face, 16))
    chart_title.pack(side="left", padx=(3, 0))
    action(graph_header, "CSV", export_history).pack(side="right", padx=3)
    pause_button = action(graph_header, "Пауза графика", toggle_pause)
    pause_button.pack(side="right", padx=3)
    period_buttons = {}
    for seconds in (60, 30):
        button = action(graph_header, f"{seconds} с", lambda length=seconds: select_period(length))
        button.pack(side="right", padx=3)
        period_buttons[seconds] = button
    graph_legend = Frame(graph, bg=CARD)
    graph_legend.pack(fill="x", padx=12)
    legend_labels = {}
    for name in chart_metrics:
        label = Label(graph_legend, text=f"●  {name}", bg=CARD, fg=METRICS[name], font=small_font)
        label.pack(side="left", padx=(0, 12))
        legend_labels[name] = label
    chart = HistoryChart(graph)
    chart.pack(fill="both", expand=True, padx=9, pady=(3, 8))
    backdrop.bind("<Configure>", arrange)


    # Запуск измерений
    home_folder = expanduser("~")
    home_disk = backend.preferred_disk(home_folder)
    selected_disk = ""
    disk_usage = {}
    disk_history = {}
    frozen_disks = None
    boot_time = psutil.boot_time()
    clock_offset = time() - monotonic()
    history = {name: deque(maxlen=150) for name in METRICS if name != "Диск"}
    gpu_results = Queue()
    stopped = Event()
    temperature_results = Queue()
    latest_sensors = {"cards": [], "temperatures": [], "temperature_status": ""}
    details_window = None
    detail_text = None
    frozen_time = None
    frozen_history = None
    selected_metric = "Обзор"
    period = 60
    select_metric(selected_metric)
    select_period(period)

    psutil.cpu_percent()
    root.after(1000, update_values)
    redraw_temperatures()
    Thread(target=backend.monitor_gpu, args=(publish_gpu, stopped), daemon=True).start()
    root.after(100, update_gpu)
    start_temperature_reading()
    root.after(33, animate)
    root.after(600, check_updates, root)
    try:
        root.mainloop()
    finally:
        stopped.set()
