"""Загрузка и валидация data.yaml.

Модуль намеренно не зависит от jinja2: его можно запустить отдельно,
чтобы проверить данные перед генерацией:

    python generate.py --check объекты/дом-луговое

Все сообщения об ошибках — человеческие, с номером строки YAML.
Никаких traceback: оператор не программист.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

try:  # pyyaml лежит либо в системе, либо в каталоге .vendor рядом с проектом
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


# --------------------------------------------------------------------------
# Константы предметной области
# --------------------------------------------------------------------------

OBJECT_STATUSES = {
    "в работе": "В работе",
    "сдан": "Сдан",
    "гарантия": "Гарантия",
}

STAGE_STATUSES = {
    "не начат": "none",
    "в работе": "work",
    "приёмка": "check",
    "принят": "done",
    # Этап, которого у объекта нет: геология на готовом проекте, проект
    # от сторонней организации. Такой этап виден в списке серым, чтобы
    # клиент понимал, что ничего не пропущено, но на процент готовности
    # он не влияет — иначе «неприменимое» тянуло бы шкалу вниз.
    "не применимо": "na",
}

# Подписи статусов этапа. «Принят» само по себе ничего не объясняет,
# поэтому в подписи прямо сказано, кем и что принято.
STAGE_STATUS_LABEL = {
    "none": "Не начат",
    "work": "В работе",
    "check": "Идёт приёмка",
    "done": "Принят инженером",
    "na": "Не применимо",
}

# Цепочка статусов дефекта: порядок важен, по нему считается прогресс.
DEFECT_CHAIN = ["найдено", "у бригады", "устранено", "принято"]
DEFECT_STATUS_LABEL = {
    "найдено": "Найдено",
    "у бригады": "Передано бригаде",
    "устранено": "Устранено",
    "принято": "Принято",
}
DEFECT_OPEN = {"найдено", "у бригады"}

# Сметы здесь нет намеренно: смету на строительство составляет подрядчик,
# а не технадзор. В кабинете лежат документы по надзору — договор на
# технический надзор и акты приёмки этапов.
DOC_TYPES = {
    "договор": "Договор на технадзор",
    "акт": "Акт приёмки этапа",
    "ведомость": "Дефектная ведомость",
    "проект": "Проект",
    "прочее": "Документ",
}

DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9]{32,}$")
DEFECT_ID_RE = re.compile(r"^D-\d{2,3}$")


# --------------------------------------------------------------------------
# Ошибка валидации
# --------------------------------------------------------------------------

@dataclass
class Issue:
    line: int | None
    message: str
    hint: str = ""

    def render(self, source: str) -> str:
        head = f"{source}"
        if self.line:
            head += f", строка {self.line}"
        out = f"  ✖ {head}: {self.message}"
        if self.hint:
            out += f"\n     подсказка: {self.hint}"
        return out


class DataError(Exception):
    """Набор ошибок валидации, готовый к печати."""

    def __init__(self, source: str, issues: list[Issue]):
        self.source = source
        self.issues = issues
        super().__init__(f"{len(issues)} ошибок в {source}")

    def render(self) -> str:
        lines = [f"\nДанные не прошли проверку — {self.source}"]
        for issue in self.issues:
            lines.append(issue.render(self.source))
        lines.append(
            "\nСтраница НЕ сгенерирована. Исправьте перечисленные поля и "
            "запустите генератор снова.\n"
        )
        return "\n".join(lines)


# --------------------------------------------------------------------------
# Разбор дат
# --------------------------------------------------------------------------

def parse_date(value: Any, line: int | None, path: str,
               issues: list[Issue], required: bool = True) -> dt.date | None:
    if value is None or value == "":
        if required:
            issues.append(Issue(line, f"не заполнено обязательное поле «{path}»",
                                "формат даты — ДД.ММ.ГГГГ, например 03.01.2026"))
        return None
    if isinstance(value, dt.date):
        return value
    text = str(value).strip()
    m = DATE_RE.match(text)
    if not m:
        issues.append(Issue(
            line, f"дата «{path}» = «{text}» записана неверно",
            "нужен формат ДД.ММ.ГГГГ, например 03.01.2026"))
        return None
    day, month, year = (int(x) for x in m.groups())
    try:
        return dt.date(year, month, day)
    except ValueError:
        issues.append(Issue(
            line, f"дата «{path}» = «{text}» не существует в календаре",
            "проверьте число и месяц"))
        return None


def fmt_date(value: dt.date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else ""


def fmt_date_short(value: dt.date | None) -> str:
    """3 января — для ленты активности и подписей."""
    if not value:
        return ""
    months = ("января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря")
    return f"{value.day} {months[value.month - 1]}"


# --------------------------------------------------------------------------
# Модель данных
# --------------------------------------------------------------------------

@dataclass
class Photo:
    src: str | None          # относительный путь внутри assets/ или None
    caption: str
    exists: bool = False
    # Путь, как его записал оператор (после нормализации), — хранится даже
    # когда файла нет. По нему генератор понимает, какие файлы в рабочей
    # папке никем не упомянуты: фото лежит, а на страницу не попадает.
    rel: str | None = None


@dataclass
class Stage:
    name: str
    status_key: str          # none | work | check | done | na
    status_label: str
    planned: dt.date | None
    done: dt.date | None
    comment: str
    # Смысловая нагрузка этапа: «что это и что мы проверяли». Список
    # этапов сам по себе ничего не объясняет клиенту, поэтому у каждого
    # этапа есть абзац detail и перечень проверенных пунктов checks.
    detail: str = ""
    checks: list[str] = field(default_factory=list)
    line: int | None = None


@dataclass
class Visit:
    num: int
    date: dt.date
    stage: str
    summary: str
    photos: list[Photo] = field(default_factory=list)
    # Номер отчёта. Оператор нумерует отчёты своим порядком, и он не
    # обязан совпадать с номером выезда: «отчёт № 2» может быть по
    # выезду № 14. Пусто — отчёт называется по номеру выезда.
    report: str = ""
    # Выезд, скрытый от клиента: внутренняя заметка инженера. В данные
    # попадает, но на страницу не выводится — фото и выводы бывают
    # черновыми, и клиенту их показывать рано.
    hidden: bool = False
    line: int | None = None

    @property
    def is_planned(self) -> bool:
        """Выезд с будущей датой — это план, отчёта по нему ещё нет.

        Схему YAML расширять не нужно: оператор просто заранее заводит
        запись выезда, а страница сама относит её к «Следующему выезду».
        """
        return self.date > dt.date.today()

    @property
    def report_label(self) -> str:
        return self.report or f"№ {self.num}"


@dataclass
class Messenger:
    """Кнопка связи: Telegram, MAX, WhatsApp — что угодно.

    Список, а не одно поле: у клиента может быть удобнее один мессенджер,
    у инженера — другой, и заставлять выбирать между ними не нужно.
    """
    name: str
    label: str
    url: str
    line: int | None = None


@dataclass
class DefectEvent:
    date: dt.date
    status_label: str
    status_key: str


@dataclass
class Defect:
    id: str
    status_key: str
    status_label: str
    found_date: dt.date | None
    stage: str
    place: str
    description: str
    norm: str
    photo_before: Photo | None
    photo_after: Photo | None
    # Номер выезда, в отчёте которого дефект зафиксирован. Клиент видит
    # «зафиксирован в отчёте № 2 от 11.12.2026» и может открыть сам отчёт.
    visit: int | None = None
    # Внутренняя заметка: дефект есть в данных, но клиенту не показывается.
    hidden: bool = False
    history: list[DefectEvent] = field(default_factory=list)
    line: int | None = None

    @property
    def is_open(self) -> bool:
        return self.status_key in DEFECT_OPEN

    @property
    def chain_index(self) -> int:
        return DEFECT_CHAIN.index(self.status_key)


@dataclass
class Document:
    title: str
    type_key: str
    type_label: str
    date: dt.date | None
    file: str | None
    exists: bool = False
    size: str = ""
    # Путь, как его записал оператор, — сохраняется и когда файла нет.
    # Нужен там же, где Photo.rel: чтобы найти файлы без ссылки в data.yaml.
    rel: str | None = None


@dataclass
class ActivityItem:
    date: dt.date
    text: str
    kind: str = "note"       # note | visit | defect | stage


@dataclass
class ObjectData:
    title: str
    client: str
    address: str
    status_key: str
    status_label: str
    token: str
    engineer: str
    phone: str
    phone_href: str
    company: str
    stages: list[Stage]
    visits: list[Visit]
    defects: list[Defect]
    documents: list[Document]
    activity: list[ActivityItem]
    generated_at: dt.datetime
    messengers: list[Messenger] = field(default_factory=list)
    # Пароль на весь кабинет. Как и PIN документов, в разметку он не
    # попадает: страница хранит только соль для проверки в браузере.
    password: str | None = None
    theme: str = ""
    warnings: list[str] = field(default_factory=list)

    # ----- вычисляемые показатели -------------------------------------
    @property
    def counted_stages(self) -> list[Stage]:
        """Этапы, которые учитываются в прогрессе.

        «Не применимо» из расчёта выпадает: у объекта нет геологии или
        проекта, и удерживать из-за этого шкалу готовности нельзя.
        """
        return [s for s in self.stages if s.status_key != "na"]

    @property
    def current_stage(self) -> Stage | None:
        """Этап, который идёт прямо сейчас: последний «в работе»/«приёмка»,
        иначе последний принятый."""
        active = [s for s in self.stages if s.status_key in ("work", "check")]
        if active:
            return active[-1]
        done = [s for s in self.stages if s.status_key == "done"]
        return done[-1] if done else (self.stages[0] if self.stages else None)

    @property
    def progress_percent(self) -> int:
        counted = self.counted_stages
        if not counted:
            return 0
        weights = {"none": 0.0, "work": 0.5, "check": 0.85, "done": 1.0}
        total = sum(weights.get(s.status_key, 0.0) for s in counted)
        return max(0, min(100, round(total / len(counted) * 100)))

    @property
    def visible_visits(self) -> list[Visit]:
        """Выезды, которые показываются клиенту."""
        return [v for v in self.visits if not v.hidden]

    @property
    def visible_defects(self) -> list[Defect]:
        """Дефекты, которые показываются клиенту.

        Внутренние заметки инженера остаются в данных: их видит оператор
        в YAML, но клиенту они не нужны — по фото и формулировкам могут
        возникнуть лишние вопросы.
        """
        return [d for d in self.defects if not d.hidden]

    @property
    def open_defects(self) -> list[Defect]:
        return [d for d in self.visible_defects if d.is_open]

    @property
    def closed_defects(self) -> list[Defect]:
        return [d for d in self.visible_defects if not d.is_open]

    @property
    def next_visit(self) -> Visit | None:
        today = dt.date.today()
        future = sorted((v for v in self.visible_visits if v.date >= today),
                        key=lambda v: v.date)
        return future[0] if future else None

    @property
    def last_visit(self) -> Visit | None:
        past = [v for v in self.visible_visits if v.date <= dt.date.today()]
        return max(past, key=lambda v: v.date) if past else None

    @property
    def done_visits(self) -> list[Visit]:
        """Выезды, по которым уже есть отчёт (дата не в будущем)."""
        return [v for v in self.visible_visits if v.date <= dt.date.today()]

    def referenced_assets(self) -> set[str]:
        """Пути внутри assets/, упомянутые в data.yaml.

        Нужны, чтобы найти обратную ошибку: файл лежит в рабочей папке,
        а в данных на него никто не ссылается — тогда фото молча не
        попадает на страницу и оператор не понимает, почему.
        Берём и несуществующие пути тоже: важно, что оператор их написал.
        """
        refs: set[str] = set()
        photos: list[Photo | None] = []
        for v in self.visits:
            photos.extend(v.photos)
        for d in self.defects:
            photos.extend((d.photo_before, d.photo_after))
        for p in photos:
            if p is not None and p.rel:
                refs.add(p.rel)
        for doc in self.documents:
            if doc.rel:
                refs.add(doc.rel)
        return refs


# --------------------------------------------------------------------------
# Хелперы валидации
# --------------------------------------------------------------------------

def _need(mapping: dict, key: str, line: int | None, path: str,
          issues: list[Issue]) -> Any:
    value = mapping.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        issues.append(Issue(line, f"не заполнено обязательное поле «{path}»"))
        return None
    return value


def _text(mapping: dict, key: str, line: int | None, path: str,
          issues: list[Issue], required: bool = True) -> str:
    if required:
        value = _need(mapping, key, line, path, issues)
    else:
        value = mapping.get(key)
    return str(value).strip() if value is not None else ""


def _flag(mapping: dict, key: str) -> bool:
    """Логическое поле YAML: hidden: true / да / 1.

    YAML понимает true, yes и on, но оператор может написать и «да» —
    ошибиться в таком поле не должно быть наказуемо.
    """
    value = mapping.get(key)
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in ("true", "yes", "on", "1", "да")


def _resolve_asset(assets_dir, filename: str | None) -> tuple[str | None, bool]:
    """Возвращает (относительный URL, найден ли файл на диске)."""
    if not filename:
        return None, False
    import os
    clean = str(filename).replace("\\", "/").strip().lstrip("/")
    if not clean:
        return None, False
    path = os.path.join(assets_dir, *clean.split("/"))
    return clean, os.path.isfile(path)


def _parse_photo(ph, assets_dir, base: tuple, prefix: str,
                 issues: list[Issue]) -> Photo | None:
    """Одна фотография: строка с именем файла или словарь «файл + подпись».

        photos:
          - photos/armirovanie.jpg            # подпись необязательна
          - file: photos/plita.jpg
            caption: "Плита, армирование"

    Подпись остаётся пустой, если оператор её не написал: осмысленный
    текст для такого снимка подставляет view.py — он один знает, в каком
    блоке фотография стоит (выезд, дефект, альбом).

    Отсутствие файла — не ошибка: на странице появится плейсхолдер
    «место для фото», и сборка не сломается.
    """
    if isinstance(ph, str):
        ph = {"file": ph}
    if not isinstance(ph, dict):
        issues.append(Issue(None, f"{prefix}: ожидается файл и подпись"))
        return None
    fname = _text(ph, "file", None, f"{prefix}.file", issues)
    caption = _text(ph, "caption", None, f"{prefix}.caption",
                    issues, required=False)
    rel, exists = _resolve_asset(assets_dir, fname)
    return Photo(src=rel if exists else None, caption=caption or "",
                 exists=exists, rel=rel)


def _parse_photos(photos_raw, assets_dir, base: tuple, prefix: str,
                  issues: list[Issue]) -> list[Photo]:
    """Разбирает список фотографий одного блока."""
    photos: list[Photo] = []
    if not isinstance(photos_raw, list):
        issues.append(Issue(
            None, f"{prefix}: «photos» должен быть списком",
            "каждая фотография — строка с именем файла или {file: …, caption: …}"))
        return photos

    for j, ph in enumerate(photos_raw):
        photo = _parse_photo(ph, assets_dir, base + ("photos", str(j)),
                             f"{prefix}.photos[{j + 1}]", issues)
        if photo is not None:
            photos.append(photo)
    return photos


# --------------------------------------------------------------------------
# Основная загрузка
# --------------------------------------------------------------------------

def load_object(data_path, assets_dir, source_label: str | None = None,
                today: dt.date | None = None) -> ObjectData:
    import os

    source = source_label or os.path.basename(str(data_path))
    issues: list[Issue] = []

    if yaml is None:
        raise SystemExit(
            "\nНе найден модуль PyYAML.\n"
            "Установите зависимости:  pip install -r requirements.txt\n"
        )

    try:
        with open(data_path, "r", encoding="utf-8-sig") as f:
            raw_text = f.read()
    except FileNotFoundError:
        raise SystemExit(
            f"\nФайл данных не найден: {data_path}\n"
            "Проверьте путь к папке объекта.\n")
    except OSError as exc:
        raise SystemExit(f"\nНе удалось прочитать {data_path}: {exc}\n")

    # --- YAML-синтаксис ---------------------------------------------------
    try:
        root = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        line = None
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            line = mark.line + 1
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        raise DataError(source, [Issue(
            line, f"синтаксическая ошибка YAML: {problem}",
            "частая причина — двоеточие или кавычки внутри текста без кавычек "
            "вокруг всего значения")])

    if root is None:
        raise DataError(source, [Issue(None, "файл пустой")])
    if not isinstance(root, dict):
        raise DataError(source, [Issue(
            None, "верхний уровень файла должен быть словарём с ключами "
                  "object, stages, visits, defects, documents")])
    if yaml is not None:
        _RootLoader = type(root)
    line_of = _make_line_index(raw_text)

    def ln(*path: str) -> int | None:
        return line_of.get(path)

    # --- object -----------------------------------------------------------
    obj = root.get("object")
    if not isinstance(obj, dict):
        raise DataError(source, [Issue(
            None, "нет обязательного блока «object»",
            "это шапка объекта: title, client, status, token, contacts")])

    title = _text(obj, "title", ln("object", "title"), "object.title", issues)
    client = _text(obj, "client", ln("object", "client"), "object.client", issues)
    address = _text(obj, "address", ln("object", "address"),
                    "object.address", issues, required=False)

    status_raw = _text(obj, "status", ln("object", "status"),
                       "object.status", issues)
    status_key = ""
    if status_raw:
        key = status_raw.strip().lower()
        if key not in OBJECT_STATUSES:
            issues.append(Issue(
                ln("object", "status"),
                f"статус объекта «{status_raw}» не поддерживается",
                "допустимо: " + " | ".join(OBJECT_STATUSES.values())))
        else:
            status_key = key

    token = _text(obj, "token", ln("object", "token"), "object.token", issues)
    if token and not TOKEN_RE.match(token):
        issues.append(Issue(
            ln("object", "token"),
            f"токен «{token}» не годится для публичной ссылки",
            "нужно не менее 32 символов: только латиница и цифры, "
            "без пробелов, дефисов и кириллицы. "
            "Сгенерировать новый: python generate.py --new-token"))

    contacts = obj.get("contacts") or {}
    if not isinstance(contacts, dict):
        issues.append(Issue(ln("object", "contacts"),
                            "блок «contacts» должен быть словарём"))
        contacts = {}
    engineer = _text(contacts, "engineer", ln("object", "contacts", "engineer"),
                     "object.contacts.engineer", issues, required=False)
    phone = _text(contacts, "phone", ln("object", "contacts", "phone"),
                  "object.contacts.phone", issues, required=False)
    company = _text(contacts, "company", ln("object", "contacts", "company"),
                    "object.contacts.company", issues, required=False)

    # Мессенджеры: список кнопок связи. Раньше здесь было одно поле chat,
    # и добавить второй мессенджер (например MAX рядом с Telegram) было
    # нельзя — теперь кнопок сколько угодно.
    messengers: list[Messenger] = []
    msgs_raw = contacts.get("messengers")
    if msgs_raw is None:
        # Старый формат: chat + chat_label. Поддерживаем его, чтобы уже
        # заведённые объекты не пришлось переписывать.
        legacy_chat = _text(contacts, "chat", ln("object", "contacts", "chat"),
                            "object.contacts.chat", issues, required=False)
        if legacy_chat:
            legacy_label = _text(contacts, "chat_label",
                                 ln("object", "contacts", "chat_label"),
                                 "object.contacts.chat_label",
                                 issues, required=False)
            messengers.append(Messenger(
                name="Чат", label=legacy_label or "Написать инженеру",
                url=legacy_chat, line=ln("object", "contacts", "chat")))
    elif not isinstance(msgs_raw, list):
        issues.append(Issue(ln("object", "contacts", "messengers"),
                            "блок «messengers» должен быть списком кнопок"))
    else:
        for i, item in enumerate(msgs_raw):
            base = ("object", "contacts", "messengers", str(i))
            prefix = f"object.contacts.messengers[{i + 1}]"
            if not isinstance(item, dict):
                issues.append(Issue(ln(*base),
                                    f"{prefix}: ожидается словарь "
                                    "{name: …, label: …, url: …}"))
                continue
            m_name = _text(item, "name", ln(*base, "name"),
                           f"{prefix}.name", issues)
            m_label = _text(item, "label", ln(*base, "label"),
                            f"{prefix}.label", issues, required=False)
            m_url = _text(item, "url", ln(*base, "url"), f"{prefix}.url", issues)
            if m_url and not re.match(r"^(https?://|tg://|mailto:|tel:)", m_url):
                issues.append(Issue(
                    ln(*base, "url"),
                    f"{prefix}: ссылка «{m_url}» не похожа на адрес чата",
                    "нужна полная ссылка, например https://t.me/имя"))
            if m_name and m_url:
                messengers.append(Messenger(
                    name=m_name, label=m_label or f"Написать в {m_name}",
                    url=m_url, line=ln(*base)))

    phone_href = ""
    if phone:
        digits = re.sub(r"[^\d+]", "", phone)
        if len(re.sub(r"\D", "", digits)) < 10:
            issues.append(Issue(
                ln("object", "contacts", "phone"),
                f"телефон «{phone}» похож на неполный",
                "нужен номер с кодом города или оператора"))
        phone_href = "tel:" + digits

    # Пароль на весь кабинет. В разметку он не попадает: страница хранит
    # только соль и число итераций, а сам пароль проверяется в браузере
    # (см. app.js). Пустое поле = кабинет открыт по ссылке.
    password = _text(obj, "password", ln("object", "password"),
                     "object.password", issues, required=False)
    if password and len(password) < 4:
        issues.append(Issue(
            ln("object", "password"),
            "пароль слишком короткий",
            "нужно не менее 4 символов; либо уберите поле password, "
            "если кабинет должен открываться по ссылке без пароля"))

    # --- stages -----------------------------------------------------------
    stages: list[Stage] = []
    stages_raw = root.get("stages") or []
    if not isinstance(stages_raw, list):
        issues.append(Issue(ln("stages"), "блок «stages» должен быть списком"))
        stages_raw = []
    if not stages_raw:
        issues.append(Issue(
            ln("stages"), "нет ни одного этапа стройки",
            "добавьте хотя бы один этап: name, status, planned"))

    for i, item in enumerate(stages_raw):
        base = ("stages", str(i))
        prefix = f"stages[{i + 1}]"
        if not isinstance(item, dict):
            issues.append(Issue(ln(*base), f"{prefix}: этап должен быть словарём"))
            continue
        name = _text(item, "name", ln(*base, "name"), f"{prefix}.name", issues)
        st_raw = _text(item, "status", ln(*base, "status"),
                       f"{prefix}.status", issues)
        st_key = ""
        if st_raw:
            k = st_raw.strip().lower()
            if k not in STAGE_STATUSES:
                issues.append(Issue(
                    ln(*base, "status"),
                    f"{prefix}: статус «{st_raw}» не поддерживается",
                    "допустимо: не начат | в работе | приёмка | принят | "
                    "не применимо"))
            else:
                st_key = STAGE_STATUSES[k]
        planned = parse_date(item.get("planned"), ln(*base, "planned"),
                             f"{prefix}.planned", issues, required=False)
        done = parse_date(item.get("done"), ln(*base, "done"),
                          f"{prefix}.done", issues, required=False)
        comment = _text(item, "comment", ln(*base, "comment"),
                        f"{prefix}.comment", issues, required=False)
        detail = _text(item, "detail", ln(*base, "detail"),
                       f"{prefix}.detail", issues, required=False)

        checks: list[str] = []
        checks_raw = item.get("checks")
        if checks_raw:
            if not isinstance(checks_raw, list):
                issues.append(Issue(
                    ln(*base, "checks"),
                    f"{prefix}: «checks» должен быть списком пунктов"))
            else:
                for j, chk in enumerate(checks_raw):
                    text = str(chk).strip() if chk is not None else ""
                    if text:
                        checks.append(text)

        # У «не применимо» дат быть не должно: этап не выполнялся, и
        # «план 12.02.2026» рядом с ним только путал бы клиента.
        if st_key == "na" and (planned or done):
            issues.append(Issue(
                ln(*base, "status"),
                f"{prefix}: этап помечен «не применимо», но у него указаны даты",
                "уберите planned и done — этап к объекту не относится"))
        if st_key == "done" and done is None:
            issues.append(Issue(
                ln(*base, "done"),
                f"{prefix}: этап «{name or i + 1}» отмечен принятым, "
                "но фактическая дата не указана",
                "заполните поле done — это дата приёмки"))
        stages.append(Stage(
            name=name or f"Этап {i + 1}",
            status_key=st_key or "none",
            status_label=STAGE_STATUS_LABEL.get(st_key, "Не начат"),
            planned=planned, done=done, comment=comment,
            detail=detail, checks=checks, line=ln(*base)))

    # --- visits -----------------------------------------------------------
    visits: list[Visit] = []
    visits_raw = root.get("visits") or []
    if not isinstance(visits_raw, list):
        issues.append(Issue(ln("visits"), "блок «visits» должен быть списком"))
        visits_raw = []

    seen_visit_nums: dict[int, int] = {}
    for i, item in enumerate(visits_raw):
        base = ("visits", str(i))
        prefix = f"visits[{i + 1}]"
        if not isinstance(item, dict):
            issues.append(Issue(ln(*base), f"{prefix}: выезд должен быть словарём"))
            continue
        num_raw = item.get("num")
        num = None
        if num_raw is None or str(num_raw).strip() == "":
            issues.append(Issue(ln(*base, "num"),
                                f"{prefix}: не указан номер выезда"))
        else:
            try:
                num = int(num_raw)
            except (TypeError, ValueError):
                issues.append(Issue(
                    ln(*base, "num"),
                    f"{prefix}: номер выезда «{num_raw}» — не число",
                    "укажите целое число, например 14"))
        if num is not None:
            if num in seen_visit_nums:
                issues.append(Issue(
                    ln(*base, "num"),
                    f"{prefix}: номер выезда {num} уже занят выездом "
                    f"visits[{seen_visit_nums[num] + 1}]",
                    "номера выездов должны быть уникальны"))
            else:
                seen_visit_nums[num] = i

        date = parse_date(item.get("date"), ln(*base, "date"),
                          f"{prefix}.date", issues)
        stage_name = _text(item, "stage", ln(*base, "stage"),
                           f"{prefix}.stage", issues, required=False)
        summary = _text(item, "summary", ln(*base, "summary"),
                        f"{prefix}.summary", issues, required=False)
        report = item.get("report")
        report_text = "" if report is None else str(report).strip()
        hidden = _flag(item, "hidden")

        photos = _parse_photos(item.get("photos") or [], assets_dir, base,
                               prefix, issues)

        if date is None:
            continue
        visits.append(Visit(num=num or 0, date=date, stage=stage_name,
                            summary=summary, photos=photos,
                            report=report_text, hidden=hidden,
                            line=ln(*base)))

    # --- defects ----------------------------------------------------------
    defects: list[Defect] = []
    defects_raw = root.get("defects") or []
    if not isinstance(defects_raw, list):
        issues.append(Issue(ln("defects"), "блок «defects» должен быть списком"))
        defects_raw = []

    seen_ids: dict[str, int] = {}
    for i, item in enumerate(defects_raw):
        base = ("defects", str(i))
        prefix = f"defects[{i + 1}]"
        if not isinstance(item, dict):
            issues.append(Issue(ln(*base), f"{prefix}: дефект должен быть словарём"))
            continue
        did = _text(item, "id", ln(*base, "id"), f"{prefix}.id", issues)
        if did:
            if not DEFECT_ID_RE.match(did):
                issues.append(Issue(
                    ln(*base, "id"),
                    f"{prefix}: номер дефекта «{did}» записан не по формату",
                    "нужен вид D-01, D-07, D-102 — буква D, дефис, 2–3 цифры"))
            up = did.upper()
            if up in seen_ids:
                issues.append(Issue(
                    ln(*base, "id"),
                    f"{prefix}: номер {did} уже используется в "
                    f"defects[{seen_ids[up] + 1}]",
                    "каждый дефект должен иметь свой номер"))
            else:
                seen_ids[up] = i

        st_raw = _text(item, "status", ln(*base, "status"),
                       f"{prefix}.status", issues)
        st_key = ""
        if st_raw:
            k = st_raw.strip().lower()
            if k not in DEFECT_CHAIN:
                issues.append(Issue(
                    ln(*base, "status"),
                    f"{prefix}: статус дефекта «{st_raw}» не из цепочки",
                    "допустимо: " + " → ".join(DEFECT_STATUS_LABEL.values())))
            else:
                st_key = k

        found_date = parse_date(item.get("found_date"), ln(*base, "found_date"),
                                f"{prefix}.found_date", issues)
        place = _text(item, "place", ln(*base, "place"),
                      f"{prefix}.place", issues)
        description = _text(item, "description", ln(*base, "description"),
                            f"{prefix}.description", issues)
        norm = _text(item, "norm", ln(*base, "norm"),
                     f"{prefix}.norm", issues, required=False)
        stage_name = _text(item, "stage", ln(*base, "stage"),
                           f"{prefix}.stage", issues, required=False)
        # В отчёте какого выезда зафиксирован дефект. Клиент видит номер
        # отчёта и дату — по ним он находит сам выезд в разделе отчётов.
        visit_raw = item.get("visit")
        visit_num = None
        if visit_raw is not None and str(visit_raw).strip() != "":
            try:
                visit_num = int(visit_raw)
            except (TypeError, ValueError):
                issues.append(Issue(
                    ln(*base, "visit"),
                    f"{prefix}: «visit» = «{visit_raw}» — не номер выезда",
                    "укажите номер выезда целым числом, например 14"))
        hidden = _flag(item, "hidden")

        # У дефекта ровно два слота, и подпись к каждому тоже настраивается:
        # photo_before: "photos/d09.jpg"
        # photo_before:
        #   file: "photos/d09.jpg"
        #   caption: "Отклонение стены от вертикали"
        raw_before = item.get("photo_before")
        raw_after = item.get("photo_after")
        photo_before = _parse_photo(raw_before, assets_dir, base,
                                    f"{prefix}.photo_before", issues) \
            if raw_before else None
        photo_after = _parse_photo(raw_after, assets_dir, base,
                                   f"{prefix}.photo_after", issues) \
            if raw_after else None

        history: list[DefectEvent] = []
        hist_raw = item.get("history") or []
        if not isinstance(hist_raw, list):
            issues.append(Issue(ln(*base, "history"),
                                f"{prefix}: «history» должен быть списком"))
            hist_raw = []
        prev_date = None
        for j, ev in enumerate(hist_raw):
            ebase = base + ("history", str(j))
            if not isinstance(ev, dict):
                issues.append(Issue(ln(*ebase),
                                    f"{prefix}.history[{j + 1}]: ожидается "
                                    "{date: …, status: …}"))
                continue
            ev_date = parse_date(ev.get("date"), ln(*ebase, "date"),
                                 f"{prefix}.history[{j + 1}].date", issues)
            ev_status = _text(ev, "status", ln(*ebase, "status"),
                              f"{prefix}.history[{j + 1}].status", issues)
            ev_key = ""
            if ev_status:
                k = ev_status.strip().lower()
                label_map = {v.lower(): kk for kk, v in DEFECT_STATUS_LABEL.items()}
                if k in DEFECT_CHAIN:
                    ev_key = k
                elif k in label_map:
                    ev_key = label_map[k]
                else:
                    issues.append(Issue(
                        ln(*ebase, "status"),
                        f"{prefix}.history[{j + 1}]: статус «{ev_status}» "
                        "не из цепочки",
                        "допустимо: Найдено | Передано бригаде | Устранено | "
                        "Принято"))
            if ev_date:
                if prev_date and ev_date < prev_date:
                    issues.append(Issue(
                        ln(*ebase, "date"),
                        f"{prefix}.history[{j + 1}]: дата раньше предыдущего "
                        "события",
                        "журнал статусов заполняется по возрастанию даты"))
                prev_date = ev_date
                history.append(DefectEvent(
                    date=ev_date,
                    status_label=DEFECT_STATUS_LABEL.get(ev_key, ev_status),
                    status_key=ev_key))

        # Синхронизация: если история пуста, но дефект не «найдено» —
        # подставляем дату обнаружения, чтобы цепочка выглядела связно.
        if not history and found_date and st_key:
            history.append(DefectEvent(
                date=found_date,
                status_label=DEFECT_STATUS_LABEL["найдено"],
                status_key="найдено"))

        # Дедлайна устранения на странице нет: клиенту он ничего не даёт,
        # а инженеру сроки ставит договор. Даты в карточке называются
        # по-человечески — «обнаружен», «устранён», «принят инженером».

        defects.append(Defect(
            id=did or f"D-{i + 1:02d}",
            status_key=st_key or "найдено",
            status_label=DEFECT_STATUS_LABEL.get(st_key, st_raw or "Найдено"),
            found_date=found_date,
            stage=stage_name,
            place=place,
            description=description,
            norm=norm,
            visit=visit_num,
            hidden=hidden,
            photo_before=photo_before,
            photo_after=photo_after,
            history=history,
            line=ln(*base)))

    # --- documents --------------------------------------------------------
    documents: list[Document] = []
    docs_raw = root.get("documents") or []
    if not isinstance(docs_raw, list):
        issues.append(Issue(ln("documents"),
                            "блок «documents» должен быть списком"))
        docs_raw = []
    for i, item in enumerate(docs_raw):
        base = ("documents", str(i))
        prefix = f"documents[{i + 1}]"
        if not isinstance(item, dict):
            issues.append(Issue(ln(*base),
                                f"{prefix}: документ должен быть словарём"))
            continue
        doc_title = _text(item, "title", ln(*base, "title"),
                          f"{prefix}.title", issues)
        type_raw = _text(item, "type", ln(*base, "type"),
                         f"{prefix}.type", issues, required=False)
        type_key = "прочее"
        if type_raw:
            k = type_raw.strip().lower()
            if k in DOC_TYPES:
                type_key = k
            else:
                issued = ", ".join(DOC_TYPES.values())
                issues.append(Issue(
                    ln(*base, "type"),
                    f"{prefix}: тип документа «{type_raw}» не поддерживается",
                    "допустимо: " + issued))
        date = parse_date(item.get("date"), ln(*base, "date"),
                          f"{prefix}.date", issues, required=False)
        fname = _text(item, "file", ln(*base, "file"),
                      f"{prefix}.file", issues, required=False)
        rel, exists = _resolve_asset(assets_dir, fname)
        size = ""
        if exists:
            import os
            n = os.path.getsize(os.path.join(assets_dir, *rel.split("/")))
            size = (f"{n / 1024 / 1024:.1f} МБ" if n >= 1024 * 1024
                    else f"{max(1, round(n / 1024))} КБ")
        documents.append(Document(
            title=doc_title, type_key=type_key,
            type_label=DOC_TYPES.get(type_key, "Документ"),
            date=date, file=rel if exists else None,
            exists=exists, size=size, rel=rel))

    # --- activity (опционально) ------------------------------------------
    activity: list[ActivityItem] = []
    act_raw = root.get("activity")
    if act_raw:
        if not isinstance(act_raw, list):
            issues.append(Issue(ln("activity"),
                                "блок «activity» должен быть списком"))
        else:
            for i, item in enumerate(act_raw):
                base = ("activity", str(i))
                if not isinstance(item, dict):
                    issues.append(Issue(ln(*base),
                                        f"activity[{i + 1}]: ожидается "
                                        "{date: …, text: …}"))
                    continue
                date = parse_date(item.get("date"), ln(*base, "date"),
                                  f"activity[{i + 1}].date", issues)
                text = _text(item, "text", ln(*base, "text"),
                             f"activity[{i + 1}].text", issues)
                if date:
                    activity.append(ActivityItem(date=date, text=text,
                                                 kind="note"))

    # --- итог -------------------------------------------------------------
    if issues:
        raise DataError(source, issues)

    data = ObjectData(
        title=title,
        client=client,
        address=address,
        status_key=status_key,
        status_label=OBJECT_STATUSES.get(status_key, status_raw),
        token=token,
        engineer=engineer,
        phone=phone,
        phone_href=phone_href,
        company=company,
        stages=stages,
        visits=sorted(visits, key=lambda v: v.date, reverse=True),
        defects=defects,
        documents=documents,
        activity=activity,
        generated_at=dt.datetime.now(),
        messengers=messengers,
        password=password or None,
    )
    return data


# --------------------------------------------------------------------------
# Индекс строк: путь ключа -> номер строки в файле
# --------------------------------------------------------------------------

def _make_line_index(raw_text: str) -> dict[tuple, int]:
    """Грубой эвристикой сопоставляет YAML-путь и номер строки.

    pyyaml не отдаёт номера строк для обычных словарей, поэтому мы
    разбираем файл построчно: отслеживаем отступ и стек ключей.
    Этого достаточно, чтобы указать оператору на нужную строку.
    """
    index: dict[tuple, int] = {}
    stack: list[tuple[int, str]] = []   # (индекс, ключ)
    counters: dict[tuple, int] = {}
    for lineno, raw in enumerate(raw_text.splitlines(), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        stripped = raw.lstrip(" ")
        indent = len(raw) - len(stripped)
        is_list = stripped.startswith("- ")
        if is_list:
            stripped = stripped[2:].lstrip(" ")
            indent += 2
        m = re.match(r"^([A-Za-zА-Яа-я0-9_\-]+)\s*:", stripped)
        if not m:
            continue
        key = m.group(1)

        while stack and stack[-1][0] >= indent:
            stack.pop()

        if is_list:
            parent = tuple(k for _, k in stack)
            idx = counters.get(parent, 0)
            path = parent + (str(idx),)
            counters[parent] = idx + 1
            index.setdefault(path, lineno)
            stack.append((indent, str(idx)))
            # ключ внутри элемента списка
            index.setdefault(path + (key,), lineno)
        else:
            path = tuple(k for _, k in stack) + (key,)
            index.setdefault(path, lineno)
            stack.append((indent, key))
    return index
