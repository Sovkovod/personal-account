# Восстановление CSS после аварии с перекодировкой.
#
# Что произошло: файл прочитали через Get-Content (на русской Windows это
# CP1251), а записали через Set-Content -Encoding utf8. UTF-8-байты русского
# текста были истолкованы как CP1251-символы и заново закодированы в UTF-8 —
# получилась двойная кодировка. Код CSS (латиница, цифры, скобки) не пострадал,
# испортились только русские комментарии.
#
# Обратный ход: взять текущий текст, закодировать в CP1251 (получим исходные
# UTF-8-байты) и прочитать их как UTF-8.
#
# Скрипт ничего не пишет, пока не убедится, что восстановление сходится:
# строки, которые были ASCII, обязаны остаться байт в байт, а признак
# перекодировки обязан исчезнуть. Иначе — отказ без изменений.
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BAD = re.compile("[РС](?![А-Яа-яЁё\\s,.!?;:)\\]}\"'«»—–…0-9A-Za-z])")

path = Path(sys.argv[1] if len(sys.argv) > 1 else
            "template/assets/style.css")
data = path.read_bytes()
text = data.decode("utf-8-sig")
print(f"файл: {path}  байт: {len(data)}")
print(f"искажённых пар ДО: {len(BAD.findall(text))}")

try:
    raw = text.encode("cp1251")
except UnicodeEncodeError as exc:
    print(f"НЕ восстановить: символ вне CP1251 — {exc}")
    raise SystemExit(2)

try:
    fixed = raw.decode("utf-8")
except UnicodeDecodeError as exc:
    print(f"НЕ восстановить: обратное чтение не даёт UTF-8 — {exc}")
    raise SystemExit(2)

print(f"искажённых пар ПОСЛЕ: {len(BAD.findall(fixed))}")
print(f"скобки: было {{ {text.count('{')} }} {text.count('}')}, "
      f"стало {{ {fixed.count('{')} }} {fixed.count('}')}")

# Сходимость: ни одна строка не должна потеряться, а ASCII-строки — измениться.
old_lines, new_lines = text.splitlines(), fixed.splitlines()
print(f"строк: было {len(old_lines)}, стало {len(new_lines)}")
if len(old_lines) != len(new_lines):
    print("ОТКАЗ: разное число строк")
    raise SystemExit(3)

changed = sum(1 for a, b in zip(old_lines, new_lines) if a != b)
ascii_changed = [a for a, b in zip(old_lines, new_lines)
                 if a != b and a.isascii()]
print(f"изменилось строк: {changed}")
if ascii_changed:
    print(f"ОТКАЗ: затронуты ASCII-строки ({len(ascii_changed)}), напр.:")
    for line in ascii_changed[:5]:
        print(f"  {line!r}")
    raise SystemExit(4)

if BAD.findall(fixed):
    print("ОТКАЗ: признак перекодировки остался")
    raise SystemExit(5)

# В CP1251-обороте мог потеряться BOM — восстанавливаем исходное состояние
# переводов строк и записываем ровно те байты, что получились.
out = fixed.encode("utf-8")
if data[:3] == b"\xef\xbb\xbf":
    out = b"\xef\xbb\xbf" + out
path.write_bytes(out)
print(f"записано байт: {len(out)}")
print("готово: комментарии читаются по-русски, код не тронут")
