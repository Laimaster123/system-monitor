from pathlib import Path
from tkinter import Canvas, TclError
from tkinter.font import Font


def set_pointer(window):
    # Tk загружает курсор из файла. На старых сборках остаётся системный.
    folder = Path(__file__).resolve().parent
    system = window.tk.call("tk", "windowingsystem")
    filename = {"win32": "sunset_pointer.cur", "aqua": "sunset_pointer.png"}.get(system)
    if filename is not None:
        try:
            window.config(cursor=("@" + (folder / filename).as_posix(),))
        except TclError:
            return False
        return True
    return False


# Общая кнопка для боковой панели и действий над графиком.
class ActionButton(Canvas):
    def __init__(self, parent, title, function, color, foreground, anchor, font):
        self.text_font = Font(root=parent, font=font)
        super().__init__(parent, width=self.text_font.measure(title) + 24, height=31,
                         bg=color, highlightthickness=0, takefocus=True)
        self.function = function
        self.anchor = anchor
        self.hovered = False
        self.focused = False
        self.border = self.create_rectangle(1, 1, 1, 1, outline="")
        self.label = self.create_text(0, 0, text=title, fill=foreground,
                                      font=self.text_font, anchor=anchor)
        self.bind("<Configure>", self.draw)
        self.bind("<ButtonRelease-1>", self.click)
        self.bind("<Return>", self.click)
        self.bind("<space>", self.click)
        self.bind("<Enter>", self.pointer_changed)
        self.bind("<Leave>", self.pointer_changed)
        self.bind("<FocusIn>", self.focus_changed)
        self.bind("<FocusOut>", self.focus_changed)

    def set_style(self, color, foreground, label=None):
        self.config(bg=color)
        self.itemconfigure(self.label, fill=foreground)
        if label is not None:
            self.itemconfigure(self.label, text=label)
            self.config(width=self.text_font.measure(label) + 24)
        self.draw()

    def draw(self, event=None):
        width, height = self.winfo_width(), self.winfo_height()
        x = 12 if self.anchor == "w" else width / 2
        self.coords(self.label, x, height / 2)
        self.coords(self.border, 1, 1, width - 2, height - 2)
        color = "#ffe1bf" if self.focused else "#a67994" if self.hovered else ""
        self.itemconfigure(self.border, outline=color)

    def click(self, event):
        if event is not None and event.type.name == "ButtonRelease":
            if not (0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()):
                return
        self.focus_set()
        self.function()

    def pointer_changed(self, event):
        self.hovered = event.type.name == "Enter"
        self.draw()

    def focus_changed(self, event):
        self.focused = event.type.name == "FocusIn"
        self.draw()
