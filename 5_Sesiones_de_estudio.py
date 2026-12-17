"""Sesiones de estudio: registro manual del tiempo dedicado a cada asignatura."""

from __future__ import annotations

from datetime import date

import streamlit as st

import auth
import ui
from ai_recommender import format_minutes
from analytics import minutes_this_week
from database import (
    MAX_SESSION_MINUTES,
    ValidationError,
    create_session,
    delete_session,
    list_sessions,
    list_subjects,
    list_tasks,
)

SESSION_KEYS = ("session_date", "session_minutes", "session_task", "session_notes")
MAX_SESSIONS_SHOWN = 50


def _clear_session_form() -> None:
    for key in SESSION_KEYS:
        st.session_state.pop(key, None)


user = auth.require_login()
user_id = user["id"]
today = date.today()

ui.page_header("Sesiones de estudio", "Registra el tiempo real que dedicas a cada asignatura.")
ui.show_flash()

subjects = list_subjects(user_id)
if not subjects:
    st.info("Primero crea al menos una asignatura para poder registrar sesiones.", icon="📚")
    if st.button("Ir a Asignaturas", type="primary"):
        st.switch_page("pages/2_Asignaturas.py")
    st.stop()

tasks = list_tasks(user_id)
sessions = list_sessions(user_id)
subject_ids = [subject["id"] for subject in subjects]
subject_names = {subject["id"]: subject["name"] for subject in subjects}

# --------------------------------------------------------------------------- #
# Formulario de registro
# --------------------------------------------------------------------------- #

with st.container(border=True):
    st.subheader("Registrar sesión")
    subject_id = st.selectbox(
        "Asignatura *",
        options=subject_ids,
        format_func=lambda value: subject_names[value],
        key="session_subject",
    )
    if st.session_state.get("session_subject_prev") != subject_id:
        # Al cambiar de asignatura, la tarea relacionada debe volver a elegirse.
        st.session_state.pop("session_task", None)
        st.session_state["session_subject_prev"] = subject_id

    subject_tasks = sorted(
        (task for task in tasks if task["subject_id"] == subject_id),
        key=lambda task: (task["status"] == "completada", task["due_date"], task["id"]),
    )
    task_labels = {
        task["id"]: f"{task['title']} ({ui.STATUS_LABELS[task['status']].lower()})"
        for task in subject_tasks
    }

    with st.form("session_form"):
        left, right = st.columns(2)
        session_date = left.date_input(
            "Fecha de la sesión *",
            value=today,
            max_value=today,
            format="DD/MM/YYYY",
            key="session_date",
            help="No se pueden registrar sesiones con fecha futura.",
        )
        duration = left.number_input(
            "Duración (min) *",
            min_value=1,
            max_value=MAX_SESSION_MINUTES,
            value=60,
            step=5,
            key="session_minutes",
        )
        task_id = right.selectbox(
            "Tarea relacionada (opcional)",
            options=[None, *[task["id"] for task in subject_tasks]],
            format_func=lambda value: "Sin tarea relacionada" if value is None else task_labels[value],
            key="session_task",
        )
        notes = right.text_area("Notas (opcional)", max_chars=1000, height=80, key="session_notes")
        save = st.form_submit_button("Guardar sesión", type="primary")

    if save:
        try:
            create_session(
                user_id,
                subject_id=subject_id,
                session_date=session_date,
                duration_minutes=duration,
                task_id=task_id,
                notes=notes,
            )
        except ValidationError as exc:
            st.error(str(exc))
        else:
            _clear_session_form()
            ui.set_flash("Sesión registrada.")
            st.rerun()

# --------------------------------------------------------------------------- #
# Listado de sesiones
# --------------------------------------------------------------------------- #

st.subheader("Sesiones registradas")
if not sessions:
    st.info("Todavía no has registrado ninguna sesión. Usa el formulario para añadir la primera.")
    st.stop()

total_minutes = sum(session["duration_minutes"] for session in sessions)
card1, card2, card3 = st.columns(3)
card1.metric("Tiempo total", format_minutes(total_minutes), border=True)
card2.metric("Esta semana", format_minutes(minutes_this_week(sessions, today)), border=True)
card3.metric("Sesiones", len(sessions), border=True)
st.caption("Las sesiones más recientes aparecen primero.")

for session in sessions[:MAX_SESSIONS_SHOWN]:
    session_id = session["id"]
    confirming = st.session_state.get("confirm_delete_session") == session_id
    task_text = f" · Tarea: «{ui.escape(session['task_title'])}»" if session["task_title"] else ""
    header = (
        f'<div class="ss-title">{format_minutes(session["duration_minutes"])} · '
        f'{ui.escape(session["subject_name"])}</div>'
        f'<div class="ss-badges">'
        f'{ui.subject_chip(session["subject_name"], session["subject_color"])}</div>'
        f'<div class="ss-meta">📅 {ui.format_date(session["session_date"])}{task_text}</div>'
    )
    with st.container(border=True):
        st.markdown(header, unsafe_allow_html=True)
        if session["notes"]:
            st.caption(session["notes"])
        if confirming:
            st.warning("¿Eliminar esta sesión de estudio? Esta acción no se puede deshacer.")
            col1, col2, _ = st.columns([1, 1, 3])
            if col1.button("Sí, eliminar", key=f"confirm_delete_session_{session_id}", type="primary"):
                try:
                    delete_session(user_id, session_id)
                except ValidationError as exc:
                    st.error(str(exc))
                else:
                    st.session_state.pop("confirm_delete_session", None)
                    ui.set_flash("Sesión eliminada.")
                    st.rerun()
            if col2.button("Cancelar", key=f"cancel_delete_session_{session_id}"):
                st.session_state.pop("confirm_delete_session", None)
                st.rerun()
        else:
            if st.button("🗑️ Eliminar", key=f"delete_session_{session_id}"):
                st.session_state["confirm_delete_session"] = session_id
                st.rerun()

if len(sessions) > MAX_SESSIONS_SHOWN:
    st.caption(f"Se muestran las {MAX_SESSIONS_SHOWN} sesiones más recientes de {len(sessions)}.")
