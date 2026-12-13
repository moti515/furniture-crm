"""Єдина точка правди про назви колонок Google Sheets.

Таблиці й код історично розійшлися в написанні заголовків
(«Замовник/Представник» у таблиці проти «Замовник / Представник» у коді,
«Email» проти «Email(и)» тощо). Замість того щоб перейменовувати
колонки в живих таблицях, приводимо заголовки до канонічної форми на
межі читання/запису:

- читання: записи повертаються з канонічними ключами, якими користується код;
- запис: канонічні ключі payload'а мапляться назад на фактичні заголовки
  аркуша, тож таблицю чіпати не треба.

Модуль свідомо не залежить від streamlit/gspread, щоб його можна було
покрити звичайними unit-тестами.
"""

import re

# Фактичний заголовок у таблиці -> канонічна назва, яку очікує код.
HEADER_ALIASES = {
    # Master_Config і Contacts: канонічна назва поштової колонки — «Email(и)»
    # (так у формі контакту і в скрипті шаблона); у Master_Config заголовок «Email».
    "Email": "Email(и)",
    "Email користувача": "Email(и)",
    # Старі заголовки Contacts до узгодження зі скриптом шаблона:
    "Місто / Країна": "Адреса / Місто",
    "Нотатки": "Коментар",
    "ID бази": "ID бази даних",
    "ID папки Drive": "ID папки Google Drive",
    # Код історично пише цю назву без пробілів навколо слеша.
    "Суть / Зміст замовлення": "Суть/Зміст замовлення",
    # Слеш усередині дужок не нормалізується, але про всяк випадок:
    "Тип (Фіз. / Юр.)": "Тип (Фіз./Юр.)",
}

# Колонки, які обчислює формула аркуша, а не застосунок. «Поточний статус»
# (колонка M в Orders) розливається формулою з M2: запис у будь-яку її
# комірку — навіть порожнього рядка чи прочитаного значення назад —
# блокує розлив і ламає формулу. Такі колонки ніколи не пишемо.
FORMULA_COLUMNS = {"Поточний статус"}

_APOSTROPHES = ("’", "ʼ", "`", "´")
_PAREN_SUFFIX = re.compile(r"\s*\((статус|коментар)\)\s*$", re.IGNORECASE)
_SLASH = re.compile(r"\s*/\s*")
_SPACES = re.compile(r"\s+")


def canonical_header(header) -> str:
    """Приводить заголовок аркуша до канонічної форми, яку очікує код."""
    text = str(header or "").strip()
    for apostrophe in _APOSTROPHES:
        text = text.replace(apostrophe, "'")
    text = _SPACES.sub(" ", text)
    # «Заміри (статус)» -> «Заміри статус»
    text = _PAREN_SUFFIX.sub(lambda m: f" {m.group(1).lower()}", text)
    # «Замовник/Представник» -> «Замовник / Представник», але не чіпаємо
    # слеші всередині дужок («Тип (Фіз./Юр.)»).
    head, sep, tail = text.partition("(")
    text = _SLASH.sub(" / ", head) + sep + tail
    text = _SPACES.sub(" ", text).strip()
    return HEADER_ALIASES.get(text, text)


def records_from_values(values: list) -> list:
    """Будує записи зі значень аркуша (get_all_values), як get_all_records,
    але стійко до дублів заголовків: gspread на дублях падає і весь аркуш
    стає недоступним. Тут перша колонка з даним заголовком виграє, решта
    ігнорується при читанні (при записі їхні значення зберігаються)."""
    if not values:
        return []
    headers = [canonical_header(h) for h in values[0]]
    records = []
    for row in values[1:]:
        if not any(str(cell).strip() for cell in row):
            continue
        record = {}
        for idx, header in enumerate(headers):
            if not header or header in record:
                continue
            record[header] = row[idx] if idx < len(row) else ""
        records.append(record)
    return records


def map_payload_to_headers(payload: dict, headers: list) -> tuple:
    """Мапить канонічні ключі payload'а на фактичні заголовки аркуша.

    Повертає (mapped, dropped): mapped — словник «фактичний заголовок ->
    значення», dropped — канонічні поля, для яких в аркуші немає колонки
    (їх не можна мовчки губити, викликач має про це попередити)."""
    actual_by_canonical = {}
    for header in headers:
        canonical = canonical_header(header)
        if canonical and canonical not in actual_by_canonical:
            actual_by_canonical[canonical] = header

    mapped, dropped = {}, []
    for key, value in payload.items():
        if canonical_header(key) in FORMULA_COLUMNS:
            # Обчислювана колонка: мовчки ігноруємо, це не втрата даних.
            continue
        actual = actual_by_canonical.get(canonical_header(key))
        if actual is None:
            dropped.append(key)
        else:
            mapped[actual] = value
    return mapped, dropped


def build_row(headers: list, payload: dict, existing_row: list = None) -> tuple:
    """Збирає рядок для запису в аркуш.

    Починає з існуючих значень рядка (щоб не затирати колонки, яких форма
    не редагує, і дублі заголовків), поверх накладає payload.
    Повертає (row, dropped_fields)."""
    mapped, dropped = map_payload_to_headers(payload, headers)
    row = []
    applied = set()
    for idx, header in enumerate(headers):
        existing = ""
        if existing_row is not None and idx < len(existing_row):
            existing = existing_row[idx]
        if header in mapped and header not in applied:
            row.append(str(mapped[header]))
            applied.add(header)
        else:
            row.append(str(existing))
    return row, dropped


def _column_letter(index: int) -> str:
    """0 -> A, 12 -> M, 26 -> AA (як в A1-нотації Google Sheets)."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def write_ranges(headers: list, row: list, row_idx: int) -> list:
    """Діапазони для запису рядка в обхід формульних колонок.

    Повертає список (a1_range, [значення]) суцільних відрізків рядка,
    які можна писати, не торкаючись колонок із FORMULA_COLUMNS.
    Для Orders це A..L і N..AO замість одного A..AO через колонку M.
    """
    ranges = []
    start = None
    for idx, header in enumerate(headers):
        writable = canonical_header(header) not in FORMULA_COLUMNS
        if writable and start is None:
            start = idx
        if start is not None and (not writable or idx == len(headers) - 1):
            end = idx if writable and idx == len(headers) - 1 else idx - 1
            ranges.append(
                (
                    f"{_column_letter(start)}{row_idx}:{_column_letter(end)}{row_idx}",
                    [row[start : end + 1]],
                )
            )
            start = None
    return ranges
