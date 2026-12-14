import streamlit as st
from utils.auth_service import authenticate_user
from views.admin_other import collect_other_orders, render_admin_other_view
from views.contacts_manager import render_contacts_view
from views.dates import render_dates_view, render_deadlines_view
from utils.sheets_service import get_orders_data
from views.manager_orders import render_manager_orders_view
from views.new_order import render_new_order_view

st.set_page_config(
    page_title="Motia Furniture CRM", page_icon="🪑", layout="wide"
)


# --- Візуальна тема: спокійні теплі тони, бірюзовий акцент бренду ---
st.markdown(
    """
    <style>
    .stApp { background: #F7F5F0; }
    section[data-testid="stSidebar"] { background: #123B36; }
    section[data-testid="stSidebar"] * { color: #EAF3F0 !important; }
    /* Поле селекта лишається білим, тому текст у ньому темний. */
    section[data-testid="stSidebar"] div[data-testid="stSelectbox"] div[data-baseweb="select"] *,
    section[data-testid="stSidebar"] div[data-testid="stSelectbox"] input {
        color: #123B36 !important;
        -webkit-text-fill-color: #123B36 !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stSelectbox"] svg {
        fill: #123B36 !important;
    }
    section[data-testid="stSidebar"] code {
        background: #1B4A43 !important; color: #BFE3DA !important;
    }
    section[data-testid="stSidebar"] .stButton > button {
        background: #1B4A43; color: #EAF3F0; border-color: #2E6B61;
    }
    section[data-testid="stSidebar"] .stButton > button:hover {
        background: #256257; color: #FFFFFF;
    }
    section[data-testid="stSidebar"] div[data-testid="stAlert"] {
        background: #FFF3D6;
    }
    section[data-testid="stSidebar"] div[data-testid="stAlert"] * {
        color: #6B4E00 !important;
    }
    h1 { color: #123B36; letter-spacing: .2px; }
    h2, h3 { color: #17544C; }
    div[data-testid="stExpander"] {
        background: #FFFFFF; border: 1px solid #DCE5DF; border-radius: 12px;
    }
    div[data-testid="stDataFrame"] {
        background: #FFFFFF; border: 1px solid #DCE5DF; border-radius: 12px;
        overflow: hidden;
    }
    .stButton > button {
        border-radius: 10px; border: 1px solid #0F766E;
        background: #FFFFFF; color: #0F766E; font-weight: 600;
    }
    .stButton > button:hover { background: #E6F2EF; border-color: #0B5A53; color: #0B5A53; }
    .stButton > button[kind="primary"] { background: #0F766E; color: #FFFFFF; }
    .stButton > button[kind="primary"]:hover { background: #0B5A53; color: #FFFFFF; }
    div[data-baseweb="input"] > div, div[data-baseweb="select"] > div,
    div[data-baseweb="textarea"] > div {
        border-radius: 10px; background: #FFFFFF;
    }
    div[data-testid="stAlert"] { border-radius: 12px; }
    hr { border-color: #DCE5DF; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🪑 Система управління замовленнями")

# 1. Перевірка нативної авторизації Streamlit
if not st.user.is_logged_in:
    st.subheader("🔑 Будь ласка, увійдіть за допомогою Google-акаунта")
    st.info("Доступ мають лише користувачі, зареєстровані в Master_Config.")
    st.button("🔑 Увійти через Google", on_click=st.login)
    st.stop()

# 2. Отримуємо підтверджену пошту Google
google_email = st.user.email
user_name = st.user.name or google_email

# 3. Перевіряємо пошту в Master_Config
profile = authenticate_user(google_email)

if not profile:
    st.error(
        f"⛔ Пошту (`{google_email}`) не знайдено в Master_Config або акаунт неактивний."
    )
    st.info("💡 Зверніться до адміністратора для отримання доступу.")
    st.button("🚪 Вийти з акаунта", on_click=st.logout)
    st.stop()

# --- ОСНОВНИЙ ІНТЕРФЕЙС CRM (ПІСЛЯ ВХОДУ) ---
st.sidebar.write(
    f"👤 **{user_name}**\n\n✉️ `{google_email}`\n\nРоль: `{profile['role']}`"
)
st.sidebar.button("🚪 Вийти з акаунта", on_click=st.logout)

st.sidebar.markdown("---")

# --- СЕЛЕКТОР БАЗ ДАНИХ ---
db_options = profile.get("available_databases", {})

if not db_options:
    st.warning(
        "⚠️ Для вашого акаунта не прописано жодної доступної бази даних у Master_Config."
    )
    st.info("💡 Зверніться до адміністратора для налаштування доступу.")
else:
    if len(db_options) > 1:
        selected_db_name = st.sidebar.selectbox(
            "📂 Оберіть базу даних:", list(db_options.keys())
        )
    else:
        selected_db_name = list(db_options.keys())[0]
        st.sidebar.info(f"📂 Активна база:\n\n**{selected_db_name}**")

    selected_db_info = db_options[selected_db_name]
    selected_sheet_id = selected_db_info.get("sheet_id", "")
    drive_folder_id = selected_db_info.get("drive_folder_id", "")

    # Якщо перейшли за посиланням з ?edit_order=ORD-...
    qp_order_id = str(st.query_params.get("edit_order", "")).strip()
    if qp_order_id and st.session_state.get("edit_order_id") != qp_order_id:
        st.session_state.edit_order_id = qp_order_id
        st.session_state.nav_menu = "📋 Актуальні замовлення"

    menu_options = ["📋 Актуальні замовлення", "➕ Нове замовлення", "📅 Календар дат", "⏰ Дедлайни", "👥 Контакти"]
    is_admin = profile.get("role") == "admin"
    if is_admin:
        menu_options.append("🗂 Адмін: «Інше»")
        # Нагадування адміністратору при кожному вході, доки є «Інше».
        try:
            other_count = len(collect_other_orders(db_options))
        except Exception:
            other_count = 0
        if other_count:
            st.sidebar.warning(
                f"🗂 Замовлень із локацією «Інше»: {other_count}. "
                "Створіть відсутні папки на Drive."
            )
    # Для всіх користувачів: нові замовлення поточної бази потребують опрацювання.
    try:
        new_count = sum(
            1 for o in (get_orders_data(selected_sheet_id, "Orders") or [])
            if str(o.get("Поточний статус", "")).strip() == "Нове замовлення"
        )
    except Exception:
        new_count = 0
    if new_count:
        st.sidebar.info(
            f"🆕 Нових замовлень, що потребують опрацювання: {new_count}."
        )
    default_idx = 0
    if st.session_state.get("nav_menu") in menu_options:
        default_idx = menu_options.index(st.session_state["nav_menu"])

    menu = st.sidebar.radio(
        "Навігація",
        menu_options,
        index=default_idx,
        key="sidebar_nav_radio",
    )
    st.session_state.nav_menu = menu

    st.markdown(f"### Поточний напрямок: **{selected_db_name}**")

    # --- МЕНЮ ТА РОУТИНГ ---
    if menu == "📋 Актуальні замовлення":
        render_manager_orders_view(selected_sheet_id, drive_folder_id, author=f"{user_name} <{google_email}>")

    elif menu == "➕ Нове замовлення":
        render_new_order_view(selected_sheet_id, drive_folder_id, author=f"{user_name} <{google_email}>")

    elif menu == "📅 Календар дат":
        render_dates_view(selected_sheet_id, author=f"{user_name} <{google_email}>")

    elif menu == "⏰ Дедлайни":
        render_deadlines_view(selected_sheet_id, author=f"{user_name} <{google_email}>")

    elif menu == "👥 Контакти":
        render_contacts_view(selected_sheet_id)

    elif menu == "🗂 Адмін: «Інше»" and is_admin:
        render_admin_other_view(db_options)
