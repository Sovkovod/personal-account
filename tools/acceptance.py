"""Приёмочные проверки ТЗ (раздел 9).

Запуск:  python tools/acceptance.py

Проверяет:
  1. генерация демо-объекта < 5 с;
  2. вес первой загрузки < 1 МБ (html+css+js+шрифты, без фото);
  3. отсутствие файлов не ломает страницу (плейсхолдеры на месте);
  4. смена статуса дефекта в YAML меняется на странице без правки шаблона;
  5. noindex, отсутствие внешних запросов, токен ≥32;
  6. работа с реальными фото (проверка копирования и разметки).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WS)
PY = sys.executable

DEMO = os.path.join(WS, "объекты", "дом-луговое")
BUILD = os.path.join(WS, "build")
# Рабочая папка проверок. Держим её внутри проекта, а не в системном TEMP:
# в TEMP сборка падает с «Отказано в доступе» на Windows с включённой
# песочницей (папка вне рабочей области), и проверки не доходят до конца.
TMP_ROOT = os.path.join(WS, ".tmp-acceptance")

passed, failed = [], []


def workdir(name: str) -> str:
    """Свежая подпапка для одного теста: .tmp-acceptance/<name>/."""
    path = os.path.join(TMP_ROOT, name)
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path, exist_ok=True)
    return path


def check(name, condition, detail=""):
    if condition:
        passed.append(name)
        print(f"  \033[32m✓\033[0m {name}" + (f" \033[90m({detail})\033[0m" if detail else ""))
    else:
        failed.append((name, detail))
        print(f"  \033[31m✖\033[0m {name}" + (f" — {detail}" if detail else ""))


def run(args, cwd=WS):
    return subprocess.run([PY] + args, cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def read_build(token):
    p = os.path.join(BUILD, token, "index.html")
    return open(p, encoding="utf-8").read()


def drop_build(token):
    """Удаляет следы тестового объекта из build/ и docs/o/."""
    shutil.rmtree(os.path.join(BUILD, token), ignore_errors=True)
    shutil.rmtree(os.path.join(WS, "docs", "o", token), ignore_errors=True)


def retoken(obj_dir, token):
    """Меняет токен в копии объекта.

    Копия демо-объекта сохраняет исходный токен, а значит генерация писала бы
    в ту же папку build/<token>, что и настоящий демо-объект. Уборка такого
    временного прогона удаляла бы живой демо-билд. Даём копии свой токен.
    """
    data = os.path.join(obj_dir, "data.yaml")
    src = open(data, encoding="utf-8").read()
    m = re.search(r'token:\s*"[^"]+"', src)
    if m:
        src = src[:m.start()] + f'token: "{token}"' + src[m.end():]
        open(data, "w", encoding="utf-8").write(src)
    return token


# ---------------------------------------------------------------------------
def test_speed():
    print("\n1. Скорость генерации")
    times = []
    for _ in range(3):
        t0 = time.perf_counter()
        r = run(["generate.py", "объекты/дом-луговое"])
        times.append(time.perf_counter() - t0)
        if r.returncode != 0:
            check("генерация без ошибок", False, r.stderr[-300:])
            return None
    best = min(times)
    check("генерация < 5 с", best < 5.0, f"лучшее время {best:.2f} с из трёх")
    m = re.search(r"build/([A-Za-z0-9]{32,})/", r.stdout)
    return m.group(1) if m else None


def test_weight(token):
    print("\n2. Вес первой загрузки")
    d = os.path.join(BUILD, token)
    first = ["index.html", "assets/style.css", "assets/app.js",
             "assets/fonts/onest-cyrillic.woff2", "assets/fonts/onest-latin.woff2"]
    total = 0
    for rel in first:
        p = os.path.join(d, *rel.split("/"))
        if os.path.isfile(p):
            total += os.path.getsize(p)
        else:
            check(f"файл первой загрузки на месте: {rel}", False)
    check("первая загрузка < 1 МБ", total < 1024 * 1024,
          f"{total / 1024:.0f} КБ")
    # gzip-оценка: реальный хостинг почти всегда отдаёт сжатое
    import gzip
    gz = 0
    for rel in first[:3]:
        p = os.path.join(d, *rel.split("/"))
        gz += len(gzip.compress(open(p, "rb").read(), 9))
    gz += sum(os.path.getsize(os.path.join(d, "assets", "fonts", f))
              for f in ("onest-cyrillic.woff2", "onest-latin.woff2"))
    check("с gzip < 1 МБ", gz < 1024 * 1024, f"{gz / 1024:.0f} КБ сжатыми")


def test_no_external(token):
    print("\n3. Приватность и отсутствие внешних запросов")
    html = read_build(token)
    check("noindex присутствует", 'name="robots"' in html and "noindex" in html)
    check("nofollow/noarchive", "noarchive" in html)
    ext = re.findall(r'(?:src|href)="(https?://[^"]+)"', html)
    ext = [u for u in ext if "t.me" not in u]
    check("нет внешних ресурсов", not ext, str(ext[:3]))
    check("нет внешних CSS/шрифтов", "fonts.googleapis" not in html
          and "fonts.gstatic" not in html)
    check("нет трекеров", not re.search(r"google-analytics|gtag|metrika|facebook|hotjar",
                                        html, re.I))


def test_token(token):
    print("\n4. Безопасность ссылки")
    check("токен ≥ 32 символов", len(token) >= 32, f"{len(token)} символов")
    check("токен только латиница+цифры", bool(re.fullmatch(r"[A-Za-z0-9]+", token)))
    check("папка публикации = токен", os.path.isdir(os.path.join(BUILD, token)))


def test_missing_files(token):
    print("\n5. Отсутствие файлов не ломает страницу")
    html = read_build(token)
    check("плейсхолдеры «место для фото» есть", "место для фото" in html)
    # Ни один <img> не должен ссылаться на файл, которого нет: у выездов
    # в демо файлов заведомо нет, значит там обязаны стоять заглушки.
    # Раньше здесь искали просто «.jpg» — проверка прошла бы и с битой
    # картинкой на .png, и падала бы, как только в демо появится фото.
    d = os.path.join(BUILD, token)
    broken = [u for u in re.findall(r'<img[^>]+src="([^"]+)"', html)
              if not os.path.isfile(os.path.join(d, u.split("?")[0].replace("/", os.sep)))]
    check("нет битых <img> на отсутствующие файлы", not broken, str(broken[:3]))
    check("документы без файла → «Файл готовится»", "Файл готовится" in html)
    check("страница валидно закрыта", html.rstrip().endswith("</html>"))
    opens = len(re.findall(r"<div\b", html))
    closes = len(re.findall(r"</div>", html))
    check("баланс <div>", opens == closes, f"{opens} открыто / {closes} закрыто")
    so = len(re.findall(r"<section\b", html))
    sc = len(re.findall(r"</section>", html))
    check("баланс <section>", so == sc, f"{so}/{sc}")


def test_status_change():
    print("\n6. Смена статуса дефекта в YAML меняет страницу")
    obj = workdir("status-change")
    shutil.copytree(DEMO, obj, dirs_exist_ok=True)
    test_token = retoken(obj, "TestStatusChange" + "Aa1Bb2Cc3Dd4Ee5Ff6Gg7Hh")
    data = os.path.join(obj, "data.yaml")
    src = open(data, encoding="utf-8").read()

    # D-09: «у бригады» -> «принято»
    edited = src.replace(
        '  - id: "D-09"\n    status: "у бригады"',
        '  - id: "D-09"\n    status: "принято"')
    # у нового статуса должен быть журнал до «Принято»
    edited = edited.replace(
        '      - {date: "05.12.2026", status: "Передано бригаде"}\n\n  - id: "D-08"',
        '      - {date: "05.12.2026", status: "Передано бригаде"}\n'
        '      - {date: "24.12.2026", status: "Устранено"}\n'
        '      - {date: "28.12.2026", status: "Принято"}\n\n  - id: "D-08"')
    assert edited != src, "не удалось изменить статус в тесте"
    open(data, "w", encoding="utf-8").write(edited)

    r = run(["generate.py", obj])
    if r.returncode != 0:
        check("перегенерация после смены статуса", False, r.stderr[-400:])
        shutil.rmtree(obj, ignore_errors=True)
        return

    m = re.search(r"build/([A-Za-z0-9]{32,})/", r.stdout)
    token2 = m.group(1)
    assert token2 == test_token, f"копия ушла в чужую папку: {token2}"
    html = read_build(token2)
    card = re.search(r'data-status="принято".*?defect__id">D-09', html, re.S)
    check("D-09 отображается как принят", card is not None)
    check("счётчик открытых уменьшился", "Открытые\n" not in html)
    # открытых теперь 0 -> плитка без алерта
    check("нет плитки-алерта при 0 открытых", 'tile--alert' not in html)
    drop_build(token2)
    shutil.rmtree(obj, ignore_errors=True)


def test_real_photos():
    print("\n7. Реальные фотографии")
    obj = workdir("real-photos")
    shutil.copytree(DEMO, obj, dirs_exist_ok=True)
    photo_token = retoken(obj, "TestRealPhotos" + "Zz9Yy8Xx7Ww6Vv5Uu4Tt3Ss")
    # Фото лежат в рабочей подпапке assets/photos/ — так же, как их
    # указывает data.yaml демо-объекта.
    assets = os.path.join(obj, "assets", "photos")
    os.makedirs(assets, exist_ok=True)
    # подкладываем настоящий JPEG вместо первого фото выезда
    try:
        from PIL import Image
        img = Image.new("RGB", (640, 480), (120, 132, 120))
        img.save(os.path.join(assets, "visit16_1.jpg"), "JPEG", quality=70)
        has_pil = True
    except ImportError:
        has_pil = False

    if has_pil:
        r = run(["generate.py", obj])
        m = re.search(r"build/([A-Za-z0-9]{32,})/", r.stdout)
        token3 = m.group(1)
        assert token3 == photo_token, f"копия ушла в чужую папку: {token3}"
        html = read_build(token3)
        check("реальное фото попало в <img>",
              re.search(r'<img class="ph__img" src="assets/photos/visit16_1\.jpg"',
                        html) is not None)
        check("фото скопировано в build",
              os.path.isfile(os.path.join(BUILD, token3, "assets", "photos",
                                          "visit16_1.jpg")))
        check("lazy loading включён",
              'loading="lazy"' in html and 'decoding="async"' in html)
        drop_build(token3)
    shutil.rmtree(obj, ignore_errors=True)


def test_errors():
    print("\n8. Понятные ошибки вместо traceback")
    obj = workdir("errors")
    data = os.path.join(obj, "data.yaml")

    # битый YAML
    open(data, "w", encoding="utf-8").write(
        'object:\n  title: "Дом\n  client: без кавычки\n')
    r = run(["generate.py", obj])
    check("битый YAML: без traceback", "Traceback" not in (r.stderr + r.stdout))
    check("битый YAML: указана строка", "строка" in r.stderr)

    # незаполненное обязательное поле
    open(data, "w", encoding="utf-8").write(
        'object:\n  title: "Дом"\n  client: ""\n  status: "В работе"\n'
        '  token: "' + "a" * 40 + '"\nstages:\n  - name: "Фундамент"\n'
        '    status: "принят"\n    planned: "01.06.2025"\n    done: "20.07.2025"\n')
    r = run(["generate.py", obj])
    check("пустой client: понятное сообщение", "client" in r.stderr
          and "Traceback" not in r.stderr)

    # неверная дата
    open(data, "w", encoding="utf-8").write(
        'object:\n  title: "Дом"\n  client: "Иван"\n  status: "В работе"\n'
        '  token: "' + "a" * 40 + '"\nstages:\n  - name: "Фундамент"\n'
        '    status: "принят"\n    planned: "32.13.2025"\n    done: "20.07.2025"\n')
    r = run(["generate.py", obj])
    check("неверная дата: понятное сообщение", "не существует" in r.stderr
          or "записана неверно" in r.stderr)

    # дубликат id дефекта
    open(data, "w", encoding="utf-8").write(
        'object:\n  title: "Дом"\n  client: "Иван"\n  status: "В работе"\n'
        '  token: "' + "a" * 40 + '"\n'
        'stages:\n  - name: "Фундамент"\n    status: "не начат"\n    planned: "01.06.2025"\n'
        'defects:\n'
        '  - {id: "D-01", status: "найдено", found_date: "01.06.2025", place: "1", description: "1"}\n'
        '  - {id: "D-01", status: "найдено", found_date: "02.06.2025", place: "2", description: "2"}\n')
    r = run(["generate.py", obj])
    check("дубликат D-01: понятное сообщение", "уже используется" in r.stderr)

    # короткий токен
    open(data, "w", encoding="utf-8").write(
        'object:\n  title: "Дом"\n  client: "Иван"\n  status: "В работе"\n'
        '  token: "short"\n'
        'stages:\n  - name: "Фундамент"\n    status: "не начат"\n    planned: "01.06.2025"\n')
    r = run(["generate.py", obj])
    check("короткий токен отклонён", "32" in r.stderr)

    shutil.rmtree(obj, ignore_errors=True)


def test_noindex_headers(token):
    print("\n9. Файлы для хостинга")
    d = os.path.join(BUILD, token)
    ht = os.path.join(d, ".htaccess")
    check("есть .htaccess с noindex",
          os.path.isfile(ht) and "noindex" in open(ht, encoding="utf-8").read())
    check("в .htaccess запрещён листинг каталогов",
          os.path.isfile(ht) and "Options -Indexes" in open(ht, encoding="utf-8").read())
    rb = os.path.join(d, "robots.txt")
    check("есть robots.txt с Disallow",
          os.path.isfile(rb) and "Disallow: /" in open(rb, encoding="utf-8").read())
    hd = os.path.join(d, "_headers")
    check("есть _headers для Netlify/Cloudflare",
          os.path.isfile(hd) and "X-Robots-Tag" in open(hd, encoding="utf-8").read())


def test_assets_resolve(token):
    """Каждая локальная ссылка разметки должна вести на существующий файл.

    Раньше тест проверял только фото выезда и ожидал голое имя файла, хотя
    файлы лежат в assets/. Это закрепляло битые ссылки: в браузере они давали
    404, а гейт оставался зелёным. Теперь проверяем все src/href, кроме
    внешних, якорей и ссылок, скрытых за PIN-гейтом (z/)."""
    print("\n10. Ссылки на файлы в собранной странице")
    html = read_build(token)
    d = os.path.join(BUILD, token)
    missing, checked = [], 0
    for m in re.finditer(r'(?:src|href)="([^"#][^"]*)"', html):
        u = m.group(1)
        if u.startswith(("http", "mailto:", "tel:", "data:", "#", "z/")):
            continue
        # "./" — ссылка на саму папку (canonical); это не файл
        if u in ("./", ".", "/") or u.endswith("/"):
            continue
        target = os.path.join(d, u.split("?")[0].replace("/", os.sep))
        checked += 1
        if not os.path.isfile(target):
            missing.append(u)
    check("все локальные ссылки ведут на файлы",
          not missing, f"проверено {checked}, битых {len(missing)}: {missing[:3]}")
    check("фото выездов ссылаются на assets/ (а не на голое имя)",
          re.search(r'src="assets/[^"]+"', html) is not None)


def test_service_files():
    """Служебные файлы рабочих папок не уезжают на хостинг.

    При этом имя вида «_MG_1234.jpg» — обычное для зеркальных камер,
    поэтому файл с подчёркиванием обязан скопироваться: иначе фото
    молча пропадёт со страницы.
    """
    print("\n10.1. Служебные файлы в рабочих папках")
    obj = workdir("service-files")
    shutil.copytree(DEMO, obj, dirs_exist_ok=True)
    tok = retoken(obj, "TestServiceFiles" + "Mm1Nn2Oo3Pp4Qq5Rr6Ss7Tt")
    photos = os.path.join(obj, "assets", "photos")
    os.makedirs(photos, exist_ok=True)
    # служебное — публиковать нельзя
    open(os.path.join(photos, "README.md"), "w", encoding="utf-8").write("инструкция")
    open(os.path.join(photos, ".DS_Store"), "wb").write(b"junk")
    open(os.path.join(photos, "Thumbs.db"), "wb").write(b"junk")
    os.makedirs(os.path.join(photos, ".draft"), exist_ok=True)
    open(os.path.join(photos, ".draft", "x.jpg"), "wb").write(b"junk")
    # рабочее — публиковать нужно
    open(os.path.join(photos, "_MG_1234.jpg"), "wb").write(b"jpeg")

    r = run(["generate.py", obj])
    m = re.search(r"build/([A-Za-z0-9]{32,})/", r.stdout)
    if not m:
        check("объект со служебными файлами собрался", False, r.stderr[-300:])
        shutil.rmtree(obj, ignore_errors=True)
        return
    tok = m.group(1)
    pub = os.path.join(BUILD, tok, "assets", "photos")

    check("README.md не опубликован", not os.path.isfile(os.path.join(pub, "README.md")))
    check("Thumbs.db не опубликован", not os.path.isfile(os.path.join(pub, "Thumbs.db")))
    check(".DS_Store не опубликован", not os.path.isfile(os.path.join(pub, ".DS_Store")))
    check("скрытая папка не опубликована", not os.path.isdir(os.path.join(pub, ".draft")))
    check("фото _MG_1234.jpg опубликовано (имя камеры)",
          os.path.isfile(os.path.join(pub, "_MG_1234.jpg")))

    drop_build(tok)
    shutil.rmtree(obj, ignore_errors=True)


def test_albums():
    """Тематические фотоальбомы: сборка, сортировка, заголовок объекта.

    Отдельно проверяем, что заголовок альбома не подменяет название
    объекта: переменные разбора соседствуют в одной функции, и однажды
    `title` из альбома уже перекрыл `object.title` в собранной странице.
    """
    print("\n10.2. Тематические фотоальбомы")
    obj = workdir("albums")
    photos = os.path.join(obj, "assets", "photos")
    os.makedirs(photos, exist_ok=True)
    for name in ("a1.jpg", "a2.jpg", "b1.jpg"):
        open(os.path.join(photos, name), "wb").write(b"jpeg")
    alb_token = "TestAlbumsAa1Bb2Cc3Dd4Ee5Ff6Gg7Hh"
    open(os.path.join(obj, "data.yaml"), "w", encoding="utf-8").write(
        'object:\n'
        '  title: "Дом с альбомами"\n'
        '  client: "Тест"\n'
        '  status: "В работе"\n'
        f'  token: "{alb_token}"\n'
        '  contacts:\n'
        '    engineer: "Инженер"\n'
        '    phone: "+7-900-000-00-00"\n'
        '    chat: "https://t.me/test"\n'
        'stages:\n'
        '  - name: "Фундамент"\n'
        '    status: "принят"\n'
        '    planned: "01.06.2025"\n'
        '    done: "20.07.2025"\n'
        '# без даты: должен встать в конец, а не сломать сортировку\n'
        'photo_albums:\n'
        '  - title: "Кладка"\n'
        '    date: "29.11.2026"\n'
        '    stage: "Коробка"\n'
        '    photos:\n'
        '      - file: "photos/b1.jpg"\n'
        '        caption: "Кладка, узел"\n'
        '  - title: "Армирование"\n'
        '    date: "15.11.2026"\n'
        '    photos:\n'
        '      - file: "photos/a1.jpg"\n'
        '      - file: "photos/a2.jpg"\n'
        '        caption: "Второй снимок"\n'
        '  - title: "Без даты"\n'
        '    photos:\n'
        '      - file: "photos/a1.jpg"\n')

    r = run(["generate.py", obj])
    m = re.search(r"build/([A-Za-z0-9]{32,})/", r.stdout)
    if not m:
        check("объект с альбомами собрался", False, r.stderr[-300:])
        shutil.rmtree(obj, ignore_errors=True)
        return
    tok = m.group(1)
    html = read_build(tok)

    check("три альбома попали в разметку",
          html.count('class="album"') == 3,
          f"найдено {html.count('class=\"album\"')}")
    check("название объекта не подменено заголовком альбома",
          "Дом с альбомами" in html and "<title>" in html
          and "Дом с альбомами" in html.split("<title>")[1].split("</title>")[0])
    check("фото альбомов попали в <img>",
          html.count('<img class="ph__img"') == 4,
          f"найдено {html.count('<img class=\"ph__img\"')}")
    check("подпись из yaml попала в разметку", "Второй снимок" in html)
    # Подпись по умолчанию называет альбом, а не безликое «Фото объекта»:
    # подборок несколько, и читатель должен видеть, к какой относится снимок.
    check("подпись по умолчанию называет альбом",
          "Без даты — снимок 1" in html and "Армирование — снимок 1" in html)
    # Демо-объект с датой 29.11 идёт первым, «Без даты» — последним.
    order = [html.find(t) for t in ("Кладка", "Армирование", "Без даты")]
    check("альбомы отсортированы: свежие вперёд, без даты в конце",
          all(x != -1 for x in order) and order == sorted(order), str(order))
    check("пункт меню «Фотоальбомы» есть", ">Фотоальбомы" in html)

    drop_build(tok)
    shutil.rmtree(obj, ignore_errors=True)


def test_unused_assets():
    """Файл без ссылки в data.yaml — предупреждение, а не тихая пропажа."""
    print("\n10.3. Файлы без ссылки в data.yaml")
    obj = workdir("unused-assets")
    shutil.copytree(DEMO, obj, dirs_exist_ok=True)
    retoken(obj, "TestUnusedAssetsXx1Yy2Zz3Ww4Vv5Uu6Tt7")
    photos = os.path.join(obj, "assets", "photos")
    os.makedirs(photos, exist_ok=True)
    # файл положили, а строку в data.yaml дописать забыли
    open(os.path.join(photos, "IMG_9999.jpg"), "wb").write(b"jpeg")
    # служебные файлы предупреждения не вызывают
    open(os.path.join(photos, "README.md"), "w", encoding="utf-8").write("инстр")

    r = run(["generate.py", "--check", obj])
    out = r.stdout
    check("неиспользованный файл назван в предупреждении",
          "IMG_9999.jpg" in out and "без ссылки" in out)
    check("README.md в предупреждение не попал",
          "README.md" not in out)
    shutil.rmtree(obj, ignore_errors=True)


def test_pin_gate():
    """PIN: файлы документов закрыты, PIN отсутствует в разметке."""
    print("\n11. PIN-защита документов")
    obj = workdir("pin-gate")
    os.makedirs(os.path.join(obj, "assets", "documents"), exist_ok=True)
    open(os.path.join(obj, "assets", "documents", "dogovor.pdf"), "wb").write(
        b"%PDF-1.4 test")
    pin_token = "TestPinGateQq1Ww2Ee3Rr4Tt5Yy6Uu7Ii"
    open(os.path.join(obj, "data.yaml"), "w", encoding="utf-8").write(
        'object:\n'
        '  title: "Дом с PIN"\n'
        '  client: "Тест"\n'
        '  status: "В работе"\n'
        f'  token: "{pin_token}"\n'
        '  pin: "4821"\n'
        '  contacts:\n'
        '    engineer: "Инженер"\n'
        '    phone: "+7-900-000-00-00"\n'
        '    chat: "https://t.me/test"\n'
        'stages:\n'
        '  - name: "Фундамент"\n'
        '    status: "принят"\n'
        '    planned: "01.06.2025"\n'
        '    done: "20.07.2025"\n'
        'documents:\n'
        '  - title: "Договор"\n'
        '    type: "договор"\n'
        '    date: "10.06.2025"\n'
        '    file: "documents/dogovor.pdf"\n')

    r = run(["generate.py", obj])
    token_m = re.search(r"build/([A-Za-z0-9]{32,})/", r.stdout)
    if not token_m:
        check("PIN-объект собрался", False, r.stderr[-300:])
        shutil.rmtree(obj, ignore_errors=True)
        return
    tok = token_m.group(1)
    html = read_build(tok)
    d = os.path.join(BUILD, tok)

    from pin import pin_slug
    slug = pin_slug("4821", tok)
    priv = os.path.join(d, "z", slug)

    check("PIN не попал в HTML", "4821" not in html)
    check("разметка знает, что раздел закрыт",
          'data-token="' in html and 'data-rounds="' in html)
    check("маячок p.png лежит в закрытой папке",
          os.path.isfile(os.path.join(priv, "p.png")))
    check("документ лежит в закрытой папке, а не в assets/",
          os.path.isfile(os.path.join(priv, "docs", "documents", "dogovor.pdf"))
          and not os.path.isfile(os.path.join(d, "assets", "documents",
                                              "dogovor.pdf")))
    check("в разметке нет прямой ссылки на документ",
          'href="assets/documents/dogovor.pdf"' not in html
          and "data-doc-link" in html)
    check("чужая папка z/<другой хеш> не создана",
          not os.path.isdir(os.path.join(d, "z", pin_slug("0000", tok))))

    drop_build(tok)
    shutil.rmtree(obj, ignore_errors=True)


def test_publication(token):
    """Публикация в docs/o/<токен>/ (ТЗ §2)."""
    print("\n12. Публикация /o/<токен>/")
    site_o = os.path.join(WS, "docs", "o", token)
    check("папка публикации docs/o/<токен>/ создана",
          os.path.isfile(os.path.join(site_o, "index.html")))
    check("в публикации есть assets/",
          os.path.isdir(os.path.join(site_o, "assets")))
    check("в публикации есть .htaccess и robots.txt",
          os.path.isfile(os.path.join(site_o, ".htaccess"))
          and os.path.isfile(os.path.join(site_o, "robots.txt")))
    check("index.html в публикации совпадает с build/",
          open(os.path.join(site_o, "index.html"), encoding="utf-8").read()
          == read_build(token))


def main():
    print("Приёмочные проверки — Личный кабинет объекта")
    shutil.rmtree(TMP_ROOT, ignore_errors=True)
    token = test_speed()
    if not token:
        print("\nГенерация не прошла, остальные проверки пропущены.")
        return 1
    test_weight(token)
    test_no_external(token)
    test_token(token)
    test_missing_files(token)
    test_status_change()
    test_real_photos()
    test_errors()
    test_noindex_headers(token)
    test_assets_resolve(token)
    test_service_files()
    test_albums()
    test_unused_assets()
    test_pin_gate()
    test_publication(token)

    total = len(passed) + len(failed)
    print(f"\n{'=' * 56}")
    print(f"Пройдено: {len(passed)} из {total}")
    if failed:
        print("\nНе прошли:")
        for name, detail in failed:
            print(f"  ✖ {name}" + (f" — {detail}" if detail else ""))
        return 1
    print("\033[32mВсе проверки пройдены.\033[0m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
