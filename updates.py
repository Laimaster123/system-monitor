import json
import re
from queue import Empty, Queue
from threading import Thread
from tkinter import messagebox
from urllib.parse import quote
from urllib.request import Request, urlopen
import webbrowser

from version import REPOSITORY, VERSION


def version_number(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", tag):
        return None
    return tuple(int(part) for part in tag.lstrip("v").split("."))


def latest_update(repository, current):
    if not repository:
        return None
    api_url = f"https://api.github.com/repos/{repository}/releases/latest"
    request = Request(api_url, headers={"Accept": "application/vnd.github+json",
                                        "User-Agent": "SystemMonitor/" + current})
    try:
        with urlopen(request, timeout=4) as response:
            release = json.load(response)
        tag = release["tag_name"]
        latest = version_number(tag)
        installed = version_number(current)
        if latest and installed and latest > installed:
            return tag, f"https://github.com/{repository}/releases/tag/{quote(tag, safe='')}"
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def check_updates(window):
    if not REPOSITORY:
        return
    results = Queue()

    def find_release():
        results.put(latest_update(REPOSITORY, VERSION))

    # Сеть проверяется в фоне. Диалог открывается в потоке окна.
    def show_result():
        try:
            update = results.get_nowait()
        except Empty:
            window.after(200, show_result)
            return
        if update:
            tag, url = update
            if messagebox.askyesno("Обновление монитора",
                                   f"Доступна версия {tag}. Открыть страницу релиза?",
                                   parent=window):
                webbrowser.open(url)

    Thread(target=find_release, daemon=True).start()
    window.after(200, show_result)
