from os import environ
from pathlib import Path
from tkinter import Frame, Label, PhotoImage, Tk

import psutil


def main():
    window = Tk()
    window.title("Системный монитор")
    window.geometry("860x520")
    window.resizable(False, False)
    window.config(bg="#4a263d")

    images = Path(__file__).with_name("assets")
    sunset = PhotoImage(file=str(images / "sunset.png"))
    logo = PhotoImage(file=str(images / "logo.png"))
    window.iconphoto(True, logo)
    Label(window, image=sunset, borderwidth=0).place(relx=0.5, rely=0.5, anchor="center")

    header = Frame(window, bg="#2c2133", padx=12, pady=6)
    header.pack(anchor="w", padx=30, pady=(25, 30))
    Label(header, image=logo, bg="#2c2133").pack(side="left")
    Label(header, text="СИСТЕМНЫЙ МОНИТОР", font=("Impact", 25),
          bg="#2c2133", fg="#ffe1bf", padx=10).pack(side="left")

    cards = Frame(window, bg="#97697d")
    cards.pack(fill="x", padx=30)
    labels = {}
    disk_path = environ.get("SystemDrive", "") + "/"
    disk_name = f"Системный диск {disk_path.rstrip('/')}"

    # Три одинаковые карточки с процентами.
    for index, name in enumerate(("ЦП", "ОЗУ", disk_name)):
        cards.columnconfigure(index, weight=1, uniform="cards")
        card = Frame(cards, bg="#2c2133", padx=12, pady=12)
        card.grid(row=0, column=index, sticky="nsew", padx=1, pady=1)
        number = Label(card, text="—", bg="#2c2133", fg="#fff4ed", font=("Impact", 34))
        number.pack(anchor="w")
        Label(card, text=name, bg="#2c2133", fg="#ff94b1",
              font=("Segoe UI", 11, "bold")).pack(anchor="w")
        labels[name] = number

    disk_details = Label(window, bg="#2c2133", fg="#ffe1bf",
                         font=("Segoe UI", 10), padx=10, pady=5)
    disk_details.pack(anchor="w", padx=30, pady=9)

    # Получаем три значения и назначаем следующий замер.
    def update():
        cpu_percent = psutil.cpu_percent()
        ram_percent = psutil.virtual_memory().percent
        labels["ЦП"].config(text=f"{cpu_percent:.1f} %")
        labels["ОЗУ"].config(text=f"{ram_percent:.1f} %")

        try:
            disk = psutil.disk_usage(disk_path)
        except OSError:
            labels[disk_name].config(text="—")
            disk_details.config(text="Системный диск недоступен")
        else:
            labels[disk_name].config(text=f"{disk.percent:.1f} %")
            free = disk.free / 1024**3
            total = disk.total / 1024**3
            disk_details.config(text=f"Свободно {free:.1f} из {total:.1f} ГиБ")

        window.after(1000, update)

    psutil.cpu_percent()
    window.after(1000, update)
    window.mainloop()


if __name__ == "__main__":
    main()
