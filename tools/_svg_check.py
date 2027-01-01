# Быстрая проверка scene.svg: группы частей, подстановка состояния, целость тегов.
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

path = Path("template/scene.svg")
text = path.read_text(encoding="utf-8")

print("=== группы частей ===")
for m in re.finditer(r'<g class="(scene__part[^"]*)"', text):
    print(f"  {m.group(1)}")

print("\n=== заголовок svg ===")
head = text[text.find("<svg"):text.find("<svg") + 200]
print(head)

print(f"\nтегов <g: {text.count('<g ')}  </g>: {text.count('</g>')}")
print(f"шаблонных tone-подстановок: {len(re.findall(r'tone\[', text))}")
print(f"if-блоков: {len(re.findall(r'{% if', text))}  "
      f"endif: {len(re.findall(r'{% endif', text))}")

# Ссылки tone[...] обязаны называть части, которые есть в наборе этапа.
parts = set(re.findall(r"tone\['(\w+)'\]", text))
expected = {"foundation", "walls", "roof", "engineering", "finish", "handover"}
print(f"\nчасти в tone: {sorted(parts)}")
print(f"неизвестные: {sorted(parts - expected) or 'нет'}")
print(f"не покрытые: {sorted(expected - parts) or 'нет'}")

missing_css = []
css = Path("template/assets/style.css").read_text(encoding="utf-8")
for cls in sorted(set(re.findall(r'class="(scene__[a-z_]+)"', text))):
    if f".{cls}" not in css:
        missing_css.append(cls)
print(f"\nклассов без CSS: {missing_css or 'нет'}")
