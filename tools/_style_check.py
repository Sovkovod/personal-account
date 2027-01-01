# Проверка одного CSS-файла: не побывал ли он в перекодировке и всё ли на месте.
# Использование: python tools/_style_check.py <путь>
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# Тот же признак, что и в _mojibake_check.py: после «Р» или «С» не может
# стоять ничего, кроме русской буквы, пробела, цифры или обычной пунктуации.
BAD = re.compile("[РС](?![А-Яа-яЁё\\s,.!?;:)\\]}\"'«»—–…0-9A-Za-z])")

for raw in sys.argv[1:]:
    path = Path(raw)
    data = path.read_bytes()
    print(f"\n=== {path}")
    print(f"байт: {len(data)}  BOM: {data[:3] == b'\xef\xbb\xbf'}")
    crlf = data.count(b"\r\n")
    lf = data.count(b"\n") - crlf
    print(f"переводы строк: CRLF {crlf}, LF {lf}")

    text = data.decode("utf-8-sig")
    hits = BAD.findall(text)
    print(f"искажённых пар: {len(hits)}")
    if hits:
        kinds = sorted({text[m.start():m.start() + 2] for m in BAD.finditer(text)})
        print(f"  напр.: {kinds[:10]}")

    print(f"скобки: {{ {text.count('{')} }} {text.count('}')}")
    for needle in ("scene__threshold", "is-check .scene__lamp",
                   ".scene__svg", "scene__part.is-done", "7. Дом на текущем этапе"):
        print(f"  {'есть' if needle in text else 'НЕТ '}  {needle}")
    if "scene__threshold" in text:
        n = len(re.findall(r"\.scene__part\.is-\w+ \.scene__threshold", text))
        print(f"  threshold в правилах состояний: {n}")
