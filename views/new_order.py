from datetime import datetime
import streamlit as st
from utils.drive_service import (
    create_order_folder_structure,
    get_drive_hierarchy,
    sync_order_drive_folder,
    trash_drive_folder,
)
from utils.order_logic import (
    FINANCE_FIELDS,
    KP_STATUS_OPTIONS,
    REPORT_STATUS_OPTIONS,
    STAGE_STATUS_OPTIONS,
    archive_value,
    cleared_stage_statuses,
    drive_folder_url,
    is_other_location,
    order_folder_name,
    parse_id_list,
    valid_folder_id,
)
from utils.sheets_service import (
    generate_next_order_id,
    get_all_contacts_records,
    get_orders_data,
    save_new_order,
)
from views.contacts_manager import (
    render_contact_form,
    render_contact_picker,
)

STANDARD_FORM_FIELDS = {
    "ID Замовлення",
    "Архів",
    "Час створення",
    "Час останнього редагування",
    "Замовник / Представник",
    "Країна",
    "Місто / Ort",
    "Адреса",
    "Назва об'єкта",
    "Назва замовлення",
    "Суть/Зміст замовлення",
    "Пов'язані замовлення",
    "Поточний статус",
    "Тип замовлення",
    "Замірник",
    "Дизайнер",
    "Конструктор",
    "Виробник",
    "Монтажник",
    "Інші пов'язані особи",
    "Папка на Диску",
    "Заміри статус",
    "Заміри коментар",
    "Дизайн статус",
    "Дизайн коментар",
    "Конструктив статус",
    "Конструктив коментар",
    "КП / специфікація статус",
    "КП коментар",
    "Виробництво статус",
    "Виробництво коментар",
    "Доставка статус",
    "Доставка коментар",
    "Монтаж статус",
    "Монтаж коментар",
    "Звіт / відгук статус",
    "Звіт / відгук коментар",
    "Прорахунок вартості (комент)",
    "Поточні витрати (комент)",
    "Отримані кошти (комент)",
    "Історія змін замовлення",
}

PICKER_MAPPING = {
    "customer": "Замовник / Представник",
    "measurer": "Замірник",
    "designer": "Дизайнер",
    "constructor": "Конструктор",
    "producer": "Виробник",
    "installer": "Монтажник",
    "other_persons": "Інші пов'язані особи",
}


def _parse_list(value: str) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


def _is_archived_value(val) -> bool:
    if isinstance(val, bool):
        return val
    s = str(val or "").strip().lower()
    return s in ("так", "true", "1", "yes", "архів", "в архіві")


def _extract_contact_name_and_id(contact_label: str) -> tuple[str, str]:
    label = contact_label.strip()
    if label.endswith(")") and "(" in label:
        name_part, id_part = label.rsplit("(", 1)
        return name_part.strip(), id_part[:-1].strip()
    return label, ""


def _find_contact_record(contact_label: str, all_contacts_records: list[dict]) -> dict:
    # У таблиці зберігаються ID контактів; підпис «Ім'я (ID)» теж розуміємо.
    if str(contact_label).strip().startswith("CONT-"):
        name_part, id_part = "", str(contact_label).strip()
    else:
        name_part, id_part = _extract_contact_name_and_id(contact_label)
    for rec in all_contacts_records or []:
        rec_id = str(rec.get("ID Контакту", "")).strip()
        rec_name = str(rec.get("ПІБ / Назва", "")).strip()
        if id_part and rec_id == id_part:
            return rec
        if name_part and rec_name.lower() == name_part.lower():
            return rec
    return {"ID Контакту": id_part, "ПІБ / Назва": name_part or contact_label}


def sync_order_pickers_state(order_row: dict | None, key_suffix: str, force: bool = False):
    """Синхронізує picked_contacts_* та пов'язані замовлення у session_state."""
    for suffix, col_name in PICKER_MAPPING.items():
        st_key = f"picked_contacts_{key_suffix}_{suffix}"
        if order_row is None:
            if force or st_key not in st.session_state:
                st.session_state[st_key] = []
        else:
            if force or st_key not in st.session_state:
                st.session_state[st_key] = _parse_list(order_row.get(col_name, ""))

    rel_key = f"related_orders_{key_suffix}"
    if order_row is None:
        if force or rel_key not in st.session_state:
            st.session_state[rel_key] = []
    else:
        if force or rel_key not in st.session_state:
            st.session_state[rel_key] = _parse_list(order_row.get("Пов'язані замовлення", ""))


def _open_related_order_in_edit(target_oid: str):
    st.session_state.edit_order_id = target_oid
    st.session_state.nav_menu = "📋 Актуальні замовлення"
    st.query_params["edit_order"] = target_oid
    st.rerun()


def _render_related_orders_section(
    selected_sheet_id: str,
    sfx: str,
    current_order_id: str = "",
    all_orders_records: list[dict] | None = None,
    all_contacts_records: list[dict] | None = None,
) -> list[str]:
    """Блок відображення та вибору пов'язаних замовлень з міні-менеджером."""
    st.markdown("#### 🔗 Пов'язані замовлення")
    rel_state_key = f"related_orders_{sfx}"
    if rel_state_key not in st.session_state:
        st.session_state[rel_state_key] = []

    # У стані й у таблиці — тільки ID пов'язаних замовлень; назви для
    # показу беремо з актуальних записів, тож перейменування не ламає зв'язок.
    if all_orders_records is None:
        all_orders_records = get_orders_data(selected_sheet_id, "Orders") or []
    name_by_id = {
        str(r.get("ID Замовлення", "")).strip(): str(r.get("Назва замовлення", "")).strip()
        for r in all_orders_records
    }
    selected_rel: list[str] = list(st.session_state[rel_state_key])

    if selected_rel:
        st.caption("Натисніть на пов'язане замовлення, щоб відкрити його в режимі редагування:")
        rel_cols = st.columns(min(len(selected_rel), 3))
        for idx, oid_part in enumerate(selected_rel):
            rel_name = name_by_id.get(oid_part, "")
            item_label = f"{oid_part} — {rel_name}" if rel_name else oid_part
            with rel_cols[idx % len(rel_cols)]:
                btn_c1, btn_c2 = st.columns([4, 1])
                with btn_c1:
                    if st.button(
                        f"📄 {item_label}",
                        key=f"open_rel_order_{sfx}_{idx}_{oid_part}",
                        width="stretch",
                    ):
                        _open_related_order_in_edit(oid_part)
                with btn_c2:
                    if st.button(
                        "✖",
                        key=f"rm_rel_order_{sfx}_{idx}_{oid_part}",
                        help="Прибрати зі зв'язаних",
                    ):
                        updated_list = [x for x in st.session_state[rel_state_key] if x != oid_part]
                        st.session_state[rel_state_key] = updated_list
                        st.rerun()
    else:
        st.caption("Пов'язані замовлення ще не обрано.")

    toggle_key = f"chk_add_related_orders_{sfx}"
    add_rel_enabled = st.checkbox(
        "Додати пов'язані замовлення",
        value=st.session_state.get(toggle_key, False),
        key=toggle_key,
    )

    if add_rel_enabled:

        candidates = [
            r for r in all_orders_records
            if str(r.get("ID Замовлення", "")).strip()
            and str(r.get("ID Замовлення", "")).strip() != current_order_id
        ]

        with st.container(border=True):
            st.markdown("**🔎 Підбір пов'язаних замовлень**")
            f_c1, f_c2, f_c3 = st.columns([1.5, 2, 2])
            with f_c1:
                rel_arch_mode = st.selectbox(
                    "Архів",
                    options=["Приховати архів", "Показати архів", "Лише архів"],
                    index=0,
                    key=f"rel_arch_{sfx}",
                )
            with f_c2:
                rel_search = st.text_input(
                    "Пошук (ID, назва, об'єкт)",
                    key=f"rel_search_{sfx}",
                ).strip().lower()
            with f_c3:
                contact_name_by_id = {
                    str(r.get("ID Контакту", "")).strip(): str(r.get("ПІБ / Назва", "")).strip()
                    for r in all_contacts_records or []
                }

                def _customer_names(row):
                    return ", ".join(
                        contact_name_by_id.get(cid, cid)
                        for cid in parse_id_list(row.get("Замовник / Представник", ""))
                    )

                rel_customers = sorted(
                    {_customer_names(r) for r in candidates if _customer_names(r)}
                )
                rel_cust = st.selectbox(
                    "Замовник",
                    options=["Всі замовники"] + rel_customers,
                    key=f"rel_cust_{sfx}",
                )

            filtered_rel = []
            for r in candidates:
                arch_flag = _is_archived_value(r.get("Архів", ""))
                if rel_arch_mode == "Приховати архів" and arch_flag:
                    continue
                if rel_arch_mode == "Лише архів" and not arch_flag:
                    continue
                if rel_cust != "Всі замовники" and _customer_names(r) != rel_cust:
                    continue
                if rel_search:
                    blob = " ".join(
                        str(r.get(k, ""))
                        for k in ("ID Замовлення", "Назва замовлення", "Назва об'єкта", "Місто / Ort", "Замовник / Представник")
                    ).lower()
                    if rel_search not in blob:
                        continue
                filtered_rel.append(r)

            if not filtered_rel:
                st.info("За вказаними фільтрами замовлень не знайдено.")
            else:
                for r in filtered_rel[:25]:
                    oid = str(r.get("ID Замовлення", "")).strip()
                    oname = str(r.get("Назва замовлення", "")).strip()
                    obj_name = str(r.get("Назва об'єкта", "")).strip()
                    label = f"{oid} — {oname}" if oname else oid
                    is_checked = oid in st.session_state[rel_state_key]

                    row_c1, row_c2 = st.columns([5, 1])
                    with row_c1:
                        checked_now = st.checkbox(
                            f"**{label}** ({obj_name or 'без об\'єкта'})",
                            value=is_checked,
                            key=f"rel_chk_{sfx}_{oid}",
                        )
                        if checked_now and oid not in st.session_state[rel_state_key]:
                            st.session_state[rel_state_key].append(oid)
                            st.rerun()
                        elif not checked_now and oid in st.session_state[rel_state_key]:
                            st.session_state[rel_state_key] = [
                                x for x in st.session_state[rel_state_key] if x != oid
                            ]
                            st.rerun()
                    with row_c2:
                        if st.button("✏️ Відкрити", key=f"rel_edit_btn_{sfx}_{oid}"):
                            _open_related_order_in_edit(oid)

    return st.session_state[rel_state_key]


def _render_linked_persons_section(order_row: dict, all_contacts_records: list[dict], selected_sheet_id: str, sfx: str):
    """Активні кнопки пов'язаних осіб для переходу до картки контакту."""
    st.markdown("#### 👤 Пов'язані особи (натисніть для відкриття картки контакту)")
    st.caption("💡 Натисніть на особу, щоб відкрити форму редагування контакту.")

    role_fields = [
        ("Замовник", "Замовник / Представник"),
        ("Замірник", "Замірник"),
        ("Дизайнер", "Дизайнер"),
        ("Конструктор", "Конструктор"),
        ("Виробник", "Виробник"),
        ("Монтажник", "Монтажник"),
        ("Інші", "Інші пов'язані особи"),
    ]

    name_by_id = {
        str(r.get("ID Контакту", "")).strip(): str(r.get("ПІБ / Назва", "")).strip()
        for r in all_contacts_records or []
    }
    linked_entries = []
    for short_role, col_name in role_fields:
        for contact_id in parse_id_list(order_row.get(col_name, "")):
            person_label = name_by_id.get(contact_id, f"⚠️ {contact_id}")
            linked_entries.append((short_role, person_label, contact_id))

    if not linked_entries:
        st.info("До цього замовлення ще не прикріплено пов'язаних осіб.")
        return

    cols = st.columns(min(len(linked_entries), 3))
    for idx, (short_role, person_label, contact_id) in enumerate(linked_entries):
        with cols[idx % len(cols)]:
            if st.button(
                f"👤 {short_role}: {person_label}",
                key=f"open_linked_contact_{sfx}_{idx}_{contact_id}",
                width="stretch",
            ):
                st.session_state.active_linked_contact_label = contact_id
                st.rerun()

    active_id = st.session_state.get("active_linked_contact_label")
    if active_id:
        active_label = name_by_id.get(active_id, active_id)
        st.markdown("---")
        with st.container(border=True):
            top_c1, top_c2 = st.columns([5, 1])
            with top_c1:
                st.markdown(f"### 📇 Картка пов'язаної особи: **{active_label}**")
            with top_c2:
                if st.button("⬅️ Назад до замовлення", key=f"close_linked_{sfx}", width="stretch"):
                    st.session_state.active_linked_contact_label = None
                    st.rerun()

            contact_rec = _find_contact_record(active_id, all_contacts_records)
            has_real_id = bool(str(contact_rec.get("ID Контакту", "")).strip())

            def _on_contact_done():
                st.session_state.active_linked_contact_label = None
                st.rerun()

            render_contact_form(
                selected_sheet_id=selected_sheet_id,
                contact_data_to_edit=contact_rec if has_real_id else None,
                default_role="",
                key_suffix=f"linked_order_{sfx}_{active_id}",
                on_success=_on_contact_done,
            )


def render_order_form(
    selected_sheet_id: str,
    drive_folder_id: str,
    order_data_to_edit: dict | None = None,
    key_suffix: str = "new",
    all_contacts_records: list[dict] | None = None,
    all_orders_records: list[dict] | None = None,
    hierarchy: dict | None = None,
    on_success=None,
    author: str = "",
):
    """Єдина форма створення та редагування замовлення з параметрами режиму."""
    is_edit = order_data_to_edit is not None
    order_row = order_data_to_edit or {}
    order_id = str(order_row.get("ID Замовлення", "")).strip()
    sfx = f"{key_suffix}_{order_id}" if (is_edit and order_id) else key_suffix

    if all_contacts_records is None:
        all_contacts_records = get_all_contacts_records(selected_sheet_id) or []

    if hierarchy is None:
        with st.spinner("Завантаження ієрархії папок з Google Диску..."):
            try:
                hierarchy, _ = get_drive_hierarchy(drive_folder_id)
            except Exception as e:
                st.error(f"Помилка доступу до Google Диску: {e}")
                hierarchy = {}

    if is_edit:
        order_title = str(order_row.get("Назва замовлення", "")).strip()
        header_c1, header_c2 = st.columns([5, 1])
        with header_c1:
            st.subheader(f"✏️ Редагування замовлення: {order_title or order_id}")
        with header_c2:
            if st.button("✖️ Закрити форму", key=f"btn_close_order_{sfx}", width="stretch"):
                if callable(on_success):
                    on_success()
                else:
                    st.rerun()

        folder_url = drive_folder_url(order_row.get("Папка на Диску", ""))
        if folder_url:
            st.link_button("📂 Відкрити папку замовлення на Google Диску", folder_url)
        else:
            st.caption("📂 Папка на Google Диску ще не створена (ID папки відсутній).")

        _render_linked_persons_section(order_row, all_contacts_records, selected_sheet_id, sfx)
        st.markdown("---")

    st.markdown("### 📌 Основна інформація")
    label_style = "font-size: 1.05rem; font-weight: 700; margin-bottom: 0.3rem; display: block;"

    if is_edit:
        meta_c1, meta_c2, meta_c3 = st.columns(3)
        with meta_c1:
            st.text_input(
                "ID Замовлення",
                value=order_id,
                disabled=True,
                key=f"oid_{sfx}",
            )
        with meta_c2:
            st.text_input(
                "Час створення",
                value=str(order_row.get("Час створення", "")),
                disabled=True,
                key=f"created_at_{sfx}",
            )
        with meta_c3:
            st.text_input(
                "Час останнього редагування",
                value=str(order_row.get("Час останнього редагування", "")),
                disabled=True,
                key=f"updated_at_{sfx}",
            )

        st.text_input(
            "Поточний статус",
            value=str(order_row.get("Поточний статус", "")).strip() or "Нове замовлення",
            disabled=True,
            key=f"current_status_{sfx}",
        )
    else:
        st.text_input(
            "Поточний статус",
            value="Нове замовлення",
            disabled=True,
            key=f"current_status_{sfx}",
        )

    is_archived_default = _is_archived_value(order_row.get("Архів", False)) if is_edit else False
    chk_archive = st.checkbox(
        "Архів",
        value=is_archived_default,
        key=f"chk_archive_{sfx}",
        help="Позначає замовлення як архівне для фільтрації у менеджері замовлень та звітності.",
    )

    with st.container(border=True):
        customer = render_contact_picker(
            "Замовник / Представник *",
            f"{sfx}_customer",
            "Замовник",
            selected_sheet_id=selected_sheet_id,
            all_contacts_records=all_contacts_records,
        )

    st.markdown(f'<span style="{label_style}">Назва замовлення *</span>', unsafe_allow_html=True)
    order_name = st.text_input(
        "Назва замовлення *",
        value=str(order_row.get("Назва замовлення", "")),
        placeholder="Напр., Кухня фасади МДФ фарбовані",
        key=f"order_name_{sfx}",
        label_visibility="collapsed",
    )

    st.markdown(f'<span style="{label_style}">Суть/Зміст замовлення</span>', unsafe_allow_html=True)
    order_content = st.text_area(
        "Суть/Зміст замовлення",
        value=str(order_row.get("Суть/Зміст замовлення", "")),
        placeholder="Детальний опис того, що саме необхідно зробити...",
        height=125,
        key=f"order_content_{sfx}",
        label_visibility="collapsed",
    )

    related_orders_list = _render_related_orders_section(
        selected_sheet_id=selected_sheet_id,
        sfx=sfx,
        current_order_id=order_id,
        all_orders_records=all_orders_records,
        all_contacts_records=all_contacts_records,
    )

    st.markdown("---")
    st.markdown("### 📍 Локація та адреса виконання замовлення")

    curr_country = str(order_row.get("Країна", "")).strip()
    curr_city = str(order_row.get("Місто / Ort", "")).strip()
    curr_object = str(order_row.get("Назва об'єкта", "")).strip()

    loc_col1, loc_col2, loc_col3 = st.columns(3)
    with loc_col1:
        countries = list(hierarchy.keys()) + ["Інше"]
        if curr_country and curr_country not in countries:
            countries = [curr_country] + countries
        c_idx = countries.index(curr_country) if curr_country in countries else 0
        selected_country = st.selectbox("Країна", options=countries, index=c_idx, key=f"sel_country_{sfx}")

    with loc_col2:
        cities = (
            list(hierarchy.get(selected_country, {}).keys()) + ["Інше"]
            if selected_country != "Інше"
            else ["Інше"]
        )
        if is_edit and curr_city and curr_city not in cities and selected_country == curr_country:
            cities = [curr_city] + cities
        prev_city = st.session_state.get(f"sel_city_{sfx}")
        if prev_city and prev_city not in cities:
            st.session_state[f"sel_city_{sfx}"] = cities[0]
        city_idx = cities.index(curr_city) if curr_city in cities else 0
        selected_city = st.selectbox("Місто / Ort", options=cities, index=city_idx, key=f"sel_city_{sfx}")

    with loc_col3:
        objects = (
            hierarchy.get(selected_country, {}).get(selected_city, []) + ["Інше"]
            if selected_country != "Інше" and selected_city != "Інше"
            else ["Інше"]
        )
        if is_edit and curr_object and curr_object not in objects and (selected_country, selected_city) == (curr_country, curr_city):
            objects = [curr_object] + objects
        prev_obj = st.session_state.get(f"sel_object_{sfx}")
        if prev_obj and prev_obj not in objects:
            st.session_state[f"sel_object_{sfx}"] = objects[0]
        obj_idx = objects.index(curr_object) if curr_object in objects else 0
        selected_object = st.selectbox("Назва об'єкта", options=objects, index=obj_idx, key=f"sel_object_{sfx}")

    address = st.text_area(
        "Адреса виконання замовлення",
        value=str(order_row.get("Адреса", "")),
        placeholder=(
            "Вулиця, будинок, квартира...\n💡 Підказка: якщо вище не вказано"
            " точну країну, місто чи об'єкт (обрано 'Інше'), обов'язково вкажіть їх тут"
            " та нагадайте адміністратору про необхідність коригування."
        ),
        key=f"address_{sfx}",
    )

    st.markdown("---")
    st.markdown("### 👥 Відповідальні особи")

    col3, col4, col5 = st.columns(3)
    with col3:
        with st.container(border=True):
            measurer = render_contact_picker(
                "Замірник", f"{sfx}_measurer", "Замірник",
                selected_sheet_id=selected_sheet_id, all_contacts_records=all_contacts_records,
            )
        with st.container(border=True):
            designer = render_contact_picker(
                "Дизайнер", f"{sfx}_designer", "Дизайнер",
                selected_sheet_id=selected_sheet_id, all_contacts_records=all_contacts_records,
            )
    with col4:
        with st.container(border=True):
            constructor = render_contact_picker(
                "Конструктор", f"{sfx}_constructor", "Конструктор",
                selected_sheet_id=selected_sheet_id, all_contacts_records=all_contacts_records,
            )
        with st.container(border=True):
            producer = render_contact_picker(
                "Виробник", f"{sfx}_producer", "Виробник",
                selected_sheet_id=selected_sheet_id, all_contacts_records=all_contacts_records,
            )
    with col5:
        with st.container(border=True):
            installer = render_contact_picker(
                "Монтажник", f"{sfx}_installer", "Монтажник",
                selected_sheet_id=selected_sheet_id, all_contacts_records=all_contacts_records,
            )
        with st.container(border=True):
            other_persons = render_contact_picker(
                "Інші пов'язані особи", f"{sfx}_other_persons", "",
                selected_sheet_id=selected_sheet_id, all_contacts_records=all_contacts_records,
            )

    st.markdown("---")
    st.markdown("### ⚙️ Типи замовлення та етапи конвеєра")

    existing_types = _parse_list(order_row.get("Тип замовлення", ""))

    t_col1, t_col2, t_col3 = st.columns(3)
    with t_col1:
        chk_measuring = st.checkbox("Заміри", value="Заміри" in existing_types, key=f"chk_m_{sfx}")
        chk_design = st.checkbox("Розробка дизайну", value="Розробка дизайну" in existing_types, key=f"chk_d_{sfx}")
    with t_col2:
        chk_constructor = st.checkbox("Розробка конструктиву", value="Розробка конструктиву" in existing_types, key=f"chk_c_{sfx}")
        chk_production = st.checkbox("Виготовлення", value="Виготовлення" in existing_types, key=f"chk_p_{sfx}")
    with t_col3:
        chk_installation = st.checkbox("Монтаж", value="Монтаж" in existing_types, key=f"chk_i_{sfx}")
        chk_delivery_goods = st.checkbox(
            "Поставка готових виробів і фурнітури",
            value="Поставка готових виробів і фурнітури" in existing_types,
            key=f"chk_dg_{sfx}",
        )

    chk_service = st.checkbox("Сервіс і Ремонт", value="Сервіс і Ремонт" in existing_types, key=f"chk_s_{sfx}")

    active_types = []
    if chk_measuring:
        active_types.append("Заміри")
    if chk_design:
        active_types.append("Розробка дизайну")
    if chk_constructor:
        active_types.append("Розробка конструктиву")
    if chk_production:
        active_types.append("Виготовлення")
    if chk_installation:
        active_types.append("Монтаж")
    if chk_delivery_goods:
        active_types.append("Поставка готових виробів і фурнітури")
    if chk_service:
        active_types.append("Сервіс і Ремонт")

    order_payload_extras = {}

    if chk_measuring:
        st.markdown("📐 **Етап: Заміри**")
        mc1, mc2 = st.columns(2)
        opts_m = STAGE_STATUS_OPTIONS["Заміри статус"]
        curr_sm = str(order_row.get("Заміри статус", ""))
        with mc1:
            order_payload_extras["Заміри статус"] = st.selectbox(
                "Заміри статус", opts_m, index=opts_m.index(curr_sm) if curr_sm in opts_m else 0, key=f"s_meas_{sfx}"
            )
        with mc2:
            order_payload_extras["Заміри коментар"] = st.text_input(
                "Заміри коментар", value=str(order_row.get("Заміри коментар", "")), key=f"c_meas_{sfx}"
            )

    if chk_design:
        st.markdown("🎨 **Етап: Розробка дизайну**")
        dc1, dc2 = st.columns(2)
        opts_d = STAGE_STATUS_OPTIONS["Дизайн статус"]
        curr_sd = str(order_row.get("Дизайн статус", ""))
        with dc1:
            order_payload_extras["Дизайн статус"] = st.selectbox(
                "Дизайн статус", opts_d, index=opts_d.index(curr_sd) if curr_sd in opts_d else 0, key=f"s_des_{sfx}"
            )
        with dc2:
            order_payload_extras["Дизайн коментар"] = st.text_input(
                "Дизайн коментар", value=str(order_row.get("Дизайн коментар", "")), key=f"c_des_{sfx}"
            )

    if chk_constructor:
        st.markdown("🛠 **Етап: Розробка конструктиву**")
        cc1, cc2 = st.columns(2)
        opts_c = STAGE_STATUS_OPTIONS["Конструктив статус"]
        curr_sc = str(order_row.get("Конструктив статус", ""))
        with cc1:
            order_payload_extras["Конструктив статус"] = st.selectbox(
                "Конструктив статус", opts_c, index=opts_c.index(curr_sc) if curr_sc in opts_c else 0, key=f"s_con_{sfx}"
            )
        with cc2:
            order_payload_extras["Конструктив коментар"] = st.text_input(
                "Конструктив коментар", value=str(order_row.get("Конструктив коментар", "")), key=f"c_con_{sfx}"
            )

    if chk_production:
        st.markdown("🏭 **Етап: Виготовлення**")
        pc1, pc2 = st.columns(2)
        opts_p = STAGE_STATUS_OPTIONS["Виробництво статус"]
        curr_sp = str(order_row.get("Виробництво статус", ""))
        with pc1:
            order_payload_extras["Виробництво статус"] = st.selectbox(
                "Виробництво статус", opts_p, index=opts_p.index(curr_sp) if curr_sp in opts_p else 0, key=f"s_prod_{sfx}"
            )
        with pc2:
            order_payload_extras["Виробництво коментар"] = st.text_input(
                "Виробництво коментар", value=str(order_row.get("Виробництво коментар", "")), key=f"c_prod_{sfx}"
            )

    if chk_installation or chk_service:
        st.markdown("🔧 **Етап: Монтаж**")
        ic1, ic2 = st.columns(2)
        opts_i = STAGE_STATUS_OPTIONS["Монтаж статус"]
        curr_si = str(order_row.get("Монтаж статус", ""))
        with ic1:
            order_payload_extras["Монтаж статус"] = st.selectbox(
                "Монтаж статус", opts_i, index=opts_i.index(curr_si) if curr_si in opts_i else 0, key=f"s_inst_{sfx}"
            )
        with ic2:
            order_payload_extras["Монтаж коментар"] = st.text_input(
                "Монтаж коментар", value=str(order_row.get("Монтаж коментар", "")), key=f"c_inst_{sfx}"
            )

    if chk_production or chk_installation or chk_delivery_goods:
        st.markdown("🚚 **Етап: Доставка**")
        doc1, doc2 = st.columns(2)
        opts_del = STAGE_STATUS_OPTIONS["Доставка статус"]
        curr_sdel = str(order_row.get("Доставка статус", ""))
        with doc1:
            order_payload_extras["Доставка статус"] = st.selectbox(
                "Доставка статус", opts_del, index=opts_del.index(curr_sdel) if curr_sdel in opts_del else 0, key=f"s_del_{sfx}"
            )
        with doc2:
            order_payload_extras["Доставка коментар"] = st.text_input(
                "Доставка коментар", value=str(order_row.get("Доставка коментар", "")), key=f"c_del_{sfx}"
            )

    # --- КП / специфікація: завжди доступний блок після етапів конвеєра ---
    st.markdown("---")
    st.markdown("### 💼 КП / специфікація")
    kp_c1, kp_c2 = st.columns(2)
    curr_kp = str(order_row.get("КП / специфікація статус", "")).strip()
    with kp_c1:
        # Порожній статус = КП ще не стосується замовлення; інакше формула
        # поточного статусу покаже «КП: не розпочато» замість «Нове замовлення».
        kp_options = [""] + KP_STATUS_OPTIONS
        order_payload_extras["КП / специфікація статус"] = st.selectbox(
            "КП статус",
            kp_options,
            index=kp_options.index(curr_kp) if curr_kp in kp_options else 0,
            format_func=lambda v: v or "—",
            key=f"s_kp_{sfx}",
        )
    with kp_c2:
        order_payload_extras["КП коментар"] = st.text_input(
            "КП коментар", value=str(order_row.get("КП коментар", "")), key=f"c_kp_{sfx}"
        )

    # --- Звіт / відгук ---
    st.markdown("### 📝 Звіт / відгук")
    rep_c1, rep_c2 = st.columns(2)
    curr_rep = str(order_row.get("Звіт / відгук статус", "")).strip()
    with rep_c1:
        rep_options = [""] + REPORT_STATUS_OPTIONS
        order_payload_extras["Звіт / відгук статус"] = st.selectbox(
            "Звіт/відгук статус",
            rep_options,
            index=rep_options.index(curr_rep) if curr_rep in rep_options else 0,
            format_func=lambda v: v or "—",
            key=f"s_rep_{sfx}",
        )
    with rep_c2:
        order_payload_extras["Звіт / відгук коментар"] = st.text_input(
            "Звіт/відгук коментар",
            value=str(order_row.get("Звіт / відгук коментар", "")),
            key=f"c_rep_{sfx}",
        )

    # --- Фінанси: блок тільки за галочкою; сам вмикається, якщо заповнено ---
    st.markdown("---")
    finance_filled = any(str(order_row.get(f, "")).strip() for f in FINANCE_FIELDS)
    chk_finance = st.checkbox(
        "💰 Фінанси",
        value=finance_filled,
        key=f"chk_finance_{sfx}",
        help="Показує фінансові коментарі замовлення.",
    )
    if chk_finance:
        for field_name in FINANCE_FIELDS:
            order_payload_extras[field_name] = st.text_area(
                field_name,
                value=str(order_row.get(field_name, "")),
                key=f"fin_{sfx}_{field_name}",
                height=80,
            )

    # --- Історія змін: тільки перегляд, веде застосунок при збереженні ---
    if is_edit:
        history_text = str(order_row.get("Історія змін замовлення", "")).strip()
        with st.expander("🕘 Історія змін замовлення", expanded=False):
            if history_text:
                st.text(history_text)
            else:
                st.caption("Записів ще немає. Історія ведеться автоматично при збереженні.")

        # Невідомі колонки таблиці показуємо тільки для читання:
        # редагування полів замовлення — тільки через форму вище.
        extra_table_fields = [k for k in order_row.keys() if k not in STANDARD_FORM_FIELDS]
        if extra_table_fields:
            st.markdown("---")
            st.markdown("### 📋 Додаткові поля таблиці (тільки перегляд)")
            st.caption("Ці колонки не входять у форму. Якщо їх треба редагувати — скажіть адміністратору.")
            extra_cols = st.columns(2)
            for idx, field_name in enumerate(extra_table_fields):
                with extra_cols[idx % 2]:
                    st.text_input(
                        field_name,
                        value=str(order_row.get(field_name, "")),
                        key=f"extra_{sfx}_{field_name}",
                        disabled=True,
                    )

    st.markdown("---")

    submit_label = "💾 Зберегти зміни замовлення" if is_edit else "Зберегти нове замовлення"
    if st.button(submit_label, type="primary", key=f"btn_submit_order_{sfx}", width="stretch"):
        if not order_name or not customer:
            st.error("❌ Будь ласка, заповніть обов'язкові поля: Замовник та Назва замовлення.")
        elif is_other_location(selected_country, selected_city, selected_object) and not address.strip():
            st.error(
                "❌ Обрано «Інше» в локації: вкажіть в адресі країну, місто й об'єкт, "
                "щоб адміністратор створив відсутні папки."
            )
        else:
            spinner_text = "Оновлення даних замовлення..." if is_edit else "Створення папок на Google Диску та збереження даних..."
            created_folder_id = ""
            with st.spinner(spinner_text):
                try:
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                    if is_edit:
                        created_at_val = str(order_row.get("Час створення", "")).strip() or now_str
                        updated_at_val = now_str
                        save_order_id = order_id
                        # Спочатку папка: якщо Drive недоступний, у таблицю
                        # нічого не пишемо, щоб не розійшлися дані й папки.
                        folder_id = sync_order_drive_folder(
                            root_folder_id=drive_folder_id,
                            existing_folder_id=str(order_row.get("Папка на Диску", "")).strip(),
                            old_country=curr_country,
                            old_city=curr_city,
                            old_object=curr_object,
                            old_folder_name=order_folder_name(
                                order_id, str(order_row.get("Назва замовлення", "")).strip()
                            ),
                            new_country=selected_country,
                            new_city=selected_city,
                            new_object=selected_object,
                            new_folder_name=order_folder_name(order_id, order_name),
                        )
                        if not valid_folder_id(order_row.get("Папка на Диску", "")):
                            created_folder_id = folder_id
                    else:
                        created_at_val = now_str
                        updated_at_val = now_str
                        # ID генеруємо до папки і кладемо в її назву: однойменні
                        # замовлення на одному об'єкті не зіллються в одну папку.
                        save_order_id = generate_next_order_id(selected_sheet_id)
                        if not save_order_id:
                            raise RuntimeError(
                                "Не вдалося згенерувати ID замовлення (помилка читання таблиці). "
                                "Замовлення не створено."
                            )
                        folder_id = create_order_folder_structure(
                            drive_folder_id,
                            selected_country,
                            selected_city,
                            selected_object,
                            order_folder_name(save_order_id, order_name),
                        )
                        created_folder_id = folder_id

                    order_payload = {
                        "ID Замовлення": save_order_id,
                        "Архів": archive_value(chk_archive),
                        "Час створення": created_at_val,
                        "Час останнього редагування": updated_at_val,
                        "Замовник / Представник": customer,
                        "Країна": selected_country,
                        "Місто / Ort": selected_city,
                        "Назва об'єкта": selected_object,
                        "Адреса": address,
                        "Назва замовлення": order_name,
                        "Суть/Зміст замовлення": order_content,
                        "Пов'язані замовлення": ", ".join(related_orders_list),
                        "Тип замовлення": ", ".join(active_types),
                        "Замірник": measurer,
                        "Дизайнер": designer,
                        "Конструктор": constructor,
                        "Виробник": producer,
                        "Монтажник": installer,
                        "Інші пов'язані особи": other_persons,
                        # У таблиці зберігається тільки ID папки, не посилання.
                        "Папка на Диску": folder_id,
                    }
                    # Знята галочка типу очищає статус етапу; коментарі лишаються.
                    order_payload.update(cleared_stage_statuses(active_types))
                    order_payload.update(order_payload_extras)
                    # «Поточний статус» не пишемо ніколи: його рахує формула M1.

                    saved_id = save_new_order(selected_sheet_id, order_payload, author=author)

                    if not saved_id:
                        # Таблиця не прийняла запис: прибираємо щойно створену
                        # папку, щоб не лишалася «сирітська» без замовлення.
                        if created_folder_id:
                            try:
                                trash_drive_folder(created_folder_id)
                            except Exception:
                                pass
                        st.error(
                            "❌ Замовлення не збережено в таблицю. "
                            "Створену папку прибрано в кошик, можна спробувати ще раз."
                        )
                    else:
                        if is_edit:
                            st.success(f"✅ Замовлення **{saved_id}** успішно оновлено!")
                        else:
                            st.session_state.order_success_msg = (
                                f"✅ Замовлення **{saved_id}** успішно створено! "
                                f"[Відкрити папку на Диску]({drive_folder_url(folder_id)})"
                            )

                        keys_to_clear = [
                            f"chk_archive_{sfx}", f"chk_add_related_orders_{sfx}",
                            f"related_orders_{sfx}", f"chk_finance_{sfx}",
                            f"order_name_{sfx}", f"order_content_{sfx}", f"address_{sfx}",
                            f"sel_country_{sfx}", f"sel_city_{sfx}", f"sel_object_{sfx}",
                            f"chk_m_{sfx}", f"chk_d_{sfx}", f"chk_c_{sfx}", f"chk_p_{sfx}",
                            f"chk_i_{sfx}", f"chk_dg_{sfx}", f"chk_s_{sfx}",
                            f"s_meas_{sfx}", f"c_meas_{sfx}", f"s_des_{sfx}", f"c_des_{sfx}",
                            f"s_con_{sfx}", f"c_con_{sfx}", f"s_prod_{sfx}", f"c_prod_{sfx}",
                            f"s_inst_{sfx}", f"c_inst_{sfx}", f"s_del_{sfx}", f"c_del_{sfx}",
                            f"s_kp_{sfx}", f"c_kp_{sfx}", f"s_rep_{sfx}", f"c_rep_{sfx}",
                        ]
                        for k in keys_to_clear:
                            st.session_state.pop(k, None)

                        for suffix in PICKER_MAPPING:
                            st.session_state.pop(f"picked_contacts_{sfx}_{suffix}", None)

                        if callable(on_success):
                            on_success()
                        else:
                            st.rerun()

                except Exception as e:
                    if created_folder_id and not is_edit:
                        try:
                            trash_drive_folder(created_folder_id)
                        except Exception:
                            pass
                    st.error(f"❌ Помилка при збереженні замовлення: {e}")


def render_new_order_view(selected_sheet_id, drive_folder_id, author: str = ""):
    st.subheader("➕ Створення нового замовлення")

    if st.session_state.get("order_success_msg"):
        st.success(st.session_state.order_success_msg)
        st.balloons()
        st.session_state.order_success_msg = ""

    all_orders_records = get_orders_data(selected_sheet_id, "Orders") or []
    sync_order_pickers_state(None, key_suffix="new", force=False)
    render_order_form(
        selected_sheet_id=selected_sheet_id,
        drive_folder_id=drive_folder_id,
        order_data_to_edit=None,
        key_suffix="new",
        all_orders_records=all_orders_records,
        author=author,
    )
