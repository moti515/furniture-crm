"""Чиста логіка форми замовлення, без streamlit/gspread.

Тут живе єдиний канонічний набір значень статусів, який пише застосунок.
Формула «Поточного статусу» в Google-таблиці (apps_script/stukture.gs)
розуміє саме ці значення; випадаючих списків статусів у таблиці немає,
статус змінюється тільки через застосунок.
"""

# Статуси етапів конвеєра (значення, які застосунок пише в таблицю).
STAGE_STATUS_OPTIONS = {
    "Заміри статус": ["не розпочато", "в роботі", "перевіряються", "готово"],
    "Дизайн статус": ["не розпочато", "в роботі", "перевіряються", "на погодженні", "готово"],
    "Конструктив статус": ["не розпочато", "в роботі", "перевіряються", "готово"],
    "Виробництво статус": ["не розпочато", "в роботі", "перевіряються", "готово"],
    "Доставка статус": ["не розпочато", "відвантажено", "розвантаження", "готово"],
    "Монтаж статус": ["не розпочато", "в роботі", "перевіряються", "готово"],
}

KP_STATUS_OPTIONS = ["не розпочато", "в роботі", "виставлено", "не погоджено", "погоджено"]
REPORT_STATUS_OPTIONS = ["не розпочато", "в роботі", "перевіряється", "готово"]

# Які етапи відкриває кожен тип замовлення.
TYPE_TO_STAGES = {
    "Заміри": ["Заміри"],
    "Розробка дизайну": ["Дизайн"],
    "Розробка конструктиву": ["Конструктив"],
    "Виготовлення": ["Виробництво", "Доставка"],
    "Монтаж": ["Монтаж", "Доставка"],
    "Поставка готових виробів і фурнітури": ["Доставка"],
    "Сервіс і Ремонт": ["Монтаж"],
}

ALL_STAGES = ["Заміри", "Дизайн", "Конструктив", "Виробництво", "Доставка", "Монтаж"]

FINANCE_FIELDS = [
    "Прорахунок вартості (комент)",
    "Поточні витрати (комент)",
    "Отримані кошти (комент)",
]

# Поля, які не пишемо в журнал змін: службові й обчислювані.
HISTORY_EXCLUDED_FIELDS = {
    "ID Замовлення",
    "Час створення",
    "Час останнього редагування",
    "Поточний статус",
    "Історія змін замовлення",
}


def active_stages(active_types) -> set:
    """Етапи, відкриті обраними типами замовлення."""
    stages = set()
    for order_type in active_types or []:
        stages.update(TYPE_TO_STAGES.get(order_type, []))
    return stages


def cleared_stage_statuses(active_types) -> dict:
    """Статуси етапів, які треба очистити: тип знято — статус порожній.

    Коментарі етапів свідомо не чіпаємо, вони зберігаються.
    """
    active = active_stages(active_types)
    return {
        f"{stage} статус": ""
        for stage in ALL_STAGES
        if stage not in active
    }


def parse_id_list(value) -> list:
    """Список ID з комірки таблиці: 'CONT-001, CONT-002' -> ['CONT-001', ...]."""
    if not value:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


def format_id_list(ids) -> str:
    return ", ".join(str(i).strip() for i in ids or [] if str(i).strip())


def archive_value(is_archived: bool) -> str:
    return "Так" if is_archived else "Ні"


def is_archived(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("так", "true", "1", "yes", "архів", "в архіві")


def is_other_location(country, city, object_name) -> bool:
    return any(
        str(v or "").strip().lower() == "інше"
        for v in (country, city, object_name)
    )


def order_folder_name(order_id: str, order_name: str) -> str:
    """Назва папки замовлення на Drive: ID захищає від злиття однойменних."""
    name = str(order_name or "").strip()
    return f"{order_id} — {name}" if name else str(order_id)


def drive_folder_url(folder_id: str) -> str:
    """Посилання на папку будуємо з ID; у таблиці зберігається тільки ID."""
    folder_id = str(folder_id or "").strip()
    if not folder_id or "://" in folder_id:
        # Старі значення-посилання не підтримуємо: їх чистять вручну.
        return ""
    return f"https://drive.google.com/drive/folders/{folder_id}"


def valid_folder_id(value) -> str:
    """ID папки з комірки або '' — посилання замість ID вважаємо відсутнім."""
    text = str(value or "").strip()
    if not text or "://" in text or "/" in text:
        return ""
    return text


def _short(value, limit=120) -> str:
    text = str(value or "").strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def history_entry(old: dict, new: dict, author: str, when: str) -> str:
    """Рядок журналу змін: хто, коли і що змінив. '' якщо змін немає."""
    changes = []
    for field in sorted(set(old) | set(new)):
        if field in HISTORY_EXCLUDED_FIELDS:
            continue
        old_val = str(old.get(field, "") or "").strip()
        new_val = str(new.get(field, "") or "").strip()
        if old_val != new_val:
            changes.append(f"{field}: «{_short(old_val) or '—'}» → «{_short(new_val) or '—'}»")
    if not changes:
        return ""
    who = str(author or "").strip() or "невідомий користувач"
    return f"{when} · {who} · " + "; ".join(changes)


def append_history(existing: str, entry: str) -> str:
    existing = str(existing or "").strip()
    if not entry:
        return existing
    return f"{existing}\n{entry}" if existing else entry


# --- Дашборд «Актуальні замовлення»: прогресивне сортування і тон рядка ---
# «Поточний статус» з формули таблиці: «Нове замовлення», «Архівне замовлення»
# або до двох етапів виду «Етап — статус, Етап — статус».
PIPELINE_ORDER = [
    "Заміри", "Дизайн", "Конструктив", "КП / специфікація",
    "Виробництво", "Доставка", "Монтаж", "Звіт / відгук",
]

STATUS_PROGRESS = [
    "не розпочато", "в роботі", "перевіряються", "перевіряється",
    "на погодженні", "виставлено", "відвантажено", "розвантаження",
    "не погоджено", "погоджено", "готово",
]

# Пастельний фон рядка за першим (найранішим) етапом поточного статусу.
STATUS_ROW_COLORS = {
    "Нове замовлення": "#D9EDE8",
    "Заміри": "#E1EDF7",
    "Дизайн": "#F0E4F5",
    "Конструктив": "#FBEEDB",
    "КП / специфікація": "#FBF3D5",
    "Виробництво": "#F9E1E8",
    "Доставка": "#E2F0E4",
    "Монтаж": "#DFF2F4",
    "Звіт / відгук": "#EAF3DC",
    "Архівне замовлення": "#ECECEC",
    "Архів": "#ECECEC",
    "КП/інформація": "#FBF3D5",
}


def _first_stage_part(current_status: str) -> tuple:
    """(етап, статус) першого сегмента поточного статусу."""
    text = str(current_status or "").strip()
    first = text.split(",")[0].strip()
    if " — " in first:
        stage, status = first.split(" — ", 1)
        return stage.strip(), status.strip()
    return first, ""


def status_sort_key(current_status: str) -> tuple:
    """Нові зверху, далі за конвеєром етапів, архівні в самому низу."""
    text = str(current_status or "").strip()
    if text == "Нове замовлення" or not text:
        return (0, 0, 0)
    if text in ("Архівне замовлення", "Архів"):
        return (2, 0, 0)
    stage, status = _first_stage_part(text)
    if stage == "КП/інформація":
        stage = "КП / специфікація"
    stage_idx = PIPELINE_ORDER.index(stage) if stage in PIPELINE_ORDER else len(PIPELINE_ORDER)
    status_idx = STATUS_PROGRESS.index(status) if status in STATUS_PROGRESS else len(STATUS_PROGRESS)
    return (1, stage_idx, status_idx)


def status_row_color(current_status: str) -> str:
    text = str(current_status or "").strip()
    if text in STATUS_ROW_COLORS:
        return STATUS_ROW_COLORS[text]
    stage, _ = _first_stage_part(text)
    return STATUS_ROW_COLORS.get(stage, "#FFFFFF")


# --- Дати й дедлайни (Dates_Log) ---
# Тип події обирається тільки в застосунку, у таблиці лише зберігається.
EVENT_TYPE_OPTIONS = [
    "Заміри", "Дизайн / погодження", "КП / специфікація", "Виробництво",
    "Доставка", "Монтаж", "Оплата", "Зустріч / дзвінок", "Дедлайн", "Інше",
]

EVENT_TYPE_COLORS = {
    "Заміри": "#E1EDF7", "Дизайн / погодження": "#F0E4F5",
    "КП / специфікація": "#FBF3D5", "Виробництво": "#F9E1E8",
    "Доставка": "#E2F0E4", "Монтаж": "#DFF2F4", "Оплата": "#FBEEDB",
    "Зустріч / дзвінок": "#E8EAF6", "Дедлайн": "#F9DEDC", "Інше": "#ECECEC",
}

# Замовлення вважається завислим, якщо його не редагували стільки днів.
STUCK_AFTER_DAYS = 14


def parse_date_value(value):
    """Дата з комірки таблиці -> datetime або None. Терпить кілька форматів."""
    from datetime import datetime

    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                "%d.%m.%Y %H:%M", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def is_done_value(value) -> bool:
    return str(value or "").strip().lower() in ("так", "true", "1", "yes", "виконано")


def date_bucket(value, done=False, today=None) -> str:
    """overdue / today / next7 / later / done / unknown."""
    from datetime import date, timedelta

    if done:
        return "done"
    parsed = parse_date_value(value)
    if parsed is None:
        return "unknown"
    day = parsed.date()
    today = today or date.today()
    if day < today:
        return "overdue"
    if day == today:
        return "today"
    if day <= today + timedelta(days=7):
        return "next7"
    return "later"


def stuck_days(last_edited, today=None):
    """Скільки днів замовлення без змін; None, якщо дату не розпізнати."""
    from datetime import date

    parsed = parse_date_value(last_edited)
    if parsed is None:
        return None
    return ((today or date.today()) - parsed.date()).days
