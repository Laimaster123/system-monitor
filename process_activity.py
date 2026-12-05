from queue import Empty, Queue
from sys import platform
from threading import Thread
from tkinter import Frame, Label, Toplevel, ttk

import psutil

from controls import set_pointer
from process_data import ProcessSampler


PANEL = "#2c2133"
CREAM = "#ffe1bf"
MUTED = "#c9aec3"
ROW_HEIGHT = 25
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
        self.rows = []
        self.first_row = 0
        self.selected = None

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
                        foreground=CREAM, rowheight=ROW_HEIGHT)
        style.map("Activity.Treeview", background=[("selected", "#5d3b58")])
        self.table = ttk.Treeview(content, columns=("pid", "value"), show="tree headings",
                                  selectmode="none", style="Activity.Treeview")
        self.table.heading("#0", text="Процесс")
        self.table.heading("pid", text="PID")
        self.table.column("#0", width=285, stretch=True)
        self.table.column("pid", width=65, anchor="e", stretch=False)
        self.table.column("value", width=110, anchor="e", stretch=False)
        self.scrollbar = ttk.Scrollbar(content, orient="vertical", command=self.scroll)
        self.scrollbar.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<Configure>", self.draw_rows)
        self.table.bind("<Button-1>", self.select_row)
        self.table.bind("<MouseWheel>", self.mouse_scroll)
        self.table.bind("<Button-4>", self.mouse_scroll)
        self.table.bind("<Button-5>", self.mouse_scroll)
        self.table.bind("<KeyPress>", self.move_selection)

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
        self.first_row = 0
        self.selected = None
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
        top_key = self.rows[self.first_row][0] if self.first_row and self.first_row < len(self.rows) else None
        positions = {key: index for index, (key, _, _) in enumerate(rows)}
        self.rows = rows
        if top_key in positions:
            self.first_row = positions[top_key]
        selected_position = positions.get(self.selected)
        self.selected = self.selected if selected_position is not None else None
        self.process_name.config(text=rows[selected_position][1] if selected_position is not None else "")
        self.draw_rows()

    def page_size(self):
        items = self.table.get_children()
        first = self.table.bbox(items[0]) if items else ()
        header = first[1] if first else ROW_HEIGHT
        return max(1, (self.table.winfo_height() - header - 2) // ROW_HEIGHT)

    # В таблицу Tkinter попадают только строки, видимые в окне.
    def draw_rows(self, event=None):
        page = self.page_size()
        total = len(self.rows)
        self.first_row = max(0, min(self.first_row, total - page))
        end = min(total, self.first_row + page)
        on_screen = self.rows[self.first_row:end]
        items = self.table.get_children()
        selected_item = ()
        for index, (key, name, value) in enumerate(on_screen):
            position = self.first_row + index
            text = f"{position + 1:>2}   {name}"
            values = (str(key[0]), f"{value:.2f}")
            item = str(index)
            if index < len(items):
                old_text, old_values = self.table.item(item, "text"), self.table.item(item, "values")
                if old_text != text or tuple(map(str, old_values)) != values:
                    self.table.item(item, text=text, values=values)
            else:
                self.table.insert("", "end", iid=item, text=text, values=values)
            if key == self.selected:
                selected_item = (item,)
        if len(on_screen) < len(items):
            self.table.delete(*items[len(on_screen):])
        if self.table.selection() != selected_item:
            self.table.selection_set(selected_item)
        self.table.yview_moveto(0)
        self.scrollbar.set(self.first_row / total if total else 0, end / total if total else 1)

    def scroll(self, action, amount, unit=None):
        if action == "moveto":
            self.first_row = round(float(amount) * len(self.rows))
        else:
            step = max(1, self.page_size() - 1) if unit == "pages" else 1
            self.first_row += int(amount) * step
        self.draw_rows()

    def mouse_scroll(self, event):
        if event.num in (4, 5):
            step = -3 if event.num == 4 else 3
        elif platform == "darwin":
            step = -event.delta
        else:
            step = -int(event.delta / 120) * 3
            if not step and event.delta:
                step = -1 if event.delta > 0 else 1
        self.scroll("scroll", step)
        return "break"

    def select_row(self, event):
        item = self.table.identify_row(event.y)
        if item:
            self.table.focus_set()
            self.pick(self.first_row + int(item))
            return "break"

    def move_selection(self, event):
        key = event.keysym
        if key not in ("Up", "Down", "Prior", "Next", "Home", "End") or not self.rows:
            return
        page = self.page_size()
        selected = next((i for i, row in enumerate(self.rows) if row[0] == self.selected), None)
        step = {"Up": -1, "Down": 1, "Prior": -page, "Next": page}
        if key == "Home":
            position = 0
        elif key == "End":
            position = len(self.rows) - 1
        else:
            position = self.first_row if selected is None else selected + step[key]
        self.pick(max(0, min(position, len(self.rows) - 1)))
        return "break"

    def pick(self, position):
        self.selected, name, _ = self.rows[position]
        self.process_name.config(text=name)
        page = self.page_size()
        if not self.first_row <= position < self.first_row + page:
            self.first_row = max(0, position - page + 1) if position > self.first_row else position
        self.draw_rows()
