"""Собирает страницу и открывает её в браузере — по двойному щелчку.

Вызывается из ОТКРЫТЬ-САЙТ.bat. Русский текст живёт здесь, а не в .bat:
cmd читает пакетные файлы в системной кодировке и ломает UTF-8.

Пользователь получает:
  — свежую сборку объекта (если data.yaml менялся);
  — открытую в браузере страницу по умолчанию;
  — в консоли путь к файлу и понятную подсказку, если что-то не так.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Запускается как tools/open.py — корень проекта на уровень выше.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from generate import BUILD_DIR, main as generate_main  # noqa: E402


def _safe_console() -> None:
    """Консоль Windows может не уметь UTF-8 — тогда не падаем, а заменяем."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def newest_page() -> Path | None:
    """Самый свежий build/<токен>/index.html."""
    if not BUILD_DIR.is_dir():
        return None
    pages = [p / "index.html" for p in BUILD_DIR.iterdir()
             if (p / "index.html").is_file()]
    if not pages:
        return None
    return max(pages, key=lambda p: p.stat().st_mtime)


def open_in_browser(page: Path) -> bool:
    """Пробует штатный webbrowser, затем — системное открытие файла."""
    try:
        import webbrowser
        if webbrowser.open(page.as_uri()):
            return True
    except Exception:
        pass
    try:
        if sys.platform == "win32":
            os.startfile(str(page))  # noqa: S606
            return True
        if sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", str(page)])
            return True
        import subprocess
        subprocess.Popen(["xdg-open", str(page)])
        return True
    except Exception:
        return False


def main() -> int:
    _safe_console()
    print()
    print("  ТЕХНАДЗОР — личный кабинет объекта")
    print("  " + "-" * 46)
    print()

    code = generate_main([])
    if code != 0:
        print()
        print("  [!] Сборка не удалась. Что делать:")
        print("      — прочитайте сообщение об ошибке выше;")
        print("      — проверьте файл data.yaml в папке объекта;")
        print("      — полная инструкция: ИНСТРУКЦИЯ-ОПЕРАТОРА.md")
        print()
        return code

    page = newest_page()
    if page is None:
        print()
        print("  [!] Не найдено ни одного собранного объекта.")
        print("      Проверьте, что в папке «объекты» есть объект с data.yaml")
        print()
        return 1

    print()
    print("  Открываю в браузере:")
    print(f"  {page}")
    print()

    if open_in_browser(page):
        print("  Готово — страница открыта.")
        print()
        print("  Подсказка: чтобы адрес был как на хостинге (/o/<токен>/),")
        print("  запустите ЗАПУСТИТЬ-СЕРВЕР.bat")
    else:
        print("  [!] Браузер не открылся автоматически.")
        print("      Скопируйте путь выше в адресную строку браузера.")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
