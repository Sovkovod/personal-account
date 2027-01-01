# Что именно отрисовалось в блоке «Готовность объекта»: окружение сцены,
# подписи и легенда. Читаем расшифрованную страницу (build/decrypted-js.html),
# потому что в оболочке данных нет — она под паролем.
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

path = Path("build/decrypted-js.html")
if not path.exists():
    print("нет build/decrypted-js.html — сначала запустите tools/gate-check.js")
    raise SystemExit(1)

text = path.read_text(encoding="utf-8")

i = text.find('<div class="scene">')
if i < 0:
    print("блок сцены не найден")
    raise SystemExit(1)

print("=== окружение блока (до сцены) ===")
before = text[max(0, i - 900):i]
before = re.sub(r"\n\s*\n+", "\n", before)
print(before[-800:])

print("\n=== сам блок сцены (начало) ===")
print(re.sub(r"\n\s*\n+", "\n", text[i:i + 700]))

end = text.find("</svg>", i) + len("</svg>")
print("\n=== после сцены ===")
print(re.sub(r"\n\s*\n+", "\n", text[end:end + 900]))

print("\n=== характеристики ===")
svg = text[i:end]
print(f"групп частей: {len(re.findall(r'scene__part--', svg))}")
for m in re.finditer(r'class="scene__part scene__part--(\w+) ([\w-]+)"', svg):
    print(f"  {m.group(1):12} {m.group(2)}")
alt = re.search(r'aria-label="([^"]+)"', svg)
print(f"aria-label: {alt.group(1) if alt else '—'}")
print(f"осталась ли полоса значков (ol.steps): {'ol class=\"steps\"' in text}")
print(f"битых ссылок на иконки: {text.count('icons/')}")
