"""Календар дат, дедлайни й швидке додавання дати до замовлення.

Дані — аркуш Dates_Log поточної бази. Тип події обирається тільки тут,
у таблиці лише зберігається (як статуси етапів).
"""
import calendar as calendar_module
from datetime import date, time

import pandas as pd
import streamlit as st

from utils.order_logic import (
    EVENT_TYPE_COLORS,
    EVENT_TYPE_OPTIONS,
    STUCK_AFTER_DAYS,
    date_bucket,
    is_done_value,
    parse_date_value,
    status_row_color,
    stuck_days,
)
from utils.sheets_service import (
    delete_date_record,
    get_dates_data,
    get_orders_data,
    save_date_record,
)

BUCKET_LABELS = {
    "overdue": "🔴 Прострочено",
    "today": "🟠 Сьогодні",
    "next7": "🟡 Найближчі 7 днів",
    "later": "⚪ Пізніше",
    "done": "✅ Виконано",
    "unknown": "❔ Без дати",
}

BUCKET_COLORS = {
    "overdue": "#F9DEDC",
    "today": "#FBEEDB",
    "next7": "#FBF3D5",
    "later": "#FFFFFF",
    "done": "#ECECEC",
    "unknown": "#ECECEC",
}

MONTH_NAMES = [
    "Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень",
    "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень",
]


def _order_label(order: dict) -> str:
    oid = str(order.get("ID Замовлення", "")).strip()
    name = str(order.get("Назва замовлення", "")).strip()
    city = str(order.get("Місто / Ort", "")).strip()
    return f"{oid} — {name}" + (f" ({city})" if city else "")


def _active_orders(orders):
    return [
        o for o in orders
        if str(o.get("Архів", "")).strip().lower() not in ("так", "true", "1")
    ]


def _date_form(sheet_id, author, orders, key_prefix, fixed_order_id="",
               existing=None):
    """Форма додавання/редагування дати. fixed_order_id — швидке додавання."""
    existing = existing or {}
    parsed = parse_date_value(existing.get("Дата та час", ""))
    with st.form(key=f"{key_prefix}_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            day = st.date_input(
                "Дата", value=parsed.date() if parsed else date.today(),
                key=f"{key_prefix}_day",
            )
        with c2:
            at = st.time_input(
                "Час (необов'язково)",
                value=parsed.time() if parsed and parsed.time() != time(0, 0) else None,
                key=f"{key_prefix}_time",
            )
        with c3:
            type_options = EVENT_TYPE_OPTIONS[:]
            current_type = str(existing.get("Тип події", "")).strip()
            if current_type and current_type not in type_options:
                type_options.append(current_type)
            event_type = st.selectbox(
                "Тип події", type_options,
                index=type_options.index(current_type) if current_type in type_options else 0,
                key=f"{key_prefix}_type",
            )
        order_id = fixed_order_id
        if not fixed_order_id:
            labels = ["— без замовлення —"] + [_order_label(o) for o in orders]
            ids = [""] + [str(o.get("ID Замовлення", "")).strip() for o in orders]
            current_id = str(existing.get("ID Замовлення", "")).strip()
            idx = ids.index(current_id) if current_id in ids else 0
            chosen = st.selectbox(
                "Замовлення", labels, index=idx, key=f"{key_prefix}_order"
            )
            order_id = ids[labels.index(chosen)]
        title = st.text_input(
            "Назва / опис", value=str(existing.get("Назва / Опис дати", "")),
            key=f"{key_prefix}_title",
        )
        comment = st.text_input(
            "Коментар", value=str(existing.get("Коментар", "")),
            key=f"{key_prefix}_comment",
        )
        done = st.checkbox(
            "Виконано", value=is_done_value(existing.get("Виконано", "")),
            key=f"{key_prefix}_done",
        )
        submitted = st.form_submit_button(
            "💾 Зберегти дату" if existing else "➕ Додати дату"
        )
    if submitted:
        stamp = day.strftime("%Y-%m-%d")
        if at:
            stamp += at.strftime(" %H:%M")
        record = {
            "ID Запису": str(existing.get("ID Запису", "")).strip(),
            "ID Замовлення": order_id,
            "Дата та час": stamp,
            "Тип події": event_type,
            "Назва / Опис дати": title.strip(),
            "Коментар": comment.strip(),
            "Виконано": "Так" if done else "Ні",
        }
        if save_date_record(sheet_id, record, author=author):
            st.success("Дату збережено.")
            st.rerun()


def render_quick_add_date(sheet_id, author, order_id):
    """Швидке додавання дати в режимі редагування замовлення."""
    st.markdown("#### 📅 Дати цього замовлення")
    records = [
        r for r in get_dates_data(sheet_id)
        if str(r.get("ID Замовлення", "")).strip() == order_id
    ]
    records.sort(key=lambda r: parse_date_value(r.get("Дата та час", "")) or parse_date_value("9999-12-31"))
    if records:
        for r in records:
            bucket = date_bucket(r.get("Дата та час", ""), is_done_value(r.get("Виконано", "")))
            st.write(
                f"{BUCKET_LABELS[bucket]} · **{r.get('Дата та час', '')}** · "
                f"{r.get('Тип події', '')} · {r.get('Назва / Опис дати', '')}"
                + (f" · {r.get('Коментар', '')}" if r.get("Коментар") else "")
            )
    else:
        st.caption("Дат для цього замовлення ще немає.")
    with st.expander("➕ Швидко додати дату до цього замовлення"):
        _date_form(sheet_id, author, [], f"quick_date_{order_id}",
                   fixed_order_id=order_id)


def _month_grid(records, year, month):
    by_day = {}
    for r in records:
        parsed = parse_date_value(r.get("Дата та час", ""))
        if parsed and parsed.year == year and parsed.month == month:
            by_day.setdefault(parsed.day, []).append(r)
    weeks = calendar_module.monthcalendar(year, month)
    today = date.today()
    html = [
        '<table style="width:100%;border-collapse:collapse;table-layout:fixed">',
        "<tr>" + "".join(
            f'<th style="padding:4px;color:#5B6B67;font-size:12px">{d}</th>'
            for d in ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд")
        ) + "</tr>",
    ]
    for week in weeks:
        cells = []
        for day in week:
            if day == 0:
                cells.append('<td style="border:1px solid #E3DED2;background:#F1EEE5"></td>')
                continue
            is_today = (year, month, day) == (today.year, today.month, today.day)
            bg = "#D9EDE8" if is_today else "#FFFFFF"
            items = ""
            for r in by_day.get(day, [])[:3]:
                color = EVENT_TYPE_COLORS.get(str(r.get("Тип події", "")).strip(), "#ECECEC")
                done = is_done_value(r.get("Виконано", ""))
                style = "text-decoration:line-through;opacity:.55" if done else ""
                label = str(r.get("Назва / Опис дати", "") or r.get("Тип події", "")).strip()
                items += (
                    f'<div style="background:{color};border-radius:4px;padding:1px 4px;'
                    f'margin-top:2px;font-size:11px;white-space:nowrap;overflow:hidden;'
                    f'text-overflow:ellipsis;{style}">{label}</div>'
                )
            extra = len(by_day.get(day, [])) - 3
            if extra > 0:
                items += f'<div style="font-size:11px;color:#5B6B67">+{extra} ще</div>'
            cells.append(
                f'<td style="border:1px solid #E3DED2;background:{bg};'
                f'vertical-align:top;padding:4px;height:74px">'
                f'<div style="font-size:12px;font-weight:{"700" if is_today else "400"}">{day}</div>'
                f"{items}</td>"
            )
        html.append("<tr>" + "".join(cells) + "</tr>")
    html.append("</table>")
    return "".join(html)


def render_dates_view(sheet_id, author=""):
    st.subheader("📅 Календар дат")
    orders = get_orders_data(sheet_id, "Orders") or []
    order_name = {
        str(o.get("ID Замовлення", "")).strip(): str(o.get("Назва замовлення", "")).strip()
        for o in orders
    }
    records = get_dates_data(sheet_id)

    f1, f2, f3 = st.columns([2, 1.5, 1.5])
    with f1:
        query = st.text_input(
            "🔍 Пошук", placeholder="Назва, коментар, замовлення, ID...",
            key="dates_search",
        )
    with f2:
        type_filter = st.selectbox(
            "Тип події", ["Всі типи"] + EVENT_TYPE_OPTIONS, key="dates_type_filter"
        )
    with f3:
        period = st.selectbox(
            "Період",
            ["Всі", "Прострочені", "Сьогодні", "Найближчі 7 днів", "Майбутні", "Виконані"],
            key="dates_period_filter",
        )

    def keep(r):
        bucket = date_bucket(r.get("Дата та час", ""), is_done_value(r.get("Виконано", "")))
        if type_filter != "Всі типи" and str(r.get("Тип події", "")).strip() != type_filter:
            return False
        period_map = {
            "Прострочені": {"overdue"}, "Сьогодні": {"today"},
            "Найближчі 7 днів": {"today", "next7"},
            "Майбутні": {"today", "next7", "later"}, "Виконані": {"done"},
        }
        if period in period_map and bucket not in period_map[period]:
            return False
        if query.strip():
            haystack = " ".join(
                str(r.get(f, "")) for f in
                ("ID Запису", "ID Замовлення", "Тип події", "Назва / Опис дати", "Коментар")
            ) + " " + order_name.get(str(r.get("ID Замовлення", "")).strip(), "")
            if query.strip().lower() not in haystack.lower():
                return False
        return True

    filtered = [r for r in records if keep(r)]
    filtered.sort(
        key=lambda r: parse_date_value(r.get("Дата та час", "")) or parse_date_value("9999-12-31")
    )

    # Календарна сітка місяця.
    today = date.today()
    if "dates_cal_year" not in st.session_state:
        st.session_state.dates_cal_year = today.year
        st.session_state.dates_cal_month = today.month
    nav1, nav2, nav3 = st.columns([1, 3, 1])
    with nav1:
        if st.button("◀ Попередній", key="dates_prev_month"):
            y, m = st.session_state.dates_cal_year, st.session_state.dates_cal_month - 1
            if m == 0:
                y, m = y - 1, 12
            st.session_state.dates_cal_year, st.session_state.dates_cal_month = y, m
            st.rerun()
    with nav2:
        st.markdown(
            f"#### {MONTH_NAMES[st.session_state.dates_cal_month - 1]} "
            f"{st.session_state.dates_cal_year}"
        )
    with nav3:
        if st.button("Наступний ▶", key="dates_next_month"):
            y, m = st.session_state.dates_cal_year, st.session_state.dates_cal_month + 1
            if m == 13:
                y, m = y + 1, 1
            st.session_state.dates_cal_year, st.session_state.dates_cal_month = y, m
            st.rerun()
    st.markdown(
        _month_grid(filtered, st.session_state.dates_cal_year,
                    st.session_state.dates_cal_month),
        unsafe_allow_html=True,
    )

    st.markdown("---")
    with st.expander("➕ Додати дату"):
        _date_form(sheet_id, author, _active_orders(orders), "dates_add")

    if not filtered:
        st.info("Дат за заданими умовами немає.")
        return

    st.caption(
        "💡 Відмітьте галочкою рядок, щоб редагувати дату, позначити виконаною "
        f"або видалити. Показано дат: {len(filtered)}."
    )
    df = pd.DataFrame([
        {
            "Дата та час": str(r.get("Дата та час", "")),
            "Стан": BUCKET_LABELS[date_bucket(r.get("Дата та час", ""), is_done_value(r.get("Виконано", "")))],
            "Тип події": str(r.get("Тип події", "")),
            "Назва / опис": str(r.get("Назва / Опис дати", "")),
            "Замовлення": (
                f"{r.get('ID Замовлення', '')} — "
                f"{order_name.get(str(r.get('ID Замовлення', '')).strip(), '')}"
            ).strip(" —"),
            "Коментар": str(r.get("Коментар", "")),
        }
        for r in filtered
    ])
    styled = df.style.apply(
        lambda row: [
            "background-color: " + BUCKET_COLORS[
                date_bucket(filtered[row.name].get("Дата та час", ""),
                            is_done_value(filtered[row.name].get("Виконано", "")))
            ]
        ] * len(row),
        axis=1,
    )
    event = st.dataframe(
        styled, width="stretch", hide_index=True,
        on_select="rerun", selection_mode="single-row", key="dates_table",
    )
    selected = event.selection.get("rows", [])
    if selected:
        record = filtered[selected[0]]
        st.markdown(f"#### ✏️ Дата {record.get('ID Запису', '')}")
        _date_form(sheet_id, author, _active_orders(orders),
                   f"dates_edit_{record.get('ID Запису', '')}", existing=record)
        if st.button("🗑 Видалити цю дату", key="dates_delete"):
            if delete_date_record(sheet_id, str(record.get("ID Запису", ""))):
                st.success("Дату видалено.")
                st.rerun()


def render_deadlines_view(sheet_id, author=""):
    st.subheader("⏰ Дедлайни")
    orders = get_orders_data(sheet_id, "Orders") or []
    order_name = {
        str(o.get("ID Замовлення", "")).strip(): str(o.get("Назва замовлення", "")).strip()
        for o in orders
    }
    records = get_dates_data(sheet_id)
    buckets = {"overdue": [], "today": [], "next7": []}
    for r in records:
        bucket = date_bucket(r.get("Дата та час", ""), is_done_value(r.get("Виконано", "")))
        if bucket in buckets:
            buckets[bucket].append(r)
    for items in buckets.values():
        items.sort(key=lambda r: parse_date_value(r.get("Дата та час", "")) or parse_date_value("9999-12-31"))

    c1, c2, c3 = st.columns(3)
    c1.metric("🔴 Прострочено", len(buckets["overdue"]))
    c2.metric("🟠 Сьогодні", len(buckets["today"]))
    c3.metric("🟡 Найближчі 7 днів", len(buckets["next7"]))

    for bucket in ("overdue", "today", "next7"):
        items = buckets[bucket]
        st.markdown(f"#### {BUCKET_LABELS[bucket]} ({len(items)})")
        if not items:
            st.caption("Нічого немає.")
            continue
        for r in items:
            oid = str(r.get("ID Замовлення", "")).strip()
            cols = st.columns([5, 1])
            with cols[0]:
                st.write(
                    f"**{r.get('Дата та час', '')}** · {r.get('Тип події', '')} · "
                    f"{r.get('Назва / Опис дати', '')}"
                    + (f" · {oid} — {order_name.get(oid, '')}" if oid else "")
                    + (f" · {r.get('Коментар', '')}" if r.get("Коментар") else "")
                )
            with cols[1]:
                if st.button("✅ Готово", key=f"done_{r.get('ID Запису', '')}"):
                    payload = dict(r)
                    payload["Виконано"] = "Так"
                    if save_date_record(sheet_id, payload, author=author):
                        st.rerun()

    st.markdown("---")
    st.markdown(f"#### 🕸 Завислі замовлення (без змін понад {STUCK_AFTER_DAYS} днів)")
    stuck = []
    for o in _active_orders(orders):
        days = stuck_days(o.get("Час останнього редагування", "") or o.get("Час створення", ""))
        if days is not None and days > STUCK_AFTER_DAYS:
            stuck.append((days, o))
    stuck.sort(key=lambda item: -item[0])
    if not stuck:
        st.caption("Завислих замовлень немає.")
        return
    df = pd.DataFrame([
        {
            "Назва замовлення": str(o.get("Назва замовлення", "")),
            "Місто": str(o.get("Місто / Ort", "")),
            "Поточний статус": str(o.get("Поточний статус", "")),
            "Днів без змін": days,
        }
        for days, o in stuck
    ])
    styled = df.style.apply(
        lambda row: [
            f"background-color: {status_row_color(row['Поточний статус'])}"
        ] * len(row),
        axis=1,
    )
    st.dataframe(styled, width="stretch", hide_index=True)
