from queue import Empty, Queue
from threading import Thread
from tkinter import Frame, Label, Toplevel, ttk

import psutil

from controls import set_pointer
from process_data import ProcessSampler


PANEL = "#2c2133"
CREAM = "#ffe1bf"
MUTED = "#c9aec3"
UNITS = {"ЦП": "%", "ГПУ": "%", "ОЗУ": "МиБ", "Диск": "МиБ/с"}
DESCRIPTIONS = {
    "ЦП": "Доля процессорного времени по всем логическим ядрам",
    "ГПУ": "Загрузка самого занятого графического блока процесса",
    "ОЗУ": "Объём физической памяти процесса",
    "Диск": "Скорость чтения и записи процесса по всем томам",
}


class ActivityWindow(Toplevel):
    def __init__(self, parent, metric, backend, gpu_snapshot):
        super().__init__(parent)
        self.title("Активность процессов")
        self.geometry("720x580")
        self.minsize(520, 360)
        self.configure(bg=PANEL)
        set_pointer(self)
        self.gpu_snapshot = gpu_snapshot
        self.results = Queue()
        self.pending = False
        self.timer = None
        self.last_gpu_stamp = None
        self.rows = {}

        header = Frame(self, bg=PANEL)
        header.pack(fill="x", padx=16, pady=(13, 7))
        Label(header, text="Активность процессов", font=("TkDefaultFont", 20, "bold"),
              bg=PANEL, fg=CREAM).pack(side="left")
        self.picker = ttk.Combobox(header, values=backend.process_metrics, state="readonly", width=9)
        self.picker.pack(side="right")
        self.picker.bind("<<ComboboxSelected>>", self.change_metric)
        self.hint = Label(self, bg=PANEL, fg=MUTED, anchor="w")
        self.hint.pack(fill="x", padx=17, pady=(0, 9))

        content = Frame(self, bg=PANEL)
        content.pack(fill="both", expand=True, padx=16)
        style = ttk.Style(self)
        style.configure("Activity.Treeview", background="#211827", fieldbackground="#211827",
                        foreground=CREAM, rowheight=25)
        style.map("Activity.Treeview", background=[("selected", "#5d3b58")])
        self.table = ttk.Treeview(content, columns=("pid", "value"), show="tree headings",
                                  selectmode="browse", style="Activity.Treeview")
        self.table.heading("#0", text="Процесс")
        self.table.heading("pid", text="PID")
        self.table.column("#0", width=285, stretch=True)
        self.table.column("pid", width=65, anchor="e", stretch=False)
        self.table.column("value", width=110, anchor="e", stretch=False)
        scrollbar = ttk.Scrollbar(content, orient="vertical", command=self.table.yview)
        scrollbar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.show_process_name)

        self.status = Label(self, bg=PANEL, fg=MUTED, anchor="w")
        self.status.pack(fill="x", padx=17, pady=(6, 0))
        self.process_name = Label(self, bg=PANEL, fg=CREAM, anchor="w")
        self.process_name.pack(fill="x", padx=17, pady=(2, 10))

        self.metric = ""
        self.select_metric(metric if metric in backend.process_metrics else "ЦП")
        self.refresh()

    def destroy(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
        super().destroy()

    def select_metric(self, metric):
        if metric in self.picker["values"] and metric != self.metric:
            self.picker.set(metric)
            self.change_metric()

    def change_metric(self, event=None):
        self.metric = self.picker.get()
        self.sampler = ProcessSampler()
        self.last_gpu_stamp = None
        self.hint.config(text=DESCRIPTIONS[self.metric])
        self.table.heading("value", text=f"Нагрузка, {UNITS[self.metric]}")
        self.show_rows([])
        self.status.config(text="Собираю показания…")

    def read_rows(self, sampler, metric, gpu_loads):
        try:
            if gpu_loads is None:
                rows, error = [], "Windows не передала счётчики ГПУ"
            else:
                _, rows = sampler.read(metric, gpu_loads)
                error = ""
        except (psutil.Error, OSError):
            rows, error = [], "Не удалось получить список процессов"
        self.results.put((sampler, rows, error))

    # Показания читаются в фоне, а таблицу меняет только поток Tkinter.
    def refresh(self):
        try:
            sampler, rows, error = self.results.get_nowait()
        except Empty:
            pass
        else:
            self.pending = False
            if sampler is self.sampler:
                self.show_rows(rows)
                self.status.config(text=error or f"Активных процессов: {len(rows)}")

        if not self.pending:
            if self.metric != "ГПУ":
                self.start_read({})
            else:
                stamp, loads = self.gpu_snapshot()
                if stamp is not None and stamp != self.last_gpu_stamp:
                    self.last_gpu_stamp = stamp
                    self.start_read(loads)
        self.timer = self.after(1000, self.refresh)

    def start_read(self, gpu_loads):
        self.pending = True
        Thread(target=self.read_rows, args=(self.sampler, self.metric, gpu_loads), daemon=True).start()

    def show_rows(self, rows):
        old_rows = set(self.table.get_children())
        offset = self.table.yview()[0]
        self.rows = {}
        for position, (key, name, value) in enumerate(rows):
            item = str(key)
            self.rows[item] = name
            text = f"{position + 1:>2}   {name}"
            values = (key[0], f"{value:.2f}")
            if item in old_rows:
                self.table.item(item, text=text, values=values)
                self.table.move(item, "", position)
                old_rows.remove(item)
            else:
                self.table.insert("", position, iid=item, text=text, values=values)
        if old_rows:
            self.table.delete(*old_rows)
        self.table.yview_moveto(offset)
        self.show_process_name()

    def show_process_name(self, event=None):
        selection = self.table.selection()
        name = self.rows.get(selection[0], "") if selection else ""
        self.process_name.config(text=name)
