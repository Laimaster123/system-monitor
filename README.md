# Системный монитор

Монитор на Python и Tkinter показывает загрузку ЦП, использование памяти и заполненность дисков. На Windows доступны загрузка ГПУ, локальные тома и температуры от LibreHardwareMonitor. Кнопка «Процессы» открывает прокручиваемый рейтинг по выбранному показателю. Главная панель хранит короткую историю замеров и экспортирует CSV.

## Как открыть готовую программу

- **Windows x64.** Открой файл `SystemMonitor-…-Windows-AMD64.exe`.
- **macOS на Apple Silicon.** Распакуй `SystemMonitor-…-macOS-arm64.zip` и открой `SystemMonitor.app`.

Python, Tkinter и psutil уже входят в готовые сборки. Для обычного запуска устанавливать их вручную не нужно.

В Windows готовая сборка читает температуры через встроенную LibreHardwareMonitorLib. Для некоторых датчиков ЦП нужен драйвер [PawnIO](https://pawnio.eu/) и разрешение администратора. Доступность температуры зависит от датчиков и драйверов конкретного ПК. Данные отдельно запущенного LibreHardwareMonitor тоже поддерживаются. [Сведения о библиотеке и лицензии](temperature_reader/Notices.txt).

## Как запустить файлы Python

Для запуска из исходников нужны Python с Tkinter и пакет psutil.

- Windows — `py -m pip install psutil`, затем `py windows_main.py`.
- macOS — `python3 -m pip install psutil`, затем `python3 macos_main.py`.

## Код

- `windows_main.py` и `macos_main.py` запускают панель с модулем своей системы.
- `dashboard.py`, `chart.py` и `controls.py` строят главное окно и его график.
- `measurements.py`, `windows_system.py`, `macos_system.py` и `windows_sensors.py` получают системные показатели.
- `process_activity.py` рисует таблицу, `process_data.py` собирает и сортирует процессы.
- `version.py` хранит версию и имя репозитория. `updates.py` в фоне проверяет последний опубликованный GitHub Release и по кнопке открывает его страницу.

## Как пересобрать программу

На целевой ОС установи зависимости командой `python -m pip install -r requirements-build.txt` и выполни `python build.py`. Для пересборки версии Windows x64 нужен .NET SDK, чтобы собрать модуль датчиков. Готовый файл появится в `dist`. Workflow **Сборка монитора** собирает обе версии на GitHub Actions. Публикация Releases выполняется отдельно. Теги стабильных выпусков имеют вид `v1.0.1`.
