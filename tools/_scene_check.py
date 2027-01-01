# Отрисовка дома на всех этапах: проверяем, что каждая ступень собирается,
# что части не наезжают друг на друга и что уровни идут по порядку.
import io
import re
import sys
from pathlib import Path

WS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WS))

from view import SCENE_PARTS, build_scene  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


class FakeStage:
    def __init__(self, name, status_key="work", status_label="В работе"):
        self.name = name
        self.status_key = status_key
        self.status_label = status_label


# Второй элемент — status_key, как его отдаёт model.py: na | none | work |
# check | done. Русские подписи («в работе», «принят») здесь не годятся.
NAMES = [
    ("Геология", "na"),
    ("Фундамент", "done"),
    ("Несущие и ограждающие конструкции", "work"),
    ("Кровля", "work"),
    ("Инженерные сети", "work"),
    ("Отделка", "work"),
    ("Итоговая приёмка", "check"),
]

import jinja2  # noqa: E402

env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(str(WS / "template")),
    autoescape=jinja2.select_autoescape(["html"]),
)
tpl = env.get_template("scene.svg")

# Каждая ступень должна содержать все части предыдущей — дом достраивается,
# а не перерисовывается заново.
prev = set()
for name, status in NAMES:
    scene = build_scene(FakeStage(name, status))
    parts = {p for p in SCENE_PARTS[scene["level"]]}
    missing = prev - parts
    assert not missing, f"{name}: потеряны части {missing}"
    prev = parts
    out = tpl.render(view={"scene": scene})
    assert out.count("<svg") == 1, name
    # Две группы стоят вне списка частей этапа: «plot» — разметка участка
    # (дом ещё не начат, частей нет вовсе), «chimney» — труба, вынесенная
    # отдельным слоем, чтобы её основание спряталось под скатом.
    drawn = set(re.findall(r"scene__part--(\w+)", out)) - {"chimney", "plot"}
    assert drawn == parts, f"{name}: нарисовано {drawn}, ожидалось {parts}"
    print(f"{name:38} → {scene['level']:12} {status:14} "
          f"частей {len(parts)}: {','.join(sorted(parts)) or '—'}")

# Ступени идут строго по возрастанию: предыдущая — подмножество следующей.
print("\nпорядок ступеней:")
order = [(lvl, SCENE_PARTS[lvl]) for lvl in
         ("plot", "foundation", "walls", "roof", "engineering", "finish", "handover")]
for (l1, p1), (l2, p2) in zip(order, order[1:]):
    assert set(p1) <= set(p2), f"{l1} → {l2}"
    print(f"  {l1:12} ⊂ {l2}")

# Состояния: текущая часть акцентная, остальные — построенные.
scene = build_scene(FakeStage("Кровля", "work"))
print("\nсостояния для «Кровля / work»:", scene["tone"])
assert scene["tone"]["roof"] == "is-work"
assert scene["tone"]["walls"] == "is-done"
assert scene["tone"]["foundation"] == "is-done"

scene = build_scene(FakeStage("Кровля", "check", "Приёмка"))
assert scene["tone"]["roof"] == "is-check", scene["tone"]

scene = build_scene(FakeStage("Итоговая приёмка", "work"))
assert not scene["is_empty"], scene

# Принятый этап целиком: активная часть тоже зелёная, а не «в работе».
scene = build_scene(FakeStage("Кровля", "done", "Принят инженером"))
assert scene["tone"]["roof"] == "is-done", scene["tone"]

# Незнакомый этап не роняет страницу: пустой участок.
scene = build_scene(FakeStage("Благоустройство", "work"))
assert scene["level"] == "plot" and scene["is_empty"], scene

# Нет этапов вообще.
scene = build_scene(None)
assert scene["is_empty"], scene

print("\nвсе ступени собраны, порядок накопительный, незнакомые имена безопасны")
