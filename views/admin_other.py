"""Адмін-сторінка «Інше»: замовлення, для яких ще немає папок локації.

Нові папки країн, міст і об'єктів створює вручну тільки адміністратор.
Тут він бачить усі замовлення з «Інше» в локації по всіх базах, адресу,
вік замовлення і посилання на папку, щоб створити відсутні папки й
перенести замовлення через форму редагування.
"""

from datetime import datetime

import streamlit as st

from utils.order_logic import drive_folder_url, is_other_location
from utils.sheets_service import get_orders_data


def collect_other_orders(databases: dict) -> list:
    """Замовлення з «Інше» в країні/місті/об'єкті по всіх базах."""
    found = []
    for db_name, info in (databases or {}).items():
        sheet_id = info.get("sheet_id", "")
        if not sheet_id:
            continue
        for row in get_orders_data(sheet_id, "Orders") or []:
            if is_other_location(row.get("Країна"), row.get("Місто / Ort"), row.get("Назва об'єкта")):
                found.append((db_name, row))
    return found


def _age_days(created_at: str) -> str:
    try:
        created = datetime.strptime(str(created_at).strip(), "%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return "—"
    days = (datetime.now() - created).days
    return f"{days} дн." if days > 0 else "сьогодні"


def render_admin_other_view(databases: dict):
    st.subheader("🗂 Адміністратор: локації «Інше»")
    st.caption(
        "Замовлення, для яких ще немає папки країни, міста або об'єкта. "
        "Створіть відсутні папки на Drive вручну, потім відкрийте замовлення "
        "і змініть локацію — папка замовлення переміститься сама."
    )

    other_orders = collect_other_orders(databases)
    if not other_orders:
        st.success("✅ Замовлень із локацією «Інше» немає.")
        return

    st.warning(f"⚠️ Замовлень із «Інше»: {len(other_orders)}")
    for db_name, row in other_orders:
        order_id = str(row.get("ID Замовлення", "")).strip()
        title = str(row.get("Назва замовлення", "")).strip()
        location = " / ".join(
            str(row.get(k, "")).strip() or "—"
            for k in ("Країна", "Місто / Ort", "Назва об'єкта")
        )
        with st.container(border=True):
            st.markdown(f"**{order_id} — {title or 'без назви'}** · база: {db_name}")
            st.write(f"Локація зараз: {location}")
            st.write(f"Адреса: {str(row.get('Адреса', '')).strip() or '—'}")
            st.write(
                f"Створено: {str(row.get('Час створення', '')).strip() or '—'} "
                f"({_age_days(row.get('Час створення', ''))})"
            )
            folder_url = drive_folder_url(row.get("Папка на Диску", ""))
            if folder_url:
                st.link_button("📂 Папка замовлення на Drive", folder_url)
