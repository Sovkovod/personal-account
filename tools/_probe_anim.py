# Временная проверка разметки анимации сборки дома. Удалить после прогона.
import re
from pathlib import Path

h = Path("build/decrypted-js.html").read_text(encoding="utf-8")
i = h.find('<figure class="house"')
j = h.find("</figure>", i)
frag = h[i:j]

print("hz-rise в разметке:", "hz-rise" in frag, "| house__rise:", "house__rise" in frag)
print("callout остался в разметке:", "house__callout" in h)
print("hint в разметке:", "house__hint" in h)
print("открыто <g:", frag.count("<g "), "закрыто </g>:", frag.count("</g>"))
print("data-house на progress:", 'class="progress" data-house' in h)
print("--i у легенды, строк:", len(re.findall(r'legend__row is-\w+" style="--i:', h)))
print("зон с data-part:", len(re.findall(r'data-part="[^"]+"', frag)))
