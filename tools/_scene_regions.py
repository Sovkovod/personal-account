# Проверка геометрии дома по областям снимка.
#
# Берём прямоугольник в координатах viewBox и смотрим преобладающую краску —
# так одна контурная линия не сбивает ответ, как в точечных пробах.
#
# Ключевое: для каждой области ЗАРАНЕЕ известно, что там должно быть на каждом
# этапе. Это и есть проверка — сравнить ожидание с фактом, а не «посмотреть,
# что получилось». Ожидания выведены из геометрии scene.svg и правил
# накопительных частей в view.py (SCENE_PARTS):
#
#   этап          части на рисунке
#   plot          — (только разметка участка)
#   foundation    фундамент
#   walls         фундамент + стены с фронтоном
#   roof          фундамент + стены + кровля + труба
#   engineering   всё выше + сети
#   finish        всё выше + окна и дверь
#   handover      всё выше + дорожка
#
# Акцентная (текущая) часть получает светлую заливку «в работе» или
# терракоту на приёмке; всё построенное раньше — плотную зелень.
#
# Запуск: tools/_scene_regions.py [build/_scenes.png]
import io
import sys
from collections import Counter
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from PIL import Image  # noqa: E402

CELL, CAPTION, GAP, PAD, COLS = 280, 18, 10, 10, 4
SVG_W, SVG_H = 320, 230
SCALE = CELL / SVG_W

PALETTE = {
    "зелень": (0x1E, 0x3A, 0x2B),
    "фон": (0xFF, 0xFF, 0xFF),
    "бумага": (0xEA, 0xE7, 0xE1),
    "в работе": (0xE3, 0xEB, 0xE6),
    "приёмка": (0xF6, 0xE7, 0xDA),
    "терракота": (0xD9, 0x7B, 0x3F),
    "контур": (0x1A, 0x1A, 0x1A),
    "фон-страницы": (0xF1, 0xF0, 0xEE),
}

STEPS = ["Участок", "Фундамент", "Коробка", "Кровля", "Сети", "Отделка",
         "Готовый дом"]

# Области — внутри заливок, подальше от контуров. Пробу «стена» держим слева
# и ниже окна (x 76..96, y 178..188): правее начинается дверь, и на отделке
# проба попадала бы в её светлую заливку вместо стены.
REGIONS = {
    "фронтон": (140, 70, 164, 92),
    "стена": (76, 178, 96, 188),
    "плита": (60, 198, 100, 210),
    "труба": (210, 44, 226, 56),
    "окно": (78, 134, 92, 146),
    "блок сетей": (282, 190, 306, 210),
    "дорожка": (142, 205, 164, 214),
    "небо над стеной": (60, 60, 90, 80),
}

# Ожидание: область → краска на каждом из семи этапов по порядку.
W = "в работе"
G = "зелень"
F = "фон"
T = "приёмка"

EXPECT = {
    # Фронтон — часть стен: пусто до коробки, дальше построен.
    "фронтон":         [F, F, W, G, G, G, G],
    # Плита: появляется на фундаменте.
    "плита":           [F, W, G, G, G, G, G],
    # Труба — часть кровли: пусто до кровли.
    "труба":           [F, F, F, W, G, G, G],
    # Окно: место занято стеной до отделки, на отделке — светлая заливка.
    "окно":            [F, F, W, G, G, W, G],
    # Блок сетей: только с этапа сетей.
    "блок сетей":      [F, F, F, F, W, G, G],
    # Дорожка: до приёмки там плита, на приёмке — терракотовая заливка.
    "дорожка":         [F, W, G, G, G, G, T],
    # Над стеной всегда небо: фронтон туда не достаёт.
    "небо над стеной": [F, F, F, F, F, F, F],
    # Стена: пусто, пока её нет; на отделке в пробу попадает край двери.
    "стена":           [F, F, W, G, G, G, G],
}

path = Path(sys.argv[1] if len(sys.argv) > 1 else "build/_scenes.png")
im = Image.open(path).convert("RGB")
px = im.load()


def region(index: int, vx0: float, vy0: float, vx1: float, vy1: float) -> str:
    row, col = divmod(index, COLS)
    ox = PAD + col * (CELL + GAP)
    oy = PAD + row * (CAPTION + CELL * SVG_H / SVG_W + GAP) + CAPTION
    counts = Counter()
    for y in range(int(vy0 * SCALE), int(vy1 * SCALE)):
        for x in range(int(vx0 * SCALE), int(vx1 * SCALE)):
            sx, sy = ox + x, oy + y
            if not (0 <= sx < im.width and 0 <= sy < im.height):
                continue
            p = px[int(sx), int(sy)]
            best, bd = None, 10 ** 9
            for label, c in PALETTE.items():
                d = (p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2
                if d < bd:
                    best, bd = label, d
            counts[best] += 1
    return counts.most_common(1)[0][0]


print(f"снимок {im.size}, областей {len(REGIONS)}\n")
print(f"{'область':17}" + "".join(f"{s:14}" for s in STEPS))
print("-" * (17 + 14 * len(STEPS)))

bad = []
for label, box in REGIONS.items():
    got = [region(i, *box) for i in range(len(STEPS))]
    want = EXPECT[label]
    print(f"{label:17}" + "".join(
        f"{(g if g == w else g + '≠' + w):14}" for g, w in zip(got, want)))
    for i, (g, w) in enumerate(zip(got, want)):
        if g != w:
            bad.append(f"{label} / {STEPS[i]}: ожидалось «{w}», получено «{g}»")

print()
if bad:
    print(f"РАСХОЖДЕНИЙ: {len(bad)}")
    for b in bad:
        print(f"  - {b}")
    raise SystemExit(1)
print("геометрия сходится: каждая часть появляется точно на своём этапе, "
      "просветов и наложений нет")
