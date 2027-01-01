# Проверка настоящей страницы объекта на ширине 360 px: рисуется ли дом,
# сколько занимает рисунок и какой вес у первой загрузки.
#
# Страница под паролем, поэтому берём расшифрованную версию
# (build/decrypted-js.html от tools/gate-check.js) и кладём её рядом с
# настоящими assets, чтобы подключились стили и скрипты.
#
# Запуск: python tools/_scene_page.py
import io
import re
import shutil
import subprocess
import sys
from pathlib import Path

WS = Path(__file__).resolve().parent.parent
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

TOKEN = "x7Kq9m2PzR4tVw8nB3hJ5cL0aY6uE1dF9sG2"
BUILD = WS / "build"
PAGE = BUILD / TOKEN / "index.html"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PY = (r"C:\Users\konst\.dsh\dsh-runtimes\dsh-primary-runtime"
      r"\dependencies\python\python.exe")

src = BUILD / "decrypted-js.html"
if not src.exists():
    print("нет build/decrypted-js.html — сначала tools/gate-check.js")
    raise SystemExit(1)
if not PAGE.exists():
    print(f"нет {PAGE} — сначала generate.py")
    raise SystemExit(1)

# Расшифрованную страницу кладём как index.html в папку объекта: рядом уже
# лежат assets/ и закрытая папка с фото, поэтому стили подхватятся.
shutil.copyfile(src, PAGE)
print(f"подставлена расшифрованная страница: {PAGE}")
print(f"вес HTML: {PAGE.stat().st_size / 1024:.1f} КБ")

# Вес первой загрузки: сам HTML, стили и скрипт. Изображения в него не входят.
total = PAGE.stat().st_size
for rel in ("assets/style.css", "assets/app.js"):
    f = BUILD / TOKEN / rel
    if f.exists():
        n = f.stat().st_size
        total += n
        print(f"  {rel:22} {n / 1024:8.1f} КБ")
print(f"первая загрузка (HTML+CSS+JS): {total / 1024:.1f} КБ "
      f"при лимите 1024 КБ")

# Снимок на 360 px: важна сама страница, а не отдельная панель с рисунком.
shot = BUILD / "_page360.png"
subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                f"--user-data-dir={BUILD / '_edge_page'}",
                "--allow-file-access-from-files", "--virtual-time-budget=9000",
                "--window-size=360,1400", f"--screenshot={shot}",
                PAGE.as_uri()],
               capture_output=True)
print(f"\nснимок 360 px: {shot} ({shot.stat().st_size // 1024} КБ)")

# Разбор: ищем вертикальные границы рисунка дома — по зелёной краске.
r = subprocess.run([PY, "-c", f"""
from PIL import Image
im = Image.open(r"{shot}").convert("RGB")
px = im.load()
W, H = im.size
print(f"размер снимка: {{W}}x{{H}}")

GREEN = (0x1E, 0x3A, 0x2B)
def is_green(p):
    return abs(p[0]-GREEN[0])<40 and abs(p[1]-GREEN[1])<40 and abs(p[2]-GREEN[2])<40

# Ищем полосу строк, где зелень встречается, — это и есть рисунок дома.
rows = []
for y in range(H):
    n = 0
    for x in range(0, W, 2):
        if is_green(px[x, y]):
            n += 1
    if n > 6:
        rows.append(y)
if not rows:
    print("зелень в кадре не найдена")
else:
    y0, y1 = rows[0], rows[-1]
    print(f"дом по вертикали: y {{y0}}..{{y1}} ({{y1-y0}} px)")
    # Ширина зелени на этой полосе.
    xs = [x for y in range(y0, y1+1, 3) for x in range(W) if is_green(px[x, y])]
    print(f"дом по горизонтали: x {{min(xs)}}..{{max(xs)}} ({{max(xs)-min(xs)}} px из {{W}})")
    # Не выходит ли за края экрана.
    print("вылезает за экран:", "НЕТ" if min(xs) > 0 and max(xs) < W-1 else "ДА")
    # Проверка, что страница в принципе отрисовалась: ищем любой тёмный текст.
    dark = sum(1 for y in range(0, H, 3) for x in range(0, W, 3)
               if sum(px[x, y]) < 200)
    print(f"тёмных пикселей (текст/контуры): {{dark}}")
"""], capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r.stdout.strip() or r.stderr[-600:])
