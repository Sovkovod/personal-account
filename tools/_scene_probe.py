# Точная проверка рисунка дома по пикселям снимка.
#
# Раскладка снимка известна из tools/_scene_shot.py: ячейки 280 px в 4 колонки,
# подпись 18 px, промежуток 10 px, поля 10 px. Значит, положение рисунка
# в каждой ячейке считается формулой, а точка viewBox (x, y) переводится
# в пиксель снимка. Это позволяет не угадывать по расту, а спрашивать
# конкретные места: «что лежит в центре плиты», «докуда дошла труба»,
# «стоит ли блок на грунте, а не на плите».
#
# Запуск: tools/_scene_probe.py [build/_scenes.png]
import io
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from PIL import Image  # noqa: E402

CELL, CAPTION, GAP, PAD, COLS = 280, 18, 10, 10, 4
SVG_W, SVG_H = 320, 230

GREEN = (0x1E, 0x3A, 0x2B)
WORK = (0xE3, 0xEB, 0xE6)
TERRA = (0xD9, 0x7B, 0x3F)
PAPER = (0xEA, 0xE7, 0xE1)
WHITE = (0xFF, 0xFF, 0xFF)

STEPS = ["Участок", "Фундамент", "Коробка", "Кровля", "Сети", "Отделка",
         "Готовый дом"]

path = Path(sys.argv[1] if len(sys.argv) > 1 else "build/_scenes.png")
im = Image.open(path).convert("RGB")
px = im.load()


def near(p, c, tol=26):
    return abs(p[0] - c[0]) < tol and abs(p[1] - c[1]) < tol and abs(p[2] - c[2]) < tol


def name(p):
    for label, c in (("зелень", GREEN), ("в работе", WORK), ("терракота", TERRA),
                     ("бумага", PAPER), ("фон", WHITE)):
        if near(p, c):
            return label
    return f"иное {p}"


def probe(index: int, vx: float, vy: float) -> str:
    """Цвет в точке viewBox (vx, vy) на панели index."""
    row, col = divmod(index, COLS)
    x = PAD + col * (CELL + GAP) + vx / SVG_W * CELL
    y = PAD + row * (CAPTION + CELL * SVG_H / SVG_W + GAP) + CAPTION \
        + vy / SVG_H * CELL * SVG_H / SVG_W
    return name(px[int(round(x)), int(round(y))])


# Точки: середина плиты, середина стены, скат, труба, окно, блок сетей,
# дорожка, разметка участка.
POINTS = [
    ("плита (центр)", 152, 204),
    ("стена (центр)", 152, 136),
    ("скат кровли", 152, 84),
    ("труба", 219, 50),
    ("окно левое", 98, 150),
    ("дверь", 152, 172),
    ("блок сетей", 294, 199),
    ("дорожка", 152, 204),
    ("разметка участка", 152, 202),
]

print(f"снимок {im.size}\n")
print(f"{'точка':22}" + "".join(f"{s:13}" for s in STEPS))
print("-" * (22 + 13 * len(STEPS)))
rows_out = {}
for label, vx, vy in POINTS:
    cells = [probe(i, vx, vy) for i in range(len(STEPS))]
    rows_out[label] = cells
    print(f"{label:22}" + "".join(f"{c:13}" for c in cells))

print("\nпроверки:")
# Плита: пусто на участке, дальше всегда в материале.
slab = rows_out["плита (центр)"]
assert slab[0] in ("фон", "иное", "разметка"), slab
print(f"  плита появляется с фундамента: {slab[1:]} — "
      f"{'да' if slab[1] != 'фон' else 'НЕТ'}")

# Стена: появляется не раньше коробки.
wall = rows_out["стена (центр)"]
print(f"  стена до коробки отсутствует: участок={wall[0]}, "
      f"фундамент={wall[1]}, коробка={wall[2]}")

# Окно: появляется только на отделке (и на приёмке).
win = rows_out["окно левое"]
print(f"  окно: {win}")
# Блок сетей: только с этапа сетей.
unit = rows_out["блок сетей"]
print(f"  блок сетей: {unit}")
# Разметка: только на участке.
plot = rows_out["разметка участка"]
print(f"  разметка участка: {plot}")
