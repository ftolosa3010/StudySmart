"""StudySmart · Aplicación inteligente para la gestión y planificación del estudio.

Punto de entrada de Streamlit: prepara la base de datos, muestra el acceso
(registro o inicio de sesión) y, con sesión iniciada, el menú lateral con las
secciones de la aplicación.
"""

from __future__ import annotations

import streamlit as st

import auth
import ui
from database import ValidationError, init_db, update_daily_available_minutes
from demo_data import load_demo_data

st.set_page_config(
    page_title="StudySmart",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()
ui.inject_styles()

PAGES = (
    st.Page("pages/1_Dashboard.py", title="Dashboard", icon="🏠", default=True),
    st.Page("pages/2_Asignaturas.py", title="Asignaturas", icon="📚"),
    st.Page("pages/3_Tareas.py", title="Tareas", icon="✅"),
    st.Page("pages/4_Calendario.py", title="Calendario", icon="🗓️"),
    st.Page("pages/5_Sesiones_de_estudio.py", title="Sesiones de estudio", icon="⏱️"),
    st.Page("pages/6_Estadisticas.py", title="Estadísticas", icon="📊"),
    st.Page("pages/7_Recomendaciones.py", title="Recomendaciones", icon="💡"),
)


def show_auth_screen() -> None:
    """Pantalla de acceso: iniciar sesión o crear una cuenta."""
    _, center, _ = st.columns([1, 1.4, 1])
    with center:
        st.markdown(
            "<h1 style='text-align:center;margin-bottom:.2rem;'>🎓 StudySmart</h1>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<p style='text-align:center;color:#475569;margin-bottom:1.5rem;'>"
            "Organiza tus asignaturas, tareas y sesiones de estudio con "
            "recomendaciones inteligentes.</p>",
            unsafe_allow_html=True,
        )

        tab_login, tab_register = st.tabs(["Iniciar sesión", "Crear cuenta"])
        with tab_login:
            with st.form("login_form"):
                username = st.text_input("Usuario", autocomplete="username")
                password = st.text_input(
                    "Contraseña", type="password", autocomplete="current-password"
                )
                submitted = st.form_submit_button("Entrar", type="primary", width="stretch")
            if submitted:
                user = auth.authenticate(username, password)
                if user is None:
                    st.error("Usuario o contraseña incorrectos.")
                else:
                    auth.login_user(user)
                    st.rerun()

        with tab_register:
            with st.form("register_form"):
                new_username = st.text_input(
                    "Usuario",
                    help="Entre 3 y 50 caracteres: letras, números y los signos . _ - @",
                    autocomplete="username",
                )
                new_password = st.text_input(
                    "Contraseña",
                    type="password",
                    help=f"Mínimo {auth.MIN_PASSWORD_LENGTH} caracteres.",
                    autocomplete="new-password",
                )
                confirm = st.text_input(
                    "Repite la contraseña", type="password", autocomplete="new-password"
                )
                demo = st.checkbox(
                    "Cargar datos de demostración",
                    help="Crea asignaturas, tareas y sesiones de ejemplo con fechas relativas a hoy.",
                )
                submitted = st.form_submit_button("Crear cuenta", type="primary", width="stretch")
            if submitted:
                try:
                    user = auth.register_user(new_username, new_password, confirm)
                    if demo:
                        load_demo_data(user["id"])
                except ValidationError as exc:
                    st.error(str(exc))
                else:
                    auth.login_user(user)
                    st.rerun()


def _save_daily_minutes() -> None:
    try:
        update_daily_available_minutes(
            st.session_state["user_id"], st.session_state["daily_minutes"]
        )
    except ValidationError as exc:
        ui.set_flash(str(exc), "error")
    else:
        ui.set_flash("Tiempo disponible actualizado.")


def show_sidebar(user: dict) -> None:
    """Datos de la sesión, tiempo disponible y cierre de sesión."""
    with st.sidebar:
        st.divider()
        st.caption(f"Sesión iniciada como **{user['username']}**")
        st.number_input(
            "Tiempo disponible al día (min)",
            min_value=15,
            max_value=1440,
            value=int(user["daily_available_minutes"]),
            step=15,
            key="daily_minutes",
            on_change=_save_daily_minutes,
            help=(
                "Se usa para estimar el riesgo de retraso y para proponer el plan de estudio. "
                "Cambiarlo actualiza las recomendaciones al instante."
            ),
        )
        st.button(
            "Cerrar sesión",
            icon="🚪",
            on_click=auth.logout_user,
            width="stretch",
        )


user = auth.current_user()
if user is None:
    # Sin sesión no se muestra ningún menú: se oculta el panel lateral, que es
    # donde Streamlit añade el listado automático de la carpeta pages/.
    ui.hide_sidebar()
    show_auth_screen()
    st.stop()

with st.sidebar:
    st.markdown("### 🎓 StudySmart")

navigation = st.navigation(PAGES, expanded=True)
show_sidebar(user)
navigation.run()
