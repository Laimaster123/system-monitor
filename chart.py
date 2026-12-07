from tkinter import Canvas


METRICS = {
    "ЦП": "#ff83a6",
    "ГПУ": "#cea3ff",
    "ОЗУ": "#ffcb98",
    "Системный диск": "#8fdbda",
}


def make_chart(parent):
    chart = Canvas(parent, bg="#1a1524", highlightthickness=0)
    chart.bind("<Configure>", draw_grid)
    return chart


def draw_grid(event):
    chart = event.widget
    right = event.width - 15
    bottom = event.height - 23
    chart.delete("grid")
    for percent in (0, 25, 50, 75, 100):
        y = bottom - percent / 100 * (bottom - 12)
        chart.create_line(42, y, right, y, fill="#453a4d", tags="grid")
        chart.create_text(35, y, text=f"{percent}%", fill="#c5b5c8", anchor="e", tags="grid")
    for seconds in (60, 45, 30, 15, 0):
        x = right - seconds / 60 * (right - 42)
        chart.create_line(x, 12, x, bottom, fill="#453a4d", tags="grid")
        chart.create_text(x, bottom + 12, text=f"{-seconds} с", fill="#c5b5c8", tags="grid")


def draw_chart(chart, history, now):
    right = chart.winfo_width() - 15
    bottom = chart.winfo_height() - 23
    chart.delete("line")
    if right <= 42 or bottom <= 12:
        return

    # История сдвигается по времени, новые точки появляются раз в секунду.
    for name, color in METRICS.items():
        points = []
        for stamp, percent in history[name]:
            if now - stamp > 60:
                continue
            if percent is None:
                if len(points) >= 4:
                    chart.create_line(*points, fill=color, width=2, tags="line")
                points = []
                continue
            x = right - (now - stamp) / 60 * (right - 42)
            y = bottom - percent / 100 * (bottom - 12)
            points.extend((x, y))
        if len(points) >= 4:
            chart.create_line(*points, fill=color, width=2, tags="line")
        if points:
            x, y = points[-2:]
            chart.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline="", tags="line")
