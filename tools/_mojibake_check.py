# Поиск файлов, испорченных перекодировкой UTF-8 → CP1251 → UTF-8.
#
# Почему нужен именно этот признак. Русский текст, прочитанный как CP1251,
# превращается в пары вида «Р°», «Рµ», «СЂ»: каждый кириллический символ
# (два байта UTF-8) распадается на две однобайтовые буквы. Первой почти
# всегда оказывается «Р» (U+0420, байт D0) или «С» (U+0421, байт D1), а
# второй — знак из диапазона CP1251 0x80–0xBF или латинская пунктуация:
# ° ± µ ё № » ђ Ђ ‘ ’ “ ” • – — … љ њ ћ џ.
#
# Проверять одни «Ра», «Со» бессмысленно: так начинаются обычные слова
# («Работа», «Состояние»), и детектор даст сотни ложных срабатываний.
# Работает другое правило: в живом русском тексте после «Р» или «С» ВСЕГДА
# идёт буква русского алфавита, пробел, знак препинания или цифра. Если
# следом стоит «џ», «Ђ», «°» или U+00A0 — это гарантированно перекодировка.
import io
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
SKIP = ("build", "docs", ".vendor", ".tmp", ".tmp-tests", "tmp-tests",
        ".tmp-acceptance", ".git", "__pycache__")
EXT = {".py", ".html", ".css", ".js", ".md", ".yaml", ".yml", ".bat", ".json",
       ".svg", ".txt"}

# После «Р»/«С» допустимы: любая русская буква, пробельные, привычная
# пунктуация, цифры и латиница (для «СП 71» латиница не нужна, но пусть).
# Всё остальное после «Р»/«С» — признак испорченной пары.
BAD = re.compile(
    "[РС](?![А-Яа-яЁё\\s,.!?;:)\\]}\"'«»—–…0-9A-Za-z])"
)


def main() -> int:
    bad = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in EXT:
            continue
        if any(part in SKIP for part in path.parts):
            continue
        rel = path.relative_to(ROOT)
        if rel.name == "_mojibake_check.py":  # в самом детекторе есть «Р°»
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            print(f"не читается как UTF-8: {rel}")
            continue
        hits = BAD.findall(text)
        if hits:
            kinds = sorted({text[m.start():m.start() + 2] for m in BAD.finditer(text)})
            bad.append((rel, len(hits), kinds[:8]))

    if not bad:
        print("искажённых файлов нет")
        return 0
    for rel, count, kinds in bad:
        print(f"ИСПОРЧЕН: {rel} — {count} пар, напр. {kinds}")
    print(f"\nвсего испорчено: {len(bad)}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
