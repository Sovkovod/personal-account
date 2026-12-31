"""Локальный сервер: смотреть страницу объекта так, как её увидит клиент.

Зачем нужен, если страница открывается и двойным кликом:
  — адрес получается такой же, как на хостинге: /o/<токен>/
  — работают .htaccess-заголовки в проверках, относительные пути, HTTPS-логика;
  — видно настоящий сетевой вес первой загрузки.

Запуск:
    python tools/serve.py            # http://127.0.0.1:8791
    python tools/serve.py 9000       # другой порт

Остановить: Ctrl+C в этом окне.
"""
from __future__ import annotations

import os
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(WS, "docs")
PUBLIC_PREFIX = "o"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8791


def _safe_console() -> None:
    """Консоль Windows может не уметь UTF-8 — тогда не падаем, а заменяем."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


class Handler(SimpleHTTPRequestHandler):
    """Отдаёт docs/ (там лежит o/<токен>/) и не даёт браузеру кэшировать."""

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, must-revalidate")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        super().end_headers()

    def list_directory(self, path):
        """Никаких листингов: иначе /o/ покажет токены всех клиентов.

        Страница объекта — всегда /o/<токен>/index.html; если index.html
        нет, значит запрошен каталог, и отдавать там нечего."""
        self.send_error(404, "Not Found")
        return None

    def log_message(self, fmt, *args):
        # Только код и путь — без шума в консоли
        # send_error() зовёт log_message с двумя аргументами, поэтому
        # не индексируем наугад.
        sys.stderr.write("  " + (fmt % args if args else fmt) + "\n")


def find_token() -> str:
    o_dir = os.path.join(SITE, PUBLIC_PREFIX)
    if not os.path.isdir(o_dir):
        return ""
    for name in sorted(os.listdir(o_dir)):
        if os.path.isfile(os.path.join(o_dir, name, "index.html")):
            return name
    return ""


def main() -> int:
    _safe_console()
    if not os.path.isdir(SITE):
        print("Папка docs/ не найдена — сначала запустите: python generate.py")
        return 1

    token = find_token()
    handler = partial(Handler, directory=SITE)
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), handler)

    print()
    print("  Технадзор — просмотр страницы объекта")
    print("  " + "-" * 46)
    if token:
        print(f"  Страница объекта:  http://127.0.0.1:{PORT}/{PUBLIC_PREFIX}/{token}/")
    else:
        print("  [!] Объекты не собраны. Запустите: python generate.py")
    print(f"  Вся папка docs/:   http://127.0.0.1:{PORT}/")
    print()
    print("  Остановить: Ctrl+C")
    print()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Сервер остановлен.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
