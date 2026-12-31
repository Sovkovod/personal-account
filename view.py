"""Подготовка данных для шаблона: лента активности, форматирование, view-модель.

Здесь вся «умная» логика, которой не место в HTML:
  * автолента событий из выездов и смены статусов дефектов;
  * русские подписи статусов, дат и склонений;
  * пресеты демо-фото, если aссетов нет.

Шаблон получает уже готовые строки — оператор может менять текст,
не заглядывая в код.
"""
from __future__ import annotations

import datetime as dt

from model import (
    ActivityItem, DEFECT_CHAIN, DEFECT_STATUS_LABEL, ObjectData,
    fmt_date, fmt_date_short,
)
from pin import PBKDF2_ROUNDS as PIN_ROUNDS

MONTHS_GEN = ("января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря")
WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница",
            "суббота", "воскресенье")

# Файлы объекта лежат в подпапке assets/ — ссылки в разметке должны
# указывать туда же, иначе фото и документы не откроются.
ASSETS_PREFIX = "assets/"


def plural(n: int, one: str, few: str, many: str) -> str:
    """1 замечание / 2 замечания / 5 замечаний."""
    n = abs(int(n)) % 100
    if 11 <= n <= 14:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def human_date(value, with_year: bool = False) -> str:
    if not value:
        return ""
    text = fmt_date_short(value)
    return f"{text} {value.year}" if with_year else text


def days_word(n: int) -> str:
    return plural(n, "день", "дня", "дней")


# --------------------------------------------------------------------------
# Лента активности
# --------------------------------------------------------------------------

def build_activity(data: ObjectData, limit: int = 7) -> list[dict]:
    """Собирает ленту: если оператор задал activity вручную — берём её,
    иначе выводим автоматически из выездов, дефектов и этапов."""
    items: list[dict] = []

    if data.activity:
        for a in data.activity:
            items.append({
                "date": a.date,
                "date_label": human_date(a.date, with_year=True),
                "text": a.text,
                "kind": a.kind,
            })
    else:
        for v in data.done_visits:
            found = [d for d in data.defects if d.found_date == v.date]
            text = f"Отчёт по выезду №{v.num}"
            if v.stage:
                text += f", этап «{v.stage}»"
            if found:
                text += (f", найдено {len(found)} "
                         f"{plural(len(found), 'замечание', 'замечания', 'замечаний')}")
            items.append({
                "date": v.date,
                "date_label": human_date(v.date, with_year=True),
                "text": text,
                "kind": "visit",
            })

        for d in data.defects:
            for ev in d.history:
                if ev.status_key == "найдено":
                    text = f"Дефект {d.id} выявлен — {d.place or 'объект'}"
                elif ev.status_key == "принято":
                    text = f"Дефект {d.id} устранён, принят инженером"
                elif ev.status_key == "устранено":
                    text = f"Дефект {d.id} отмечен устранённым, ждёт проверки"
                else:
                    text = f"Дефект {d.id} передан бригаде"
                items.append({
                    "date": ev.date,
                    "date_label": human_date(ev.date, with_year=True),
                    "text": text,
                    "kind": "defect",
                })

        for s in data.stages:
            if s.status_key in ("check", "done") and (s.done or s.planned):
                when = s.done or s.planned
                verb = "принят" if s.status_key == "done" else "предъявлен к приёмке"
                items.append({
                    "date": when,
                    "date_label": human_date(when, with_year=True),
                    "text": f"Этап «{s.name}» {verb}",
                    "kind": "stage",
                })

    items.sort(key=lambda x: x["date"], reverse=True)
    return items[:limit]


# --------------------------------------------------------------------------
# Пресеты заглушек для фото
# --------------------------------------------------------------------------

# Пять нейтральных «чертёжных» пресетов. Плейсхолдер рисуется в CSS/SVG,
# поэтому не тянет ни одного байта изображения.
PHOTO_PRESETS = (
    ("wall", "Кладка · стена"),
    ("roof", "Кровля · скат"),
    ("slab", "Плита · армирование"),
    ("frame", "Каркас · узел"),
    ("site", "Участок · общий вид"),
)

# По этим словам заглушка понимает, что за снимок тут появится. Раньше
# вид выбирался только хешем, и на месте фото фундамента могло стоять
# «Кровля · скат» — подпись врала о содержимом.
PRESET_KEYWORDS = (
    (("фундамент", "плит", "армир", "бетон", "ростверк", "стяжк"), "slab"),
    (("кровл", "крыш", "скат", "стропил", "мансард", "водосток"), "roof"),
    (("кладк", "стен", "коробк", "кирпич", "газобетон", "перегородк"), "wall"),
    (("каркас", "узел", "перекрыт", "балк", "колонн", "монолит"), "frame"),
    (("участок", "фасад", "территор", "общий", "благоустрой"), "site"),
)

_PRESET_BY_KEY = {key: (key, label) for key, label in PHOTO_PRESETS}


def _preset(seed: str, context: str = "") -> tuple[str, str]:
    """Вид и подпись заглушки: по смыслу текста, иначе — по хешу.

    Контекст — то, что оператор уже написал рядом: этап, место дефекта,
    название альбома. Если совпадений нет, работает прежний хеш, поэтому
    вид заглушки остаётся стабильным для одного и того же места.
    """
    low = context.lower()
    for words, key in PRESET_KEYWORDS:
        if any(w in low for w in words):
            return _PRESET_BY_KEY[key]
    return PHOTO_PRESETS[sum(seed.encode("utf-8")) % len(PHOTO_PRESETS)]


def placeholder_variant(seed: str) -> str:
    return _preset(seed)[0]


def placeholder_label(seed: str) -> str:
    return _preset(seed)[1]


# --------------------------------------------------------------------------
# View-модель
# --------------------------------------------------------------------------

class PinRequired(Exception):
    pass


def build_view(data: ObjectData) -> dict:
    stages = []
    total = len(data.stages)
    for i, s in enumerate(data.stages):
        stages.append({
            "num": f"{i + 1:02d}",
            "name": s.name,
            "status_key": s.status_key,
            "status_label": s.status_label,
            "planned": fmt_date(s.planned),
            "done": fmt_date(s.done),
            "comment": s.comment,
            "is_current": data.current_stage is s,
        })

    defects = []
    for d in sorted(data.defects, key=lambda x: x.id):
        step_states = []
        for idx, key in enumerate(DEFECT_CHAIN):
            if idx < d.chain_index:
                state = "past"
            elif idx == d.chain_index:
                state = "now"
            else:
                state = "future"
            step_states.append({
                "key": key,
                "label": DEFECT_STATUS_LABEL[key],
                "state": state,
            })
        defects.append({
            "id": d.id,
            "status_key": d.status_key,
            "status_label": d.status_label,
            "is_open": d.is_open,
            "is_overdue": d.is_overdue,
            "found_date": fmt_date(d.found_date),
            "stage": d.stage,
            "place": d.place,
            "description": d.description,
            "norm": d.norm,
            "deadline": fmt_date(d.deadline),
            "deadline_label": human_date(d.deadline, with_year=False),
            "steps": step_states,
            "before": _photo_view(
                d.photo_before, d.id + "-b",
                f"Дефект {d.id} при обнаружении",
                f"{d.stage} {d.place} {d.description}"),
            "after": _photo_view(
                d.photo_after, d.id + "-a",
                f"Дефект {d.id} после устранения",
                f"{d.stage} {d.place} {d.description}"),
            "history": [
                {"date": fmt_date(ev.date), "label": ev.status_label}
                for ev in sorted(d.history, key=lambda e: e.date)
            ] if d.history else [],
        })

    visits = []
    for v in data.done_visits:
        # Подпись по умолчанию называет выезд и дату: на странице рядом
        # стоят снимки разных выездов, и «Фото выезда» без номера не
        # говорит, к какому из них относится снимок.
        base = f"Фото выезда №{v.num}, {human_date(v.date, with_year=True)}"
        photos = [
            _photo_view(p, f"v{v.num}-{i}", f"{base} — снимок {i + 1}",
                        f"{v.stage} {v.summary}")
            for i, p in enumerate(v.photos)
        ]
        visits.append({
            "num": v.num,
            "num_label": f"№{v.num}",
            "date": fmt_date(v.date),
            "date_label": human_date(v.date, with_year=True),
            "stage": v.stage,
            "summary": v.summary,
            "photos": photos,
            "photo_count": len(photos),
        })

    # Тематические альбомы: контроль качества, скрытые работы, приёмка.
    # Свежие — вперёд, альбомы без даты идут в конец (дата необязательна).
    # Сортируем по настоящей дате, а не по строке «дд.мм.гггг»: строкой
    # «03.12.2026» оказалось бы больше «26.11.2026».
    albums = []
    for i, a in enumerate(data.photo_albums):
        # Подпись по умолчанию называет альбом: подборок несколько, и
        # «Фото объекта» не подсказывает, к какой из них снимок относится.
        base = a.title or "Фотоальбом"
        photos = [
            _photo_view(p, f"a{i}-{j}", f"{base} — снимок {j + 1}",
                        f"{a.stage} {a.note} {base}")
            for j, p in enumerate(a.photos)
        ]
        albums.append({
            "_date": a.date or dt.date.min,
            "title": a.title,
            "slug": f"album-{i + 1}",
            "date": fmt_date(a.date),
            "date_label": human_date(a.date, with_year=True),
            "stage": a.stage,
            "note": a.note,
            "photos": photos,
            "photo_count": len(photos),
            "has_date": a.date is not None,
        })
    # Сначала альбомы с датой (свежие вперёд), затем без даты — как заданы.
    # Сортировка устойчивая, поэтому альбомы без даты сохраняют порядок
    # из data.yaml.
    albums.sort(key=lambda x: (x["has_date"], x["_date"]), reverse=True)
    for a in albums:
        del a["_date"], a["has_date"]

    documents = []
    # Документы могут быть закрыты PIN-кодом. Тогда их файлы лежат не в
    # assets/, а в каталоге с именем-хешем (см. generate.py), и URL
    # появляется только после ввода PIN — в разметке его нет.
    gated = bool(data.pin_documents)
    for doc in data.documents:
        # Значок показывает настоящее расширение: в разделе лежат не только
        # PDF, а «PDF» на файле .docx вводит в заблуждение.
        name = doc.rel or doc.file or ""
        ext = name.rsplit(".", 1)[-1].upper() if "." in name else ""
        # 5+ символов — это уже не расширение, а часть имени: не показываем.
        if doc.exists:
            ext = ext if 0 < len(ext) <= 4 else "ФАЙЛ"
        else:
            ext = ""
        documents.append({
            "title": doc.title,
            "type_label": doc.type_label,
            "date": fmt_date(doc.date),
            # rel, а не file: file обнуляется, когда файла нет, а имя для
            # скачивания нужно ровно у существующего документа.
            "filename": name,
            "ext": ext,
            "url": None if (gated or not doc.exists)
                   else f"{ASSETS_PREFIX}{doc.file}",
            "gated": gated and doc.exists,
            "exists": doc.exists,
            "size": doc.size,
        })

    open_defects = data.open_defects
    closed_defects = data.closed_defects
    overdue = [d for d in open_defects if d.is_overdue]

    nxt = data.next_visit
    last = data.last_visit
    planned = [v for v in data.visits if v.is_planned]
    planned = sorted(planned, key=lambda v: v.date)

    current = data.current_stage
    current_percent = 0
    if current:
        stage_weight = {"none": 0, "work": 60, "check": 85, "done": 100}
        current_percent = stage_weight.get(current.status_key, 0)

    return {
        "object": {
            "title": data.title,
            "client": data.client,
            "address": data.address,
            "status_label": data.status_label,
            "status_key": data.status_key,
            "token": data.token,
            "engineer": data.engineer,
            "phone": data.phone,
            "phone_href": data.phone_href,
            "chat": data.chat,
            "chat_label": data.chat_label or "Написать в чат",
            "company": data.company,
            # Сам PIN в разметку не попадает никогда — только факт,
            # что раздел закрыт, и число итераций для WebCrypto.
            "pin": bool(data.pin_documents),
            "pin_rounds": PIN_ROUNDS,
        },
        "stages": stages,
        "stage_total": total,
        "stages_done": sum(1 for s in data.stages if s.status_key == "done"),
        "current": {
            "name": current.name if current else "—",
            "status_label": current.status_label if current else "",
            "percent": current_percent,
            "index": (data.stages.index(current) + 1) if current else 0,
            "total": total,
        },
        "progress": data.progress_percent,
        "defects": defects,
        "defect_count": len(defects),
        "open_count": len(open_defects),
        "closed_count": len(closed_defects),
        "overdue_count": len(overdue),
        "visits": visits,
        "visit_count": len(visits),
        "albums": albums,
        "album_count": len(albums),
        "album_photo_count": sum(a["photo_count"] for a in albums),
        "documents": documents,
        "document_count": len(documents),
        "next_visit": {
            "date": fmt_date(nxt.date) if nxt else "",
            "date_label": human_date(nxt.date, with_year=True) if nxt else "",
            "weekday": WEEKDAYS[nxt.date.weekday()] if nxt else "",
            "stage": nxt.stage if nxt else "",
            "summary": nxt.summary if nxt else "",
            "num": nxt.num if nxt else "",
            "days_left": (nxt.date - dt.date.today()).days if nxt else None,
            "is_planned": nxt.is_planned if nxt else False,
        } if nxt else None,
        "last_visit": {
            "date": fmt_date(last.date),
            "date_label": human_date(last.date, with_year=True),
            "num": last.num,
            "summary": last.summary,
            "stage": last.stage,
        } if last else None,
        "activity": build_activity(data),
        "generated": data.generated_at.strftime("%d.%m.%Y %H:%M"),
        "generated_year": data.generated_at.year,
    }


def _photo_view(photo, seed: str, fallback: str = "",
                context: str = "") -> dict | None:
    """Готовит одно фото для шаблона.

    fallback — осмысленный текст на случай, когда оператор подпись не
    написал: у каждого места на странице он свой («Фото выезда №4,
    29.11.2026» вместо безликого «Фото объекта»). context помогает
    заглушке выбрать подходящую штриховку и уточняющую строку.
    """
    if photo is None:
        return None
    caption = photo.caption or fallback
    if photo.exists and photo.src:
        return {"src": f"{ASSETS_PREFIX}{photo.src}", "caption": caption,
                "real": True, "variant": "", "label": ""}
    variant, label = _preset(seed, f"{context} {caption}")
    return {"src": None, "caption": caption, "real": False,
            "variant": variant, "label": label}
