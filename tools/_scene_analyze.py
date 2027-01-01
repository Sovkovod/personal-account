# Пиксельный разбор снимка семи ступеней дома.
#
# У модели нет зрения, поэтому геометрию проверяем числами: печатаем
# ASCII-растр каждой панели, где буквой обозначен цвет краски. Так сразу
# видно, доехала ли труба до кровли, не легла ли плита поверх блока и
# появляется ли дорожка только на приёмке.
#
# Обозначения: G — зелень (построено), w — светлая заливка (в работе),
# T — терракота (приёмка), . — бумага (не построено), - — контурная линия,
# пробел — фон страницы.
#
# Использование: python tools/_scene_analyze.py build/_scenes.png <число панелей>
import io
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from PIL import Image  # noqa: E402

GREEN = (0x1E, 0x3A, 0x2B)
MIST = (0xE3, 0xEB, 0xE6)
TERRA = (0xD9, 0x7B, 0x3F)
PAPER = (0xEA, 0xE7, 0xE1)
LINE = (0x63, 0x63, 0x5E)
WHITE = (0xFF, 0xFF, 0xFF)

TITLES = ["Участок", "Фундамент", "Коробка", "Кровля",
          "Сети", "Отделка", "Готовый дом"]
COLS = 4


def near(p, c, tol=42):
    return abs(p[0] - c[0]) < tol and abs(p[1] - c[1]) < tol and abs(p[2] - c[2]) < tol


def classify(p):
    if near(p, GREEN):
        return "G"
    if near(p, MIST):
        return "w"
    if near(p, TERRA):
        return "T"
    if near(p, WHITE, 10):
        return " "
    if near(p, LINE, 60):
        return "-"
    if near(p, PAPER, 16):
        return "."
    return " "


path = Path(sys.argv[1] if len(sys.argv) > 1 else "build/_scenes.png")
count = int(sys.argv[2]) if len(sys.argv) > 2 else len(TITLES)
im = Image.open(path).convert("RGB")
W, H = im.size
px = im.load()
print(f"снимок {W}×{H}, панелей {count}")

rows = (count + COLS - 1) // COLS
cw, ch = W // COLS, H // rows
stats = []
for i in range(count):
    r_, c_ = divmod(i, COLS)
    # Отступы от краёв ячейки: иначе в кадр попадают соседние панели.
    x0, y0 = c_ * cw + 16, r_ * ch + 34
    x1, y1 = (c_ + 1) * cw - 16, (r_ + 1) * ch - 10
    pw, ph = x1 - x0, y1 - y0
    tallies = {"G": 0, "w": 0, "T": 0, ".": 0}
    print(f"\n--- панель {i}: {TITLES[i] if i < len(TITLES) else '?'}")
    for ry in range(28):
        line = ""
        for rx in range(46):
            sx = x0 + rx * pw // 46
            sy = y0 + ry * ph // 28
            ch_ = classify(px[sx, sy])
            line += ch_
            if ch_ in tallies:
                tallies[ch_] += 1
        print("   " + line)
    stats.append(tallies)
    print(f"   зелень {tallies['G']:4}  в-работе {tallies['w']:4}  "
          f"терракота {tallies['T']:3}  бумага {tallies['.']:4}")

print("\nрост зелени по ступеням (должен быть неубывающим):",
      [s["G"] for s in stats])
ok = all(a <= b for a, b in zip([s["G"] for s in stats],
                                [s["G"] for s in stats][1:]))
print("зелень растёт монотонно:", "да" if ok else "НЕТ")
terr = [s["T"] for s in stats]
print("терракота видна только на приёмке:",
      "да" if terr[-1] > 0 and sum(terr[:-1]) < 6 else "НЕТ")
