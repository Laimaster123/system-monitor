name = "macOS"
has_sensors = False
process_metrics = ("ЦП", "ОЗУ")


def preferred_disk(home_folder):
    return "Домашний том"


def disk_paths(home_folder):
    return {preferred_disk(home_folder): home_folder}
