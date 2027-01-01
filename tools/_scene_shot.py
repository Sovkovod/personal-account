# Снимок семи ступеней дома. Раскладка намеренно жёсткая: ячейка 280 px,
# подпись 18 px, промежуток 10 px — тогда положение рисунка на снимке
# считается формулой, и вторая половина проверки (_scene_probe.py) может
# брать пробы в точках, зная их координаты в viewBox.
import io
import shutil
import subprocess
import sys
from pathlib import Path

WS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WS))

import jinja2  # noqa: E402

from view import build_scene  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT = WS / "build"
OUT.mkdir(exist_ok=True)

CELL = 280          # ширина ячейки, px
CAPTION = 18        # высота подписи, px
GAP = 10            # промежуток между ячейками
PAD = 10            # поля страницы
COLS = 4
SVG_W, SVG_H = 320, 230   # viewBox


class FakeStage:
    def __init__(self, name, status_key, status_label):
        self.name, self.status_key, self.status_label = name, status_key, status_label


STEPS = [
    ("Участок", "Геология", "na", "Не применимо"),
    ("Фундамент", "Фундамент", "work", "В работе"),
    ("Коробка", "Несущие и ограждающие конструкции", "work", "В работе"),
    ("Кровля", "Кровля", "work", "В работе"),
    ("Сети", "Инженерные сети", "work", "В работе"),
    ("Отделка", "Отделка", "work", "В работе"),
    ("Готовый дом", "Итоговая приёмка", "check", "Приёмка"),
]

env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(str(WS / "template")),
    autoescape=jinja2.select_autoescape(["html"]),
)
tpl = env.get_template("scene.svg")

panels = []
for title, name, key, label in STEPS:
    scene = build_scene(FakeStage(name, key, label))
    panels.append(
        f'<figure class="cell"><figcaption>{title}</figcaption>'
        f'{tpl.render(view={"scene": scene})}</figure>'
    )

svg_h = CELL * SVG_H / SVG_W
rows = (len(STEPS) + COLS - 1) // COLS
page_h = PAD * 2 + rows * (CAPTION + svg_h + GAP)

page = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<link rel="stylesheet" href="assets/style.css">
<style>
* {{ box-sizing: border-box; }}
html, body {{ margin:0; padding:0; background:#FFFFFF; width:100%; }}
.wrap {{
  display:grid; grid-template-columns:repeat({COLS}, {CELL}px);
  gap:{GAP}px; padding:{PAD}px; width:max-content;
}}
.cell {{ margin:0; width:{CELL}px; }}
.cell figcaption {{
  height:{CAPTION}px; margin:0; overflow:hidden;
  font:600 11px/18px sans-serif; color:#63635E;
  text-transform:uppercase; letter-spacing:.05em;
}}
.cell .scene__svg {{ display:block; width:{CELL}px; max-width:none; }}
</style></head><body><div class="wrap">{''.join(panels)}</div></body></html>"""

(OUT / "_scenes.html").write_text(page, encoding="utf-8")
shutil.copytree(WS / "template" / "assets", OUT / "assets", dirs_exist_ok=True)

shot = OUT / "_scenes.png"
subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                f"--user-data-dir={OUT / '_edge_scenes'}",
                "--allow-file-access-from-files", "--virtual-time-budget=6000",
                f"--window-size={PAD * 2 + COLS * CELL + (COLS - 1) * GAP},"
                f"{int(page_h)}",
                f"--screenshot={shot}", (OUT / "_scenes.html").as_uri()],
               capture_output=True)
print(f"снимок: {shot}  ({shot.stat().st_size // 1024} КБ)")
print(f"ожидаемый размер: "
      f"{PAD * 2 + COLS * CELL + (COLS - 1) * GAP}×{int(page_h)}")
print(f"ячейка {CELL}px, рисунок {CELL}×{svg_h:.1f}px, ступеней {len(STEPS)}")
