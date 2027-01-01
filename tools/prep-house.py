# -*- coding: utf-8 -*-
"""Готовит картинку дома для блока «Готовность объекта».

Зачем отдельный скрипт. Фотография дома лежит в папке «дизайн» с фоном
бумаги, и её нельзя просто вставить в страницу: прямоугольник со своим
оттенком читается как «картинка в рамке», а нам нужен дом, стоящий на
странице без подложки. Скрипт вырезает дом по фону, сжимает в WebP и
замеряет геометрию (кровля, стены, цоколь, окна, дверь), чтобы наложить
на фото подсветку выполненных частей ровно по их границам.

Запуск (нужен Pillow — он есть в bundled python):
    python tools/prep-house.py

Результат:
    template/assets/house/house.webp  — вырезанный дом с прозрачным фоном
    template/assets/house/house.json  — геометрия частей в долях (0..1)
"""

from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "дизайн" / "Снимок экрана 2027-01-01 131857.png"
OUT_DIR = ROOT / "template" / "assets" / "house"

# Допуск по цвету фона. Бумага ровная (#F4F1E9), но снимок сжат, поэтому у
# краёв цвет гуляет на несколько единиц.
BG_TOL = 20


def cut_out(img: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Заливка от краёв: всё, что связано с фоном, становится прозрачным."""
    img = img.convert("RGB")
    w, h = img.size
    px = img.load()
    bg = px[2, 2]

    def is_bg(c: tuple[int, int, int]) -> bool:
        return all(abs(c[i] - bg[i]) <= BG_TOL for i in range(3))

    seen = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def push(x: int, y: int) -> None:
        i = y * w + x
        if not seen[i] and is_bg(px[x, y]):
            seen[i] = 1
            q.append((x, y))

    for x in range(w):
        push(x, 0)
        push(x, h - 1)
    for y in range(h):
        push(0, y)
        push(w - 1, y)

    while q:
        x, y = q.popleft()
        if x > 0:
            push(x - 1, y)
        if x + 1 < w:
            push(x + 1, y)
        if y > 0:
            push(x, y - 1)
        if y + 1 < h:
            push(x, y + 1)

    alpha = Image.new("L", (w, h), 255)
    ap = alpha.load()
    for y in range(h):
        row = y * w
        for x in range(w):
            if seen[row + x]:
                ap[x, y] = 0

    # Съедаем светлую кайму: у границы выреза остаются пиксели, смешанные с
    # фоном, и без этого дом выглядит обведённым белым.
    alpha = erode(alpha, 2)

    rgba = img.convert("RGBA")
    rgba.putalpha(alpha)
    bbox = alpha.getbbox() or (0, 0, w, h)
    return rgba.crop(bbox), bbox


def erode(alpha: Image.Image, r: int) -> Image.Image:
    """Эрозия маски на r пикселей (Pillow не умеет — считаем сами)."""
    w, h = alpha.size
    src = alpha.load()
    out = Image.new("L", (w, h), 0)
    dst = out.load()
    # Разделимая эрозия: сначала по строкам, потом по столбцам.
    tmp = bytearray(w * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            if src[x, y] < 128:
                continue
            ok = True
            for d in range(-r, r + 1):
                xx = x + d
                if xx < 0 or xx >= w or src[xx, y] < 128:
                    ok = False
                    break
            if ok:
                tmp[row + x] = 1
    for y in range(h):
        for x in range(w):
            if not tmp[y * w + x]:
                continue
            ok = True
            for d in range(-r, r + 1):
                yy = y + d
                if yy < 0 or yy >= h or not tmp[yy * w + x]:
                    ok = False
                    break
            if ok:
                dst[x, y] = 255
    return out


def luma(c: tuple[int, int, int, int]) -> float:
    r, g, b, a = c
    return 0.299 * r + 0.587 * g + 0.114 * b


def profile(img: Image.Image) -> dict:
    """Замеряет строки дома: где кончается кровля, где начинается цоколь."""
    w, h = img.size
    px = img.load()

    solid = []          # сколько непрозрачных пикселей в строке
    warmth = []         # средняя «тёплость» непрозрачных пикселей
    bright = []         # средняя светлота непрозрачных пикселей
    for y in range(h):
        n = 0
        warm = 0.0
        lum = 0.0
        for x in range(w):
            c = px[x, y]
            if c[3] < 128:
                continue
            n += 1
            r, g, b = c[0], c[1], c[2]
            warm += (r - b)
            lum += luma(c)
        solid.append(n)
        warmth.append(warm / n if n else 0.0)
        bright.append(lum / n if n else 0.0)

    def first(pred, rng):
        for i in rng:
            if pred(i):
                return i
        return None

    top = first(lambda y: solid[y] > w * 0.02, range(h))
    bottom = first(lambda y: solid[h - 1 - y] > w * 0.10, range(h))
    bottom = h - 1 - bottom if bottom is not None else h - 1

    # Карниз: строка, где дом резко расширяется — под кровлей он во всю
    # ширину, а выше сужается к скатам.
    widest = max(solid[top:bottom])
    eaves = first(lambda y: y > top and solid[y] >= widest * 0.97,
                  range(top, bottom))

    # Цоколь: тёмная полоса внизу. Ищем снизу вверх первую строку, которая
    # заметно темнее стены.
    wall_from = eaves or top
    wall_lum = sum(bright[wall_from:bottom]) / max(1, bottom - wall_from)
    foundation = None
    for y in range(bottom - 1, wall_from, -1):
        if bright[y] > wall_lum - 12:
            foundation = y + 1
            break

    return {
        "top": top,
        "eaves": eaves,
        "foundation": foundation,
        "bottom": bottom,
        "widest": widest,
    }


def rects(img: Image.Image, probe: dict) -> list[dict]:
    """Ищет окна и дверь: светлые прямоугольники в полосе стены."""
    w, h = img.size
    px = img.load()
    y0 = probe["eaves"] or 0
    y1 = probe["foundation"] or probe["bottom"]

    # Фон стены — медиана светлоты полосы; окна заметно светлее.
    vals = []
    for y in range(y0 + 4, y1 - 4, 3):
        for x in range(0, w, 3):
            c = px[x, y]
            if c[3] >= 128:
                vals.append(luma(c))
    if not vals:
        return []
    vals.sort()
    base = vals[len(vals) // 2]

    mask = bytearray(w * h)
    for y in range(y0, y1):
        row = y * w
        for x in range(w):
            c = px[x, y]
            if c[3] >= 128 and luma(c) > base + 26:
                mask[row + x] = 1

    seen = bytearray(w * h)
    out = []
    for y in range(y0, y1):
        for x in range(w):
            i = y * w + x
            if not mask[i] or seen[i]:
                continue
            q = deque([(x, y)])
            seen[i] = 1
            minx = maxx = x
            miny = maxy = y
            area = 0
            while q:
                cx, cy = q.popleft()
                area += 1
                if cx < minx:
                    minx = cx
                if cx > maxx:
                    maxx = cx
                if cy < miny:
                    miny = cy
                if cy > maxy:
                    maxy = cy
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if x - 0 <= nx < w and y0 <= ny < y1:
                        j = ny * w + nx
                        if mask[j] and not seen[j]:
                            seen[j] = 1
                            q.append((nx, ny))
            bw = maxx - minx + 1
            bh = maxy - miny + 1
            if area < w * h * 0.0006 or bw < 8 or bh < 8:
                continue
            if not (1.1 <= bh / bw <= 4.5):
                continue
            out.append({
                "x": minx / w, "y": miny / h,
                "w": bw / w, "h": bh / h,
                "area": area,
            })
    out.sort(key=lambda r: -r["area"])
    return out[:8]


def main() -> int:
    if not SRC.is_file():
        print(f"нет исходника: {SRC}", file=sys.stderr)
        return 2
    img = Image.open(SRC)
    print("исходник:", img.size)

    cut, bbox = cut_out(img)
    w, h = cut.size
    print("bbox дома:", bbox, "→ кроп", cut.size)

    probe = profile(cut)
    print("строки:", probe)

    openings = rects(cut, probe)
    print("проёмы:", len(openings))

    def frac(v: int | None) -> float | None:
        return None if v is None else round(v / h, 4)

    geometry = {
        "size": [w, h],
        "eaves": frac(probe["eaves"]),
        "foundation": frac(probe["foundation"]),
        "bottom": frac(probe["bottom"]),
        "openings": [
            {k: round(o[k], 4) for k in ("x", "y", "w", "h")} for o in openings
        ],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / "house.webp"
    cut.save(target, "WEBP", quality=84, method=6)
    print("картинка:", target.name, target.stat().st_size, "байт")

    (OUT_DIR / "house.json").write_text(
        json.dumps(geometry, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps(geometry, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
