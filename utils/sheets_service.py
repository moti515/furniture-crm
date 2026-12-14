from datetime import datetime
import gspread
import streamlit as st

from utils.order_logic import append_history, history_entry
from utils.schema import build_row, canonical_header, records_from_values, write_ranges


def _write_order_row(worksheet, headers, row, row_idx):
    """Пише рядок замовлення в обхід колонки M «Поточний статус».

    Вона обчислюється формулою, що розливається з M1, тому один суцільний
    запис A..AO (або append_row) її б зламав. Пишемо відрізками A..L і N..AO.
    """
    worksheet.batch_update(
        [{"range": rng, "values": values} for rng, values in write_ranges(headers, row, row_idx)]
    )


@st.cache_resource
def get_gspread_client():
    """Ініціалізація та кешування клієнта Google Sheets через secrets."""
    creds_dict = dict(st.secrets["gcp_service_account"])
    return gspread.service_account_from_dict(creds_dict)


@st.cache_data(ttl=60)
def get_orders_data(spreadsheet_id: str, sheet_name: str = "Orders"):
    """Отримує всі рядки з вказаного аркуша у вигляді списку словників із кешуванням на 60 сек."""
    client = get_gspread_client()
    try:
        sh = client.open_by_key(spreadsheet_id)
        worksheet = sh.worksheet(sheet_name)
        # Не get_all_records(): він падає на дублях заголовків і робить
        # весь аркуш недоступним. records_from_values приводить заголовки
        # до канонічної форми й терпить дублі.
        return records_from_values(worksheet.get_all_values())
    except Exception as e:
        st.warning(f"⚠️ Помилка зчитування аркуша '{sheet_name}': {e}")
        return []


@st.cache_data(ttl=60)
def get_all_contacts_records(spreadsheet_id: str) -> list:
    """Зчитує всі записи з аркуша Contacts один раз і кешує на 60 секунд."""
    client = get_gspread_client()
    try:
        sh = client.open_by_key(spreadsheet_id)
        worksheet = sh.worksheet("Contacts")
        return records_from_values(worksheet.get_all_values())
    except Exception as e:
        st.error(f"Помилка завантаження контактів: {e}")
        return []


def generate_next_order_id(spreadsheet_id: str) -> str:
    """Генерує наступний унікальний ID замовлення у форматі ORD-YYYY-XXX."""
    client = get_gspread_client()
    current_year = datetime.now().strftime("%Y")
    prefix = f"ORD-{current_year}-"

    try:
        sh = client.open_by_key(spreadsheet_id)
        worksheet = sh.worksheet("Orders")
        col_values = worksheet.col_values(1)

        existing_numbers = []
        for val in col_values[1:]:
            if str(val).startswith(prefix):
                try:
                    num_part = int(str(val).replace(prefix, ""))
                    existing_numbers.append(num_part)
                except ValueError:
                    continue

        next_num = max(existing_numbers, default=0) + 1
        return f"{prefix}{next_num:03d}"

    except Exception:
        # Не повертаємо ORD-YYYY-001: при помилці читання це майже
        # гарантований дубль існуючого ID. Викликач має зупинитися.
        return ""


def save_new_order(spreadsheet_id: str, order_data: dict, author: str = "") -> str:
    """Створює нове замовлення або оновлює існуючий рядок за ID Замовлення.

    Якщо ID передано, але такого рядка ще немає — це створення з наперед
    згенерованим ID (папка Drive уже названа цим ID). Журнал змін
    дописується тут: порівнюємо старий рядок таблиці з новими значеннями.
    """
    client = get_gspread_client()
    try:
        sh = client.open_by_key(spreadsheet_id)
        worksheet = sh.worksheet("Orders")

        raw_headers = worksheet.row_values(1)
        headers = [str(h).strip() for h in raw_headers]

        existing_id = str(order_data.get("ID Замовлення", "")).strip()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        col_vals = worksheet.col_values(1)
        existing_row_idx = None
        if existing_id:
            for idx, val in enumerate(col_vals[1:], start=2):
                if str(val).strip() == existing_id:
                    existing_row_idx = idx
                    break

        if existing_id and existing_row_idx:
            row_idx = existing_row_idx

            # Зчитуємо поточні значення рядка, щоб зберегти колонки, які не редагувалися
            current_row_vals = worksheet.row_values(row_idx)

            payload = dict(order_data)
            payload["ID Замовлення"] = existing_id
            payload["Час останнього редагування"] = order_data.get(
                "Час останнього редагування", now_str
            )
            # Не перезаписуємо Час створення, якщо воно вже є в таблиці
            created_idx = next(
                (i for i, h in enumerate(headers) if h == "Час створення"), None
            )
            existing_created = (
                current_row_vals[created_idx]
                if created_idx is not None and created_idx < len(current_row_vals)
                else ""
            )
            if not str(existing_created).strip():
                payload["Час створення"] = now_str
            else:
                payload.pop("Час створення", None)

            # Журнал змін: старі значення з таблиці проти нових із форми.
            old_record = {
                canonical_header(h): (current_row_vals[i] if i < len(current_row_vals) else "")
                for i, h in enumerate(headers)
            }
            entry = history_entry(old_record, payload, author, now_str)
            payload["Історія змін замовлення"] = append_history(
                old_record.get("Історія змін замовлення", ""), entry
            )

            final_row, dropped = build_row(headers, payload, current_row_vals)
            if dropped:
                st.warning(
                    "⚠️ В аркуші Orders немає колонок для полів: "
                    + ", ".join(dropped)
                    + " — ці значення не збережено."
                )
            _write_order_row(worksheet, headers, final_row, row_idx)

            get_orders_data.clear()
            return existing_id

        # Режим створення нового замовлення. ID міг бути згенерований
        # заздалегідь (для назви папки Drive) — тоді використовуємо його.
        order_id = existing_id or generate_next_order_id(spreadsheet_id)
        if not order_id:
            st.error(
                "❌ Не вдалося згенерувати ID замовлення (помилка читання "
                "таблиці). Замовлення не створено, щоб не отримати дубль ID."
            )
            return ""
        created_at = order_data.get("Час створення", now_str)

        full_data = {
            "ID Замовлення": order_id,
            "Архів": "Ні",
            "Час створення": created_at,
            "Час останнього редагування": created_at,
        }
        full_data.update(order_data)
        full_data["ID Замовлення"] = order_id
        who = str(author or "").strip() or "невідомий користувач"
        full_data["Історія змін замовлення"] = f"{created_at} · {who} · замовлення створено"

        final_row, dropped = build_row(headers, full_data)
        if dropped:
            st.warning(
                "⚠️ В аркуші Orders немає колонок для полів: "
                + ", ".join(dropped)
                + " — ці значення не збережено."
            )
        # Не append_row: він пише суцільний рядок через формульну колонку M.
        # ID завжди в колонці A, тож наступний рядок — після останнього ID.
        next_row = len(worksheet.col_values(1)) + 1
        _write_order_row(worksheet, headers, final_row, next_row)

        get_orders_data.clear()
        return order_id

    except Exception as e:
        st.error(f"Помилка при збереженні замовлення в Таблицю: {e}")
        return ""


def save_new_contact(spreadsheet_id: str, contact_data: dict) -> bool:
    """Створює новий контакт або оновлює існуючий у таблиці Contacts."""
    client = get_gspread_client()
    try:
        sh = client.open_by_key(spreadsheet_id)
        worksheet = sh.worksheet("Contacts")
        raw_headers = worksheet.row_values(1)
        headers = [str(h).strip() for h in raw_headers]

        existing_id = contact_data.get("ID Контакту")

        if existing_id:
            col_vals = worksheet.col_values(1)
            row_idx = None
            for idx, val in enumerate(col_vals[1:], start=2):
                if str(val).strip() == str(existing_id).strip():
                    row_idx = idx
                    break

            if row_idx:
                # Зберігаємо колонки поза формою (Теги, Історія змін тощо),
                # а не затираємо весь рядок порожніми значеннями.
                current_row_vals = worksheet.row_values(row_idx)
                final_row, dropped = build_row(headers, contact_data, current_row_vals)
                if dropped:
                    st.warning(
                        "⚠️ В аркуші Contacts немає колонок для полів: "
                        + ", ".join(dropped)
                        + " — ці значення не збережено."
                    )
                cell_range = f"A{row_idx}:{gspread.utils.rowcol_to_a1(row_idx, len(headers))}"
                worksheet.update(cell_range, [final_row])
            else:
                st.error(f"❌ Контакт з ID '{existing_id}' не знайдено для оновлення.")
                return False
        else:
            col_vals = worksheet.col_values(1)
            existing_numbers = []
            for val in col_vals[1:]:
                if str(val).startswith("CONT-"):
                    try:
                        num_part = int(str(val).replace("CONT-", ""))
                        existing_numbers.append(num_part)
                    except ValueError:
                        continue
            next_num = max(existing_numbers, default=0) + 1
            next_id = f"CONT-{next_num:03d}"

            full_data = {"ID Контакту": next_id}
            full_data.update(contact_data)

            final_row, dropped = build_row(headers, full_data)
            if dropped:
                st.warning(
                    "⚠️ В аркуші Contacts немає колонок для полів: "
                    + ", ".join(dropped)
                    + " — ці значення не збережено."
                )
            worksheet.append_row(final_row)

        get_all_contacts_records.clear()
        return True

    except Exception as e:
        st.error(f"Помилка збереження контакту: {e}")
        return False


@st.cache_data(ttl=60)
def get_dates_data(spreadsheet_id: str) -> list:
    """Записи Dates_Log поточної бази."""
    return get_orders_data(spreadsheet_id, "Dates_Log") or []


def save_date_record(spreadsheet_id: str, record: dict, author: str = "") -> str:
    """Створює або оновлює запис Dates_Log за ID Запису. Повертає ID або ''."""
    client = get_gspread_client()
    try:
        sh = client.open_by_key(spreadsheet_id)
        worksheet = sh.worksheet("Dates_Log")
        headers = [str(h).strip() for h in worksheet.row_values(1)]
        record_id = str(record.get("ID Запису", "")).strip()
        col_vals = worksheet.col_values(1)
        row_idx = None
        if record_id:
            for idx, val in enumerate(col_vals[1:], start=2):
                if str(val).strip() == record_id:
                    row_idx = idx
                    break
        payload = dict(record)
        if not record_id:
            numbers = []
            for val in col_vals[1:]:
                text = str(val).strip()
                if text.startswith("DAT-"):
                    try:
                        numbers.append(int(text.rsplit("-", 1)[-1]))
                    except ValueError:
                        continue
            record_id = f"DAT-{datetime.now().strftime('%Y')}-{max(numbers, default=0) + 1:03d}"
            payload["ID Запису"] = record_id
            payload.setdefault("Автор", author)
            payload.setdefault("Виконано", "Ні")
        current = worksheet.row_values(row_idx) if row_idx else None
        final_row, dropped = build_row(headers, payload, current)
        if dropped:
            st.warning(
                "⚠️ В аркуші Dates_Log немає колонок для полів: "
                + ", ".join(dropped)
                + " — потрібна синхронізація структури бази."
            )
            if "Виконано" in dropped and payload.get("Виконано") == "Так":
                return ""
        if row_idx:
            cell_range = f"A{row_idx}:{gspread.utils.rowcol_to_a1(row_idx, len(headers))}"
            worksheet.update(cell_range, [final_row])
        else:
            worksheet.append_row(final_row)
        get_orders_data.clear()
        get_dates_data.clear()
        return record_id
    except Exception as e:
        st.error(f"Помилка збереження дати: {e}")
        return ""


def delete_date_record(spreadsheet_id: str, record_id: str) -> bool:
    client = get_gspread_client()
    try:
        sh = client.open_by_key(spreadsheet_id)
        worksheet = sh.worksheet("Dates_Log")
        for idx, val in enumerate(worksheet.col_values(1)[1:], start=2):
            if str(val).strip() == str(record_id).strip():
                worksheet.delete_rows(idx)
                get_orders_data.clear()
                get_dates_data.clear()
                return True
        st.error(f"❌ Запис дати '{record_id}' не знайдено.")
        return False
    except Exception as e:
        st.error(f"Помилка видалення дати: {e}")
        return False
