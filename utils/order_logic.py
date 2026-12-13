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
