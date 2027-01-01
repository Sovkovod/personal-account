"""Подготовка данных для шаблона: лента активности, форматирование, view-модель.

Здесь вся «умная» логика, которой не место в HTML:
  * автолента событий из выездов и смены статусов дефектов;
  * русские подписи статусов, дат и склонений;
  * группировка отчётов по этапам — иначе при 30 выездах раздел
    превращается в бесконечную ленту;
  * форматирование телефона и ссылок на карту;
  * пресеты заглушек, если ассетов нет.

Шаблон получает уже готовые строки — оператор может менять текст,
не заглядывая в код.
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse

from gate import GATE_ROUNDS, private_dir_name
from model import (
    DEFECT_CHAIN, DEFECT_STATUS_LABEL, ObjectData,
    fmt_date, fmt_date_short,
)

MONTHS_GEN = ("января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря")
WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница",
            "суббота", "воскресенье")

# Файлы объекта лежат в подпапке assets/ — ссылки в разметке должны
# указывать туда же, иначе фото и документы не откроются.
ASSETS_PREFIX = "assets/"

# Вес статуса этапа для процента готовности. «Не применимо» здесь нет
# намеренно: такие этапы в расчёт не входят вовсе (см. counted_stages).
STAGE_WEIGHT = {"none": 0, "work": 50, "check": 85, "done": 100, "na": 0}
PROGRESS_WEIGHT = {"none": 0.0, "work": 0.5, "check": 0.85, "done": 1.0}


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


def format_phone(phone: str) -> str:
    """Красивый номер: +7 (987) 271-42-12.

    Оператор вправе записать телефон как угодно — «89872714212»,
    «+7 987 271 42 12», «8-987-271-42-12». В YAML он пишет как удобно,
    а страница показывает единый вид: читать цифры подряд неудобно,
    особенно с телефона.
    """
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]
    if len(digits) == 10:
        return (f"+7 ({digits[0:3]}) {digits[3:6]}-"
                f"{digits[6:8]}-{digits[8:10]}")
    return phone.strip()


def maps_url(address: str) -> str:
    """Ссылка на карту по адресу объекта.

    Точных координат у оператора обычно нет, поэтому открываем поиск по
    адресу: Яндекс.Карты сами находят дом по строке.
    """
    if not address:
        return ""
    return "https://yandex.ru/maps/?text=" + urllib.parse.quote(address.strip())


def display_title(title: str) -> str:
    """Название объекта в кавычках: «Дом в Кулаево, 82 м²».

    Кавычки ставит шаблон, а не оператор: в YAML легко забыть одну из
    пары, и тогда на странице висит одинокая «ёлочка» — так и случилось
    с названием «Дом в Кулаево», 82 м²».
    """
    text = (title or "").strip()
    if not text:
        return ""
    if text[0] in "«\"'":
        return text
    return f"«{text}»"


# --------------------------------------------------------------------------
# Схема-домик
# --------------------------------------------------------------------------

# Слои дома на схеме — как «разрез» на основном сайте технадзора.
# Ключ слоя ищется в названии этапа, поэтому оператору достаточно назвать
# этап «Кровля» или «Инженерные сети», чтобы он встал на своё место.
SCHEME_LAYERS = (
    ("roof", ("кровл", "крыш", "стропил")),
    ("walls", ("несущ", "огражд", "стен", "кладк", "коробк", "каркас",
               "конструкц")),
    ("engineering", ("инженер", "сет", "коммуникац", "отоплен", "водоснаб",
                     "электр", "вентил")),
    ("foundation", ("фундамент", "плит", "геолог", "основан")),
)


def scheme_key(name: str) -> str:
    """Какому слою схемы соответствует этап (пусто — ни одному)."""
    low = (name or "").lower()
    for key, words in SCHEME_LAYERS:
        if any(w in low for w in words):
            return key
    return ""


def stage_percent(stage) -> int:
    return STAGE_WEIGHT.get(stage.status_key, 0)


# --------------------------------------------------------------------------
# Формулировки для дефектов
# --------------------------------------------------------------------------

def history_sentence(event) -> str:
    """Дата смены статуса по-человечески.

    «03.12.2026 Найдено» клиенту ничего не говорит. В карточке дефекта
    должно быть написано, что именно произошло и когда: «обнаружен
    3 декабря 2026», «устранён 24 декабря 2026», «принят инженером
    26 декабря 2026».

    У первых двух вех даты нет намеренно. Дата обнаружения уже стоит
    отдельной плиткой в фактах карточки, а день передачи бригаде клиенту
    ничего не решает: он ждёт устранения. Даты остаются там, где они и
    есть смысл вехи, — у устранения и приёмки.
    """
    day = human_date(event.date, with_year=True)
    if event.status_key == "найдено":
        return "обнаружен"
    if event.status_key == "у бригады":
        return "передан бригаде"
    if event.status_key == "устранено":
        return f"устранён {day}"
    if event.status_key == "принято":
        return f"принят инженером {day}"
    return f"{event.status_label} {day}"


# --------------------------------------------------------------------------
# Лента активности
# --------------------------------------------------------------------------

def build_activity(data: ObjectData, limit: int = 7) -> list[dict]:
    """Собирает ленту: если оператор задал activity вручную — берём её,
    иначе выводим автоматически из выездов, дефектов и этапов.

    У каждой записи есть якорь: нажав на событие, клиент попадает в тот
    раздел, откуда оно взялось. Листать страницу вниз, чтобы найти тот
    самый выезд, не нужно.
    """
    items: list[dict] = []

    if data.activity:
        for a in data.activity:
            items.append({
                "date": a.date,
                "date_label": human_date(a.date, with_year=True),
                "text": a.text,
                "kind": a.kind,
                "anchor": "",
                "anchor_label": "",
            })
    else:
        for v in data.done_visits:
            found = [d for d in data.visible_defects
                     if d.found_date == v.date]
            text = f"Отчёт {v.report_label}"
            if v.stage:
                text += f" по этапу «{v.stage}»"
            if found:
                text += (f", найдено {len(found)} "
                         f"{plural(len(found), 'замечание', 'замечания', 'замечаний')}")
            items.append({
                "date": v.date,
                "date_label": human_date(v.date, with_year=True),
                "text": text,
                "kind": "visit",
                "anchor": f"#visit-{v.num}",
                "anchor_label": f"Открыть отчёт {v.report_label}",
            })

        for d in data.visible_defects:
            for ev in d.history:
                if ev.status_key == "найдено":
                    text = f"Дефект № {d.id} выявлен — {d.place or 'объект'}"
                elif ev.status_key == "принято":
                    text = f"Дефект № {d.id} устранён, принят инженером"
                elif ev.status_key == "устранено":
                    text = f"Дефект № {d.id} отмечен устранённым, ждёт проверки"
                else:
                    text = f"Дефект № {d.id} передан бригаде"
                items.append({
                    "date": ev.date,
                    "date_label": human_date(ev.date, with_year=True),
                    "text": text,
                    "kind": "defect",
                    "anchor": f"#defect-{d.id}",
                    "anchor_label": f"Открыть дефект № {d.id}",
                })

        for s in data.stages:
            if s.status_key in ("check", "done") and (s.done or s.planned):
                when = s.done or s.planned
                verb = ("принят инженером" if s.status_key == "done"
                        else "предъявлен к приёмке")
                items.append({
                    "date": when,
                    "date_label": human_date(when, with_year=True),
                    "text": f"Этап «{s.name}» {verb}",
                    "kind": "stage",
                    "anchor": "",
                    "anchor_label": "",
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
    (("кладк", "стен", "коробк", "кирпич", "газобетон", "перегородк",
      "несущ", "огражд"), "wall"),
    (("каркас", "узел", "перекрыт", "балк", "колонн", "монолит"), "frame"),
    (("участок", "фасад", "территор", "общий", "благоустрой"), "site"),
)

_PRESET_BY_KEY = {key: (key, label) for key, label in PHOTO_PRESETS}


def _preset(seed: str, context: str = "") -> tuple[str, str]:
    """Вид и подпись заглушки: по смыслу текста, иначе — по хешу.

    Контекст — то, что оператор уже написал рядом: этап, место дефекта.
    Если совпадений нет, работает прежний хеш, поэтому вид заглушки
    остаётся стабильным для одного и того же места.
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

def build_view(data: ObjectData) -> dict:
    # Кабинет под паролем: медиафайлы лежат не в assets/, а в закрытой
    # папке с именем-хешем (см. gate.py и generate.py). Имя папки знает
    # только расшифрованная страница, поэтому угадать её нельзя.
    gated = bool(data.password)
    if gated:
        media_prefix = private_dir_name(data.password, data.token) + "/"
    else:
        media_prefix = ASSETS_PREFIX

    counted = data.counted_stages
    counted_index = {id(s): i + 1 for i, s in enumerate(counted)}
    current = data.current_stage

    stages = []
    for i, s in enumerate(data.stages):
        stages.append({
            "num": f"{i + 1:02d}",
            "name": s.name,
            "slug": f"stage-{i + 1}",
            "status_key": s.status_key,
            "status_label": s.status_label,
            "is_na": s.status_key == "na",
            "is_current": current is s,
            "planned": fmt_date(s.planned),
            "done": fmt_date(s.done),
            "comment": s.comment,
            "detail": s.detail,
            "checks": s.checks,
            "check_count": len(s.checks),
            "percent": stage_percent(s),
            "scheme_key": scheme_key(s.name),
            "counted_num": counted_index.get(id(s), 0),
        })

    # Схема-домик: слои дома, на которые встали этапы. Пустые слои
    # показываются приглушённо — клиент видит, что работа ещё впереди.
    #
    # Этапы «не применимо» на рисунок не встают: у заказчика в списке
    # бывают «Геология» и «Проект», которые ведёт не подрядчик. Без
    # этого фильтра фундамент на схеме доставался «Геологии» — она первая
    # в списке и попадает под слово «геолог».
    def pick(key: str):
        matched = [s for s in stages if s["scheme_key"] == key]
        return (next((s for s in matched if s["status_key"] != "na"), None)
                or (matched[0] if matched else None))

    layers: dict[str, dict] = {}
    for key, _ in SCHEME_LAYERS:
        stage = pick(key)
        if stage is not None and stage["status_key"] == "na":
            stage = None
        layers[key] = {
            "key": key,
            "slug": stage["slug"] if stage else "",
            "name": stage["name"] if stage else "",
            "status_key": stage["status_key"] if stage else "none",
            "status_label": stage["status_label"] if stage else "Не начат",
            "percent": stage["percent"] if stage else 0,
            "linked": bool(stage),
            "is_na": False,
        }

    # Отделка и итоговая приёмка не имеют своего конструктивного слоя, но
    # на рисунке дома им есть место: отделка — коробка дома, приёмка —
    # готовый силуэт с ключами. Без этого два последних этапа выпадали из
    # схемы, и дом выглядел достроенным раньше времени.
    finish_stage = next(
        (s for s in stages
         if s["scheme_key"] == "" and any(w in (s["name"] or "").lower()
                                          for w in ("отделк", "чистов", "внутрен"))),
        None,
    )
    handover_stage = next(
        (s for s in stages
         if s["scheme_key"] == "" and any(w in (s["name"] or "").lower()
                                          for w in ("приёмк", "приемк", "сдач",
                                                    "ключ", "итогов"))),
        None,
    )

    # Отчёты: сначала разбираем каждый, потом раскладываем по этапам.
    visits_by_num: dict[int, dict] = {}
    visit_cards = []
    for v in data.done_visits:
        base = f"Отчёт {v.report_label}"
        photos = [
            _photo_view(p, f"v{v.num}-{i}",
                        f"{base} — снимок {i + 1}",
                        f"{v.stage} {v.summary}", media_prefix)
            for i, p in enumerate(v.photos)
        ]
        card = {
            "num": v.num,
            "num_label": f"№ {v.num}",
            "report_label": v.report_label,
            "anchor": f"visit-{v.num}",
            "date": fmt_date(v.date),
            "date_label": human_date(v.date, with_year=True),
            "weekday": WEEKDAYS[v.date.weekday()],
            "stage": v.stage,
            "summary": v.summary,
            "photos": photos,
            "photo_count": len(photos),
        }
        visit_cards.append(card)
        visits_by_num[v.num] = card

    # Группировка по этапам: 30 выездов одной лентой читать невозможно,
    # поэтому отчёты складываются под свой этап, а раскрываются по клику.
    visit_groups = []
    used = set()
    for i, s in enumerate(stages):
        group = [v for v in visit_cards if v["stage"] == s["name"]]
        if not group:
            continue
        used.update(v["num"] for v in group)
        visit_groups.append({
            "num": f"{len(visit_groups) + 1:02d}",
            "name": s["name"],
            "slug": s["slug"],
            "status_key": s["status_key"],
            "status_label": s["status_label"],
            "visits": group,
            "count": len(group),
            "photo_count": sum(v["photo_count"] for v in group),
            "is_current": s["is_current"],
        })
    rest = [v for v in visit_cards if v["num"] not in used]
    if rest:
        visit_groups.append({
            "num": f"{len(visit_groups) + 1:02d}",
            "name": "Прочие выезды",
            "slug": "stage-other",
            "status_key": "none",
            "status_label": "",
            "visits": rest,
            "count": len(rest),
            "photo_count": sum(v["photo_count"] for v in rest),
            "is_current": False,
        })

    defects = []
    for d in sorted(data.visible_defects, key=lambda x: x.id):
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
        visit = visits_by_num.get(d.visit) if d.visit else None
        defects.append({
            "id": d.id,
            "anchor": f"defect-{d.id}",
            "title": f"Дефект № {d.id}",
            "status_key": d.status_key,
            "status_label": d.status_label,
            "is_open": d.is_open,
            "found_date": fmt_date(d.found_date),
            "found_label": human_date(d.found_date, with_year=True),
            "stage": d.stage,
            "place": d.place,
            "description": d.description,
            "norm": d.norm,
            "steps": step_states,
            "report": {
                "label": visit["report_label"],
                "date": visit["date"],
                "date_label": visit["date_label"],
                "anchor": visit["anchor"],
            } if visit else None,
            "before": _photo_view(
                d.photo_before, d.id + "-b",
                f"Дефект № {d.id} при обнаружении",
                f"{d.stage} {d.place} {d.description}", media_prefix),
            "after": _photo_view(
                d.photo_after, d.id + "-a",
                f"Дефект № {d.id} после устранения",
                f"{d.stage} {d.place} {d.description}", media_prefix),
            "history": [
                {"date": fmt_date(ev.date),
                 "label": ev.status_label,
                 "sentence": history_sentence(ev)}
                for ev in sorted(d.history, key=lambda e: e.date)
            ],
        })

    open_defects = data.open_defects
    closed_defects = data.closed_defects

    documents = []
    for doc in data.documents:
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
            "url": f"{media_prefix}{doc.file}" if doc.exists else "",
            "exists": doc.exists,
            "size": doc.size,
        })

    nxt = data.next_visit
    last = data.last_visit

    # Плитка «Открытые дефекты» ведёт прямо к замечанию: один открытый —
    # к его карточке, несколько — к разделу целиком.
    if len(open_defects) == 1:
        open_anchor = f"#defect-{open_defects[0].id}"
        open_anchor_label = f"Открыть дефект № {open_defects[0].id}"
    elif open_defects:
        open_anchor = "#defects"
        open_anchor_label = "Открыть список дефектов"
    else:
        open_anchor = ""
        open_anchor_label = ""

    return {
        "object": {
            "title": display_title(data.title),
            "title_plain": data.title,
            "client": data.client,
            "address": data.address,
            "address_url": maps_url(data.address),
            "status_label": data.status_label,
            "status_key": data.status_key,
            "token": data.token,
            "engineer": data.engineer,
            "phone": format_phone(data.phone),
            "phone_href": data.phone_href,
            "company": data.company,
            "messengers": [
                {"name": m.name, "label": m.label, "url": m.url}
                for m in data.messengers
            ],
            "gated": gated,
            "gate_rounds": GATE_ROUNDS,
        },
        "stages": stages,
        "stage_total": len(counted),
        "stages_done": sum(1 for s in counted if s.status_key == "done"),
        "scheme_layers": [layers[key] for key, _ in SCHEME_LAYERS],
        # Схема на странице обращается к частям дома по имени, а не по
        # порядку в кортеже: перестановка SCHEME_LAYERS не должна менять
        # рисунок.
        "house": {
            **layers,
            "finish": {
                "slug": finish_stage["slug"] if finish_stage else "",
                "name": finish_stage["name"] if finish_stage else "",
                "status_key": finish_stage["status_key"] if finish_stage else "none",
                "status_label": finish_stage["status_label"] if finish_stage else "Не начат",
                "linked": bool(finish_stage),
                "is_na": False,
            },
            "handover": {
                "slug": handover_stage["slug"] if handover_stage else "",
                "name": handover_stage["name"] if handover_stage else "",
                "status_key": handover_stage["status_key"] if handover_stage else "none",
                "status_label": handover_stage["status_label"] if handover_stage else "Не начат",
                "linked": bool(handover_stage),
            },
            # Порядок обхода фотографии: снизу вверх, как строят. Нужен для
            # ссылок поверх снимка — они идут в том же порядке, что и зоны,
            # иначе клавиатура прыгает по картинке хаотично.
            "parts": [
                layer for layer in (
                    layers["foundation"],
                    layers["engineering"],
                    layers["walls"],
                    finish_stage and {
                        "slug": finish_stage["slug"],
                        "name": finish_stage["name"],
                        "status_key": finish_stage["status_key"],
                        "status_label": finish_stage["status_label"],
                        "linked": True,
                        "is_na": False,
                    },
                    layers["roof"],
                ) if layer
            ],
        },
        "current": {
            "name": current.name if current else "—",
            "status_label": current.status_label if current else "",
            "percent": stage_percent(current) if current else 0,
            "index": counted_index.get(id(current), 0) if current else 0,
            "total": len(counted),
            "slug": next((s["slug"] for s in stages if s["is_current"]), ""),
        },
        "progress": data.progress_percent,
        "defects": defects,
        "defect_count": len(defects),
        "open_count": len(open_defects),
        "closed_count": len(closed_defects),
        "open_anchor": open_anchor,
        "open_anchor_label": open_anchor_label,
        "open_ids": [d.id for d in open_defects],
        "visits": visit_cards,
        "visit_count": len(visit_cards),
        "visit_groups": visit_groups,
        "group_count": len(visit_groups),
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
        } if nxt else None,
        "last_visit": {
            "date": fmt_date(last.date),
            "date_label": human_date(last.date, with_year=True),
            "num": last.num,
            "report_label": last.report_label,
            "anchor": f"#visit-{last.num}",
            "summary": last.summary,
            "stage": last.stage,
        } if last else None,
        "activity": build_activity(data),
        "generated": data.generated_at.strftime("%d.%m.%Y %H:%M"),
        "generated_year": data.generated_at.year,
    }


def _photo_view(photo, seed: str, fallback: str = "",
                context: str = "", prefix: str = ASSETS_PREFIX) -> dict | None:
    """Готовит одно фото для шаблона.

    fallback — осмысленный текст на случай, когда оператор подпись не
    написал: у каждого места на странице он свой («Отчёт № 16, 18 декабря
    2026 — снимок 1» вместо безликого «Фото объекта»). context помогает
    заглушке выбрать подходящую штриховку и уточняющую строку.
    """
    if photo is None:
        return None
    caption = photo.caption or fallback
    if photo.exists and photo.src:
        return {"src": f"{prefix}{photo.src}", "caption": caption,
                "real": True, "variant": "", "label": ""}
    variant, label = _preset(seed, f"{context} {caption}")
    return {"src": None, "caption": caption, "real": False,
            "variant": variant, "label": label}
