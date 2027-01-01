"""Приёмочные проверки ТЗ (раздел 9).

Запуск:  python tools/acceptance.py

Проверяет:
  1. генерация демо-объекта < 5 с;
  2. вес первой загрузки < 1 МБ (html+css+js+шрифты, без фото);
  3. отсутствие файлов не ломает страницу (плейсхолдеры на месте);
  4. смена статуса дефекта в YAML меняется на странице без правки шаблона;
  5. noindex, отсутствие внешних запросов, токен ≥32;
  6. работа с реальными фото (проверка копирования и разметки);
  7. вход по паролю: содержимое зашифровано, в оболочке нет данных объекта.
"""
from __future__ import annotations

import gzip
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


def _demo_password() -> str | None:
    """Пароль демо-объекта — из его же data.yaml, а не константой в тесте.

    Иначе смена пароля в демо ломала бы проверки, и их правили бы вместо
    того, чтобы заметить настоящую поломку входа.
    """
    src = open(os.path.join(DEMO, "data.yaml"), encoding="utf-8").read()
    m = re.search(r'^\s*password:\s*"?([^"\n]+)"?\s*$', src, re.M)
    return m.group(1).strip() if m else None


DEMO_PASSWORD = _demo_password()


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


def read_page(token, password=DEMO_PASSWORD):
    """Содержимое кабинета так, как его видит клиент.

    Страница объекта собирается двухслойной: в index.html лежит только
    оболочка с зашифрованным блоком. Все проверки разметки обязаны
    смотреть на расшифрованное содержимое — иначе они проверяли бы
    пустую оболочку и «проходили» бы на сломанной странице.
    """
    raw = read_build(token)
    m = re.search(
        r'id="gate-payload"[^>]*data-token="([^"]+)"[^>]*data-rounds="(\d+)"'
        r'[^>]*>(.*?)</script>', raw, re.S)
    if not m:
        # объект без пароля: страница открыта и лежит целиком
        return raw
    if not password:
        raise AssertionError("у объекта задан пароль, но тест его не знает")
    from gate import decrypt
    return decrypt(m.group(3).strip(), password, m.group(1), int(m.group(2)))


def read_shell(token):
    """Оболочка страницы — то, что доступно без пароля."""
    return read_build(token)


def strip_payload(html):
    """Оболочка без тела зашифрованного блока.

    Тело — base64, и любые короткие латинские строки встречаются в нём
    случайно. Для проверок, которые ищут слова («нет трекеров», «нет
    внешних ресурсов»), шифротекст — шум: он ничего не подгружает и не
    выполняется, пока клиент не введёт пароль.
    """
    return re.sub(r'(id="gate-payload".*?>).*?(</script>)', r"\1\2", html, flags=re.S)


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
    gz = 0
    for rel in first[:3]:
        p = os.path.join(d, *rel.split("/"))
        gz += len(gzip.compress(open(p, "rb").read(), 9))
    gz += sum(os.path.getsize(os.path.join(d, "assets", "fonts", f))
              for f in ("onest-cyrillic.woff2", "onest-latin.woff2"))
    check("с gzip < 1 МБ", gz < 1024 * 1024, f"{gz / 1024:.0f} КБ сжатыми")


def test_no_external(token):
    print("\n3. Приватность и отсутствие внешних запросов")
    shell = read_shell(token)
    page = read_page(token)
    for name, html in (("оболочка", shell), ("содержимое", page)):
        check(f"{name}: noindex присутствует",
              'name="robots"' in html and "noindex" in html)
        check(f"{name}: nofollow/noarchive", "noarchive" in html)
    # Внешним ресурсом считается то, что браузер обязан скачать: script src,
    # img src, link href. Ссылка <a href> на карту или мессенджер — это
    # переход по нажатию, а не запрос при загрузке, и она допустима.
    loaded = re.findall(r'<(?:script|img|iframe)\b[^>]*\ssrc="(https?://[^"]+)"',
                        shell + page)
    loaded += re.findall(r'<link\b[^>]*\shref="(https?://[^"]+)"', shell + page)
    check("нет внешних загружаемых ресурсов", not loaded, str(loaded[:3]))
    check("нет внешних CSS/шрифтов",
          "fonts.googleapis" not in shell + page
          and "fonts.gstatic" not in shell + page)
    # Шифротекст оболочки — base64, и короткое слово вроде «gtag» попадает
    # в него случайно примерно в одном прогоне из десяти. Это не трекер:
    # до расшифровки эти символы ничего не делают. Поэтому из оболочки
    # выбрасываем тело payload, иначе проверка падала бы через раз на
    # исправной странице и её быстро перестали бы читать.
    check("нет трекеров",
          not re.search(r"google-analytics|gtag|metrika|facebook|hotjar",
                        strip_payload(shell) + page, re.I))


def test_token(token):
    print("\n4. Безопасность ссылки")
    check("токен ≥ 32 символов", len(token) >= 32, f"{len(token)} символов")
    check("токен только латиница+цифры", bool(re.fullmatch(r"[A-Za-z0-9]+", token)))
    check("папка публикации = токен", os.path.isdir(os.path.join(BUILD, token)))


def test_missing_files(token):
    print("\n5. Отсутствие файлов не ломает страницу")
    html = read_page(token)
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
    check("страница валидно закрыта", read_shell(token).rstrip().endswith("</html>"))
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
    html = read_page(token2)
    # Карточку ищем по её собственному id: номер дефекта печатается как
    # «Дефект № D-09», а прежний шаблон ждал голое «D-09» и совпадал бы
    # с любой соседней карточкой со статусом «принято».
    card = re.search(r'<article class="defect[^"]*"[^>]*data-status="принято"'
                     r'.*?defect__id[^>]*>Дефект № D-09<', html, re.S)
    check("D-09 отображается как принят", card is not None)
    check("счётчик открытых уменьшился", "Все замечания устранены" in html)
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
        html = read_page(token3)
        from gate import private_dir_name
        priv = private_dir_name(DEMO_PASSWORD, token3)
        check("реальное фото попало в <img>",
              re.search(r'<img class="ph__img" src="' + re.escape(priv)
                        + r'/photos/visit16_1\.jpg"', html) is not None)
        check("фото скопировано в закрытую папку",
              os.path.isfile(os.path.join(BUILD, token3,
                                          priv.replace("/", os.sep),
                                          "photos", "visit16_1.jpg")))
        check("фото нет в открытой assets/photos",
              not os.path.isfile(os.path.join(BUILD, token3, "assets",
                                              "photos", "visit16_1.jpg")))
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
    404, а гейт оставался зелёным. Теперь проверяем все src/href
    расшифрованного содержимого, включая ссылки в закрытую папку z/."""
    print("\n10. Ссылки на файлы в собранной странице")
    html = read_page(token)
    d = os.path.join(BUILD, token)
    missing, checked = [], 0
    for m in re.finditer(r'(?:src|href)="([^"#][^"]*)"', html):
        u = m.group(1)
        if u.startswith(("http", "mailto:", "tel:", "data:", "#")):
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
    check("фото выездов ссылаются на закрытую папку, а не на голое имя",
          re.search(r'src="z/[0-9a-f]{32}/photos/', html) is not None)

    # Ссылки внутри CSS считаются от самого style.css, а не от страницы:
    # "assets/fonts/…" здесь означало бы assets/assets/fonts/… и шрифт
    # молча не загрузился бы — страница выглядела бы «почти правильно».
    css_path = os.path.join(d, "assets", "style.css")
    css = open(css_path, encoding="utf-8").read()
    css_missing = []
    for u in re.findall(r'url\(["\']?([^"\')]+)["\']?\)', css):
        if u.startswith(("http", "data:")):
            continue
        target = os.path.join(os.path.dirname(css_path),
                              u.split("?")[0].replace("/", os.sep))
        if not os.path.isfile(target):
            css_missing.append(u)
    check("ссылки внутри style.css ведут на существующие файлы",
          not css_missing, str(css_missing[:3]))

    # Метка версии в ссылках на статику: без неё браузер держит старый
    # app.js неделю (см. ExpiresByType) и исправление до клиента не доходит.
    check("ссылки на стили и скрипт содержат ?v=<хеш>",
          re.search(r'href="assets/style\.css\?v=[0-9a-f]{8}"', read_shell(token))
          is not None)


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
    from gate import private_dir_name
    pub = os.path.join(BUILD, tok, private_dir_name(DEMO_PASSWORD, tok).replace("/", os.sep),
                       "photos")

    check("README.md не опубликован", not os.path.isfile(os.path.join(pub, "README.md")))
    check("Thumbs.db не опубликован", not os.path.isfile(os.path.join(pub, "Thumbs.db")))
    check(".DS_Store не опубликован", not os.path.isfile(os.path.join(pub, ".DS_Store")))
    check("скрытая папка не опубликована", not os.path.isdir(os.path.join(pub, ".draft")))
    check("фото _MG_1234.jpg опубликовано (имя камеры)",
          os.path.isfile(os.path.join(pub, "_MG_1234.jpg")))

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


def test_password_gate():
    """Вход по паролю: без пароля в оболочке нет ни одной строки об объекте.

    Это главная проверка приватности. Ссылку пересылают в мессенджере, и
    без пароля страница обязана быть бесполезной: ни адреса, ни заказчика,
    ни телефона инженера, ни имён файлов с фото.
    """
    print("\n11. Вход по паролю")
    token = re.search(r"build/([A-Za-z0-9]{32,})/", run(
        ["generate.py", DEMO]).stdout).group(1)
    shell = read_shell(token)
    page = read_page(token)

    check("демо-объект собран с паролем",
          'id="gate-payload"' in shell, "в оболочке есть зашифрованный блок")

    # Ничего из данных объекта в оболочке быть не должно.
    src = open(os.path.join(DEMO, "data.yaml"), encoding="utf-8").read()
    secrets = {
        "название объекта": re.search(r'title:\s*"([^"]+)"', src).group(1),
        "заказчик": re.search(r'client:\s*"([^"]+)"', src).group(1),
        "адрес": re.search(r'address:\s*"([^"]+)"', src).group(1),
        "инженер": re.search(r'engineer:\s*"([^"]+)"', src).group(1),
        "пароль": DEMO_PASSWORD,
    }
    leaked = [name for name, value in secrets.items() if value and value in shell]
    check("в оболочке нет данных объекта", not leaked, "утекло: " + str(leaked))

    check("содержимое расшифровывается верным паролем",
          secrets["название объекта"] in page)
    check("в содержимом есть данные, которых нет в оболочке",
          secrets["инженер"] in page and secrets["инженер"] not in shell)

    # Неверный пароль обязан быть отвергнут, а не дать мусор.
    from gate import decrypt
    m = re.search(r'data-token="([^"]+)"[^>]*data-rounds="(\d+)"[^>]*>(.*?)</script>',
                  shell, re.S)
    payload, tok, rounds = m.group(3).strip(), m.group(1), int(m.group(2))
    try:
        decrypt(payload, DEMO_PASSWORD + "x", tok, rounds)
        check("неверный пароль отвергнут", False, "расшифровка прошла")
    except ValueError:
        check("неверный пароль отвергнут", True)
    # Подмена даже одного символа шифртекста ломает метку подлинности.
    flipped = payload[:-8] + ("A" if payload[-8] != "A" else "B") + payload[-7:]
    try:
        decrypt(flipped, DEMO_PASSWORD, tok, rounds)
        check("испорченный шифртекст отвергнут", False, "метка не сработала")
    except ValueError:
        check("испорченный шифртекст отвергнут", True)

    # Медиафайлы лежат в папке, имя которой выводится из пароля: смена
    # пароля переносит их и обнуляет старые прямые ссылки.
    from gate import private_dir_name
    priv = private_dir_name(DEMO_PASSWORD, tok)
    check("фото и документы лежат в закрытой папке z/<хеш>/",
          os.path.isdir(os.path.join(BUILD, token, priv.replace("/", os.sep))))
    check("в открытой assets/ нет ни фото, ни документов",
          not os.path.isdir(os.path.join(BUILD, token, "assets", "photos"))
          and not os.path.isdir(os.path.join(BUILD, token, "assets", "documents")))
    check("другая папка для другого пароля",
          private_dir_name("другой-пароль", tok) != priv)

    # Объект без пароля собирается как обычная открытая страница.
    obj = workdir("no-password")
    open(os.path.join(obj, "data.yaml"), "w", encoding="utf-8").write(
        'object:\n  title: "Дом без пароля"\n  client: "Тест"\n'
        '  status: "В работе"\n  token: "TestNoPasswordAa1Bb2Cc3Dd4Ee5Ff6G"\n'
        'stages:\n  - name: "Фундамент"\n    status: "не начат"\n'
        '    planned: "01.06.2025"\n')
    r = run(["generate.py", obj])
    m = re.search(r"build/([A-Za-z0-9]{32,})/", r.stdout)
    if m:
        open_tok = m.group(1)
        open_shell = read_shell(open_tok)
        check("без пароля страница открыта целиком",
              'id="gate-payload"' not in open_shell
              and "Дом без пароля" in open_shell)
        check("без пароля предупреждение напечатано",
              "открывается любому" in r.stdout)
        drop_build(open_tok)
    else:
        check("объект без пароля собрался", False, r.stderr[-300:])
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
    test_unused_assets()
    test_password_gate()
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
