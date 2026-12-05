from math import ceil, floor, log10
from tkinter import Canvas


PLOT = "#211827"
GRID = "#403344"
MUTED = "#bb9eb6"
METRICS = {
    "ЦП": "#ff83a6",
    "ГПУ": "#cea3ff",
    "ОЗУ": "#ffcb98",
    "Диск": "#8fdbda",
}


# Обе границы графика берутся из видимых показаний.
def axis_limits(values, unit):
    if not values:
        return 0, 100 if unit == "%" else 1

    smallest, largest = min(values), max(values)
    padding = max((largest - smallest) * 0.08, largest * 0.015, 0.001 if unit == "%" else 0.000001)
    lower = max(0, smallest - padding)
    upper = largest + padding
    if unit == "%":
        upper = min(100, upper)

    rough_step = (upper - lower) / 4
    power = 10 ** floor(log10(rough_step))
    step = ceil(rough_step / power) * power
    lower = max(0, floor(lower / step) * step)
    upper = ceil(upper / step) * step
    if unit == "%":
        upper = min(100, upper)
    return lower, upper


def next_axis(values, unit, current_axis):
    new_lower, new_upper = axis_limits(values, unit)
    if current_axis is None or not values:
        return new_lower, new_upper
    lower, upper = current_axis
    smallest, largest = min(values), max(values)
    # Оставляем шкалу на месте при небольших колебаниях.
    fits = lower <= smallest and largest <= upper
    span = upper - lower
    too_much_space = new_lower - lower > span * 0.25 or upper - new_upper > span * 0.25
    if fits and not too_much_space:
        return current_axis
    return new_lower, new_upper


# Соединяем соседние замеры и обрезаем линию по краям видимого интервала.
def visible_points(samples, start, end):
    lines = []
    line = []
    previous = None
    for stamp, value in samples:
        if value is None:
            if line:
                lines.append(line)
                line = []
            previous = None
        else:
            if previous is not None:
                old_stamp, old_value = previous
                if old_stamp < start < stamp:
                    part = (start - old_stamp) / (stamp - old_stamp)
                    line.append((start, old_value + part * (value - old_value)))
                if old_stamp < end < stamp:
                    part = (end - old_stamp) / (stamp - old_stamp)
                    line.append((end, old_value + part * (value - old_value)))
            if start <= stamp <= end:
                line.append((stamp, value))
            previous = stamp, value
        if stamp >= end:
            break
    if line:
        lines.append(line)
    return lines


class HistoryChart(Canvas):
    def __init__(self, parent):
        super().__init__(parent, bg=PLOT, highlightthickness=0, height=160)
        self.last_grid = None
        self.axis = None
        self.axis_key = None

    def draw(self, history, end, seconds, names, *, colors=METRICS, unit="%",
             auto_scale=False, scale_key=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 140 or height < 80:
            return

        left = 73 if auto_scale else 46
        right = width - 18
        top, bottom = 22, height - 31
        start = end - seconds
        traces = {name: visible_points(history[name], start, end) for name in names}

        if auto_scale:
            key = scale_key, unit, seconds
            if key != self.axis_key:
                self.axis = None
                self.axis_key = key
            values = [value for lines in traces.values() for line in lines for _, value in line]
            self.axis = next_axis(values, unit, self.axis)
            lower, upper = self.axis
        else:
            lower, upper = 0, 100

        grid = (seconds, lower, upper, unit, left, right, top, bottom)
        if self.last_grid != grid:
            self.draw_grid(grid)
        self.delete("trace")

        for name, lines in traces.items():
            color = colors[name]
            for line in lines:
                coords = []
                for stamp, value in line:
                    x = left + (stamp - start) / seconds * (right - left)
                    y = bottom - (value - lower) / (upper - lower) * (bottom - top)
                    coords.extend((x, y))
                if len(coords) >= 4:
                    self.create_line(*coords, fill=color, width=2.3,
                                     capstyle="round", joinstyle="round", tags="trace")
            if lines:
                x, y = coords[-2:]
                self.create_oval(x - 2.8, y - 2.8, x + 2.8, y + 2.8,
                                 fill=color, outline="", tags="trace")

    def draw_grid(self, grid):
        self.last_grid = grid
        seconds, lower, upper, unit, left, right, top, bottom = grid
        self.delete("grid")
        for tick in range(5):
            y = bottom - tick / 4 * (bottom - top)
            value = lower + tick / 4 * (upper - lower)
            label = f"{value:.5g}" + ("%" if unit == "%" else "")
            self.create_line(left, y, right, y, fill=GRID, tags="grid")
            self.create_text(left - 8, y, text=label, fill=MUTED,
                             anchor="e", font=("TkDefaultFont", 9), tags="grid")
        if unit != "%":
            self.create_text(left, 9, text=unit, fill=MUTED, anchor="w",
                             font=("TkDefaultFont", 8), tags="grid")
        for column in range(5):
            x = left + (right - left) * column / 4
            remaining = round(seconds * (4 - column) / 4)
            self.create_line(x, top, x, bottom, fill=GRID, tags="grid")
            self.create_text(x, bottom + 12, text=f"−{remaining} с" if remaining else "0",
                             fill=MUTED, font=("TkDefaultFont", 9), tags="grid")
