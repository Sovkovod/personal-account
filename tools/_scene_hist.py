# Что реально нарисовано на каждой панели снимка: гистограмма красок.
#
# Координатные пробы (tools/_scene_probe.py) спотыкаются о контурные линии и
# путают близкие заливки, поэтому здесь считаем иначе: берём все пиксели
# панели и раскладываем по палитре темы с узким допуском. Видно сразу, чем
# панель залита и нет ли на «Участке» чего-то лишнего.
#
# Запуск: tools/_scene_hist.py [build/_scenes.png]
import io
import sys
from collections import Counter
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from PIL import Image  # noqa: E402

CELL, CAPTION, GAP, PAD, COLS = 280, 18, 10, 10, 4
SVG_W, SVG_H = 320, 230

# Палитра темы (style.css). Допуск маленький: заливки «в работе» (#E3EBE6) и
# «приёмка» (#F6E7DA) отличаются в основном по красному каналу (227 против
# 246), поэтому широкий допуск их склеивает — и тогда проверка врёт.
PALETTE = {
    "зелень(построено)": (0x1E, 0x3A, 0x2B),
    "белая(фон)": (0xFF, 0xFF, 0xFF),
    "бумага-2": (0xEA, 0xE7, 0xE1),
    "в-работе": (0xE3, 0xEB, 0xE6),
    "приёмка": (0xF6, 0xE7, 0xDA),
    "терракота": (0xD9, 0x7B, 0x3F),
    "серый(контур)": (0x1A, 0x1A, 0x1A),
}

STEPS = ["Участок", "Фундамент", "Коробка", "Кровля", "Сети", "Отделка",
         "Готовый дом"]

path = Path(sys.argv[1] if len(sys.argv) > 1 else "build/_scenes.png")
im = Image.open(path).convert("RGB")
px = im.load()

TOL = 8


def nearest(p):
    best, bd = None, 10 ** 9
    for label, c in PALETTE.items():
        d = abs(p[0] - c[0]) + abs(p[1] - c[1]) + abs(p[2] - c[2])
        if d < bd:
            best, bd = label, d
    return (best, bd) if bd <= TOL * 3 else ("прочее/смесь", bd)


print(f"снимок {im.size}, допуск {TOL}\n")
for i, title in enumerate(STEPS):
    row, col = divmod(i, COLS)
    x0 = PAD + col * (CELL + GAP)
    y0 = PAD + row * (CAPTION + CELL * SVG_H / SVG_W + GAP) + CAPTION
    x1 = int(x0 + CELL)
    y1 = int(y0 + CELL * SVG_H / SVG_W)
    counts = Counter()
    for y in range(int(y0), y1):
        for x in range(x0, x1):
            counts[nearest(px[x, y])[0]] += 1
    total = sum(counts.values())
    print(f"--- {i}: {title}  ({total} px)")
    for label, n in counts.most_common(6):
        share = n / total * 100
        print(f"     {label:20} {n:6}  {share:5.1f}%")
