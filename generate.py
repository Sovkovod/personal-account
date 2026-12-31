#!/usr/bin/env python3
"""Генератор страницы объекта для сервиса технадзора ИЖС.

Запуск одной командой:

    python generate.py                 # все объекты из папки «объекты»
    python generate.py объекты/дом-луговое
    python generate.py --check объекты/дом-луговое   # только проверка данных
    python generate.py --new-token объекты/дом-луговое

Результат — папка build/<токен>/ с готовым index.html и ассетами.
Её содержимое заливается на хостинг как есть.
"""
from __future__ import annotations

import argparse
import os
import random
import re
import shutil
import string
import sys
import time
from pathlib import Path

# --- Пути -----------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
TEMPLATE_DIR = ROOT / "template"
OBJECTS_DIR = ROOT / "объекты"
BUILD_DIR = ROOT / "build"
ASSETS_DIRNAME = "assets"

# Дерево публикации: docs/o/<токен>/ — ровно так папка ляжет на хостинг,
# и адрес клиента получится https://домен/o/<токен>/
#
# Папка называется docs/, а не site/: GitHub Pages при публикации из ветки
# умеет отдавать только корень репозитория или папку /docs. Произвольное
# имя (например, site/) в настройках выбрать нельзя, поэтому публикуем
# из docs/ — так репозиторий и настройки Pages совпадают.
DOCS_DIR = ROOT / "docs"
PUBLIC_PREFIX = "o"

# Позволяет держать зависимости в .vendor внутри проекта
_vendor = ROOT / ".vendor"
if _vendor.is_dir() and str(_vendor) not in sys.path:
    sys.path.insert(0, str(_vendor))

# --- Цветной вывод (Windows-консоль понимает ANSI с Win10) ----------------
_ANSI = sys.platform != "win32" or os.environ.get("WT_SESSION") or os.environ.get("TERM")
if os.name == "nt" and not _ANSI:
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetConsoleMode(k.GetStdHandle(-11), 7)
        _ANSI = True
    except Exception:
        _ANSI = False


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _ANSI else text


def ok(text: str) -> str:
    return _c("32", text)


def warn(text: str) -> str:
    return _c("33", text)


def err(text: str) -> str:
    return _c("31", text)


def dim(text: str) -> str:
    return _c("90", text)


def bold(text: str) -> str:
    return _c("1", text)


# --- Файлы конфигурации хостинга -----------------------------------------
# Страница приватная: запрещаем индексацию на уровне сервера и встраивание
# в чужие iframe. Три файла — под три типа хостинга: .htaccess (Apache),
# _headers (Netlify/Cloudflare Pages), robots.txt (все остальные).
HOST_HTACCESS = """\
# Приватная страница объекта: закрыта от поисковых систем
<IfModule mod_headers.c>
  Header always set X-Robots-Tag "noindex, nofollow, noarchive, nosnippet"
  Header always set X-Content-Type-Options "nosniff"
  Header always set X-Frame-Options "SAMEORIGIN"
  Header always set Referrer-Policy "no-referrer"
</IfModule>

# Кэширование статики: шрифты и стили меняются редко
<IfModule mod_expires.c>
  ExpiresActive On
  ExpiresByType text/css "access plus 7 days"
  ExpiresByType application/javascript "access plus 7 days"
  ExpiresByType font/woff2 "access plus 365 days"
  ExpiresByType image/jpeg "access plus 30 days"
</IfModule>

# Никаких листингов каталогов: иначе закрытую папку с документами
# можно будет найти перебором имён.
Options -Indexes

DirectoryIndex index.html
"""

HOST_ROBOTS = """\
# Приватная страница объекта — индексация запрещена полностью.
# Ссылка на объект не должна попадать в поисковые системы.
User-agent: *
Disallow: /
"""

HOST_HEADERS = """\
/*
  X-Robots-Tag: noindex, nofollow, noarchive, nosnippet
  X-Content-Type-Options: nosniff
  X-Frame-Options: SAMEORIGIN
  Referrer-Policy: no-referrer
"""

# Корневая страница сайта. GitHub Pages в настройках показывает адрес корня
# (https://<логин>.github.io/<репозиторий>/) и без index.html отдаёт 404.
# Здесь — нейтральная заглушка без данных объектов: сам личный кабинет
# открывается по персональной ссылке /o/<токен>/.
ROOT_INDEX_HTML = """\
<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow, noarchive, nosnippet">
<title>Технадзор — личный кабинет объекта</title>
<style>
  :root { color-scheme: only light; }
  body {
    margin: 0; min-height: 100vh; display: grid; place-items: center;
    background: #F1F0EE; color: #1A1A1A; padding: 24px;
    font: 16px/1.6 "Onest", "Inter", system-ui, -apple-system,
      "Segoe UI", sans-serif;
  }
  .box { max-width: 40rem; }
  .label {
    margin: 0 0 12px; font-size: 12px; font-weight: 500;
    letter-spacing: .09em; text-transform: uppercase; color: #63635E;
  }
  h1 {
    margin: 0; font-size: clamp(26px, 4vw, 40px); font-weight: 500;
    line-height: 1.1; letter-spacing: -.03em;
  }
  p { margin: 16px 0 0; color: #63635E; }
  code { font: inherit; background: #EAE7E1; padding: 2px 6px; border-radius: 6px; }
</style>
</head>
<body>
  <main class="box">
    <p class="label">Технадзор</p>
    <h1>Личный кабинет объекта</h1>
    <p>Страница объекта открывается по персональной ссылке вида
       <code>/o/&lt;токен&gt;/</code>. Ссылку выдаёт инженер технадзора.</p>
    <p>Раздел закрыт от поисковых систем.</p>
  </main>
</body>
</html>
"""


# --- Токен ----------------------------------------------------------------
def new_token(length: int = 40) -> str:
    """Случайный токен: латиница + цифры, без похожих символов."""
    alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.SystemRandom().choice(alphabet) for _ in range(length))


# --- Обнаружение объектов -------------------------------------------------
def find_objects(target: Path | None) -> list[Path]:
    if target is None:
        if not OBJECTS_DIR.is_dir():
            return []
        return sorted(p for p in OBJECTS_DIR.iterdir()
                      if p.is_dir() and (p / "data.yaml").is_file())
    target = target.resolve()
    if target.is_file() and target.name in ("data.yaml", "data.yml"):
        return [target.parent]
    if target.is_dir():
        if (target / "data.yaml").is_file():
            return [target]
        found = sorted(p for p in target.iterdir()
                       if p.is_dir() and (p / "data.yaml").is_file())
        if found:
            return found
        raise SystemExit(err(f"\nВ папке {target} нет файла data.yaml.\n"))
    raise SystemExit(err(f"\nПуть не найден: {target}\n"))


def data_file(obj: Path) -> Path:
    for name in ("data.yaml", "data.yml"):
        if (obj / name).is_file():
            return obj / name
    raise SystemExit(err(f"\nВ папке {obj} нет файла data.yaml.\n"))


# --- Сборка страницы ------------------------------------------------------
SERVICE_NAMES = {"readme.md", "readme.txt", "thumbs.db", ".ds_store"}


def _is_service_file(rel: Path) -> bool:
    """Служебный файл рабочей папки — на хостинг не копируем.

    Оператор держит в assets/photos/ и assets/documents/ свои инструкции
    (README.md) и скрытые заготовки. Клиенту они не нужны: это не данные
    объекта, а подсказки для того, кто ведёт сайт.

    Правило намеренно узкое. Имя вида «_MG_1234.jpg» — обычное для
    зеркальных камер, и выбрасывать такой файл нельзя: фото молча
    пропало бы со страницы. Поэтому по имени отсекаем только README,
    Thumbs.db, .DS_Store и скрытые файлы (с точки), а «_» и «.» —
    только у папок.
    """
    name = rel.name.lower()
    if name in SERVICE_NAMES:
        return True
    if name.startswith("."):
        return True
    # Скрытые и служебные подпапки: photos/.draft/снимок.jpg
    return any(part.startswith(("_", ".")) for part in rel.parts[:-1])


def unused_assets(assets_src: Path, referenced: set[str]) -> list[str]:
    """Файлы в рабочей папке, на которые не ссылается data.yaml.

    Самая частая причина «я добавил фото, а его нет на сайте»: файл
    скопировали в assets/photos/, но строку в data.yaml не дописали.
    Генератор такие файлы копирует, но показать их негде — он просто
    не знает, в какой блок их поставить. Поэтому честно предупреждаем.
    """
    if not assets_src.is_dir():
        return []
    unused: list[str] = []
    for item in sorted(assets_src.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(assets_src)
        if rel.parts and rel.parts[0] == "fonts":
            continue
        if rel.name.lower() in ("thumbs.db", ".ds_store"):
            continue
        if _is_service_file(rel):
            continue
        if rel.as_posix() not in referenced:
            unused.append(rel.as_posix())
    return unused


def build_one(obj_dir: Path, *, quiet: bool = False) -> Path:
    from model import DataError, load_object
    from view import build_view

    started = time.perf_counter()

    try:
        import jinja2
    except ImportError:
        raise SystemExit(err(
            "\nНе найден модуль Jinja2.\n"
            "Установите зависимости:  pip install -r requirements.txt\n"))

    df = data_file(obj_dir)
    assets_src = obj_dir / ASSETS_DIRNAME

    try:
        data = load_object(df, assets_src, source_label=f"{obj_dir.name}/data.yaml")
    except DataError as exc:
        print(exc.render(), file=sys.stderr)
        raise SystemExit(2)

    view = build_view(data)

    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=jinja2.select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=jinja2.StrictUndefined,
    )
    env.filters["date_ru"] = lambda v: v or ""
    try:
        template = env.get_template("index.html")
        html = template.render(view=view, data=data)
    except jinja2.TemplateError as exc:
        print(err("\nОшибка в HTML-шаблоне: ") + str(exc), file=sys.stderr)
        print(dim("  Проверьте template/index.html — обычно это опечатка в теге "
                  "или отсутствующая переменная.\n"), file=sys.stderr)
        raise SystemExit(3)

    out_dir = BUILD_DIR / data.token
    if out_dir.exists():
        try:
            shutil.rmtree(out_dir)
        except OSError:
            # На Windows папку иногда держит открытая консоль или
            # антивирус. Чистим по файлам и продолжаем.
            for item in out_dir.rglob("*"):
                try:
                    item.unlink() if item.is_file() else None
                except OSError:
                    pass
            shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)

    (out_dir / "index.html").write_text(html, encoding="utf-8")

    # Служебные файлы хостинга: запрет индексации и HTTPS-заголовки.
    (out_dir / ".htaccess").write_text(HOST_HTACCESS, encoding="utf-8")
    (out_dir / "robots.txt").write_text(HOST_ROBOTS, encoding="utf-8")
    (out_dir / "_headers").write_text(HOST_HEADERS, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    # ассеты шаблона (стили, скрипт, шрифты)
    src_assets = TEMPLATE_DIR / "assets"
    dst_assets = out_dir / ASSETS_DIRNAME
    shutil.copytree(src_assets, dst_assets)

    # Файлы объекта: фото и документы. Документы при включённом PIN
    # кладём в закрытую папку с именем-хешем — в assets/ их быть не
    # должно, иначе документ скачают по прямой ссылке, не зная PIN.
    from pin import (
        SENTINEL_BYTES, SENTINEL_NAME, private_dir_name,
    )

    private_sub = None
    if data.pin_documents:
        private_sub = private_dir_name(data.pin_documents, data.token)
        (out_dir / private_sub).mkdir(parents=True, exist_ok=True)
        # Маячок: по нему браузер понимает, что PIN верный
        (out_dir / private_sub / SENTINEL_NAME).write_bytes(SENTINEL_BYTES)
        # В assets/ документы не копируем: только фото
    doc_files = {doc.rel for doc in data.documents if doc.exists and doc.rel}

    copied = 0
    missing = 0
    if assets_src.is_dir():
        for item in assets_src.rglob("*"):
            if not item.is_file():
                continue
            rel = item.relative_to(assets_src)
            if rel.parts and rel.parts[0] == "fonts":
                continue
            if rel.name.lower() in ("thumbs.db", ".ds_store"):
                continue
            # Служебные файлы рабочих папок: инструкции и заготовки.
            # Клиенту они на сайте не нужны, поэтому на хостинг не едут.
            if _is_service_file(rel):
                continue
            rel_str = rel.as_posix()
            if private_sub and rel_str in doc_files:
                # Документ уходит в закрытую папку, в assets/ — не попадает
                dest = out_dir / private_sub / "docs" / rel
            else:
                dest = dst_assets / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)
            copied += 1

    # чего не хватает — не ошибка, но полезно сообщить
    for v in data.visits:
        for p in v.photos:
            if not p.exists:
                missing += 1
    for d in data.defects:
        for p in (d.photo_before, d.photo_after):
            if p is not None and not p.exists:
                missing += 1
    for a in data.photo_albums:
        for p in a.photos:
            if not p.exists:
                missing += 1
    for doc in data.documents:
        # Считаем ровно то, что показывает страница: любой документ без
        # файла рисуется как «Файл готовится», указан путь в data.yaml или нет.
        if not doc.exists:
            missing += 1

    unused = unused_assets(assets_src, data.referenced_assets())

    # Дерево публикации: docs/o/<токен>/ — копия готовой папки.
    public_dir = publish_copy(out_dir, data.token)

    elapsed = time.perf_counter() - started

    if not quiet:
        size = sum(f.stat().st_size for f in out_dir.rglob("*") if f.is_file())
        print(f"  {ok('✓')} {bold(data.title)}")
        print(f"    {dim('→')} build/{data.token}/index.html "
              f"{dim('·')} {size / 1024:.0f} КБ {dim('·')} {elapsed:.2f} с")
        print(f"    {dim('→')} docs/{PUBLIC_PREFIX}/{data.token}/ "
              f"{dim('← заливать на хостинг как есть')}")
        if copied:
            print(f"    {dim('→')} скопировано файлов: {copied}")
        if missing:
            print(f"    {warn('!')} плейсхолдеров вместо файлов: {missing} "
                  f"{dim('(это не ошибка, страница не сломается)')}")
        if unused:
            print(f"    {warn('!')} файлов лежат без ссылки в data.yaml: "
                  f"{len(unused)}")
            for name in unused[:5]:
                print(f"      {dim('·')} {name}")
            if len(unused) > 5:
                print(f"      {dim('·')} и ещё {len(unused) - 5}")
            print(f"      {dim('Эти файлы скопированы, но на странице их не видно:')}")
            print(f"      {dim('допишите их в data.yaml — photos в visits, defects')}")
            print(f"      {dim('или photo_albums, PDF в documents.')}")

    return out_dir


# --- Публикация -----------------------------------------------------------
def publish_copy(build_dir: Path, token: str) -> Path:
    """Собирает docs/o/<токен>/ — дерево, которое заливается на хостинг.

    Клиент получает адрес https://домен/o/<токен>/, а оператору достаточно
    залить папку docs/ целиком. Копия нужна, чтобы сборку можно было
    сколько угодно раз перегенерировать, не трогая опубликованное.
    """
    target = DOCS_DIR / PUBLIC_PREFIX / token
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for item in build_dir.rglob("*"):
        if not item.is_file():
            continue
        dest = target / item.relative_to(build_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, dest)

    # Корневые заголовки сайта: клиентская папка уже закрыта от индексации
    # своими файлами, но хостинг отдаёт и корень.
    (DOCS_DIR / ".htaccess").write_text(HOST_HTACCESS, encoding="utf-8")
    (DOCS_DIR / "robots.txt").write_text(HOST_ROBOTS, encoding="utf-8")
    (DOCS_DIR / "_headers").write_text(HOST_HEADERS, encoding="utf-8")
    # Без него GitHub Pages отдаёт 404 на корневом адресе из настроек.
    (DOCS_DIR / "index.html").write_text(ROOT_INDEX_HTML, encoding="utf-8")
    return target


# --- Проверка данных ------------------------------------------------------
def check_one(obj_dir: Path) -> bool:
    from model import DataError, load_object
    df = data_file(obj_dir)
    try:
        data = load_object(df, obj_dir / ASSETS_DIRNAME,
                           source_label=f"{obj_dir.name}/data.yaml")
    except DataError as exc:
        print(exc.render(), file=sys.stderr)
        return False

    print(f"  {ok('✓')} {bold(data.title)} — данные корректны")
    print(f"    этапов: {len(data.stages)} · выездов: {len(data.visits)} · "
          f"дефектов: {len(data.defects)} (открытых {len(data.open_defects)}) · "
          f"альбомов: {len(data.photo_albums)} · документов: {len(data.documents)}")

    # предупреждения, не блокирующие генерацию
    if not data.visits:
        print(f"    {warn('!')} нет ни одного выезда — блок «Выезды» будет пустым")
    if not data.photo_albums:
        print(f"    {warn('!')} нет ни одного фотоальбома — "
              f"блок «Фотоальбомы» будет пустым")
    if not data.documents:
        print(f"    {warn('!')} нет документов — блок «Документы» будет пустым")
    if len(data.token) < 32:
        print(f"    {warn('!')} короткий токен")

    unused = unused_assets(obj_dir / ASSETS_DIRNAME, data.referenced_assets())
    if unused:
        print(f"    {warn('!')} файлов без ссылки в data.yaml: {len(unused)}")
        for name in unused[:5]:
            print(f"      {dim('·')} {name}")
        if len(unused) > 5:
            print(f"      {dim('·')} и ещё {len(unused) - 5}")
        print(f"      {dim('Файлы на месте, но на странице их не видно — допишите')}")
        print(f"      {dim('фото в visits, defects или photo_albums, PDF в documents.')}")
    return True


# --- Смена токена ---------------------------------------------------------
def rotate_token(obj_dir: Path) -> None:
    df = data_file(obj_dir)
    text = df.read_text(encoding="utf-8")
    token = new_token()
    new_text, n = re.subn(
        r'(?m)^(\s*token:\s*)(["\']?)[A-Za-z0-9_-]+\2\s*$',
        lambda m: f'{m.group(1)}"{token}"',
        text,
        count=1,
    )
    if n == 0:
        raise SystemExit(err(
            "\nВ data.yaml не найдено поле object.token.\n"
            "Добавьте его вручную, например:\n"
            f'  token: "{token}"\n'))
    df.write_text(new_text, encoding="utf-8")
    print(f"  {ok('✓')} новый токен: {bold(token)}")
    print(f"    {dim('→')} старая ссылка перестала работать после перегенерации")
    print(f"    {dim('→')} не забудьте перегенерировать страницу и обновить "
          f"папку на хостинге")


# --- main -----------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="generate.py",
        description="Собирает HTML-страницу личного кабинета объекта из data.yaml.",
        epilog="Без аргументов собираются все объекты из папки «объекты».",
    )
    parser.add_argument("path", nargs="?",
                        help="папка объекта (или папка со всеми объектами)")
    parser.add_argument("--check", action="store_true",
                        help="только проверить данные, ничего не генерировать")
    parser.add_argument("--new-token", action="store_true",
                        help="перевыпустить ссылку: заменить токен в data.yaml")
    args = parser.parse_args(argv)

    print(bold("\nТехнадзор — генератор страницы объекта\n"))

    targets = find_objects(Path(args.path) if args.path else None)
    if not targets:
        print(err("Не найдено ни одного объекта.\n"))
        print("Создайте папку объекта с файлом data.yaml, например:\n")
        print(dim("  объекты/дом-луговое/data.yaml"))
        print(dim("  объекты/дом-луговое/assets/  ← фото и документы\n"))
        return 1

    if args.new_token:
        if len(targets) != 1:
            print(err("--new-token работает с одним объектом за раз.\n"))
            return 1
        rotate_token(targets[0])
        return 0

    if args.check:
        ok_all = all(check_one(t) for t in targets)
        print()
        return 0 if ok_all else 2

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    failed = []
    for target in targets:
        try:
            build_one(target)
        except SystemExit:
            raise
        except Exception as exc:  # неожиданная ошибка — без traceback оператору
            print(err(f"  ✖ {target.name}: неожиданная ошибка — {exc}"),
                  file=sys.stderr)
            failed.append(target)

    print()
    if failed:
        print(err(f"С ошибками: {len(failed)} из {len(targets)}\n"))
        return 2
    print(ok("Готово.") + dim("  На хостинг заливайте папку docs/ целиком.\n"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
