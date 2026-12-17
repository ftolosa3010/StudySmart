"""Tareas, trabajos y exámenes: crear, editar, completar, filtrar y eliminar."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import streamlit as st

import auth
import ui
from ai_recommender import TaskAnalysis, analyze_task
from database import (
    DIFFICULTY_LEVELS,
    MAX_ESTIMATED_MINUTES,
    TASK_STATUSES,
    TASK_TYPES,
    ValidationError,
    create_task,
    delete_task,
    list_subjects,
    list_tasks,
    set_task_status,
    update_task,
)

# Tiempo estimado que se sugiere al crear una tarea según su dificultad.
SUGGESTED_MINUTES = {"baja": 45, "media": 90, "alta": 180}

PRIORITY_OPTIONS = ("auto", "baja", "media", "alta")
PRIORITY_OPTION_LABELS = {
    "auto": "Automática (calculada)",
    "baja": "Baja",
    "media": "Media",
    "alta": "Alta",
}
STATUS_FILTERS = ("todos", "pendientes", "pendiente", "en_progreso", "completada", "atrasadas")
STATUS_FILTER_LABELS = {
    "todos": "Todos",
    "pendientes": "Sin completar",
    "pendiente": "Pendiente",
    "en_progreso": "En progreso",
    "completada": "Completada",
    "atrasadas": "Atrasadas",
}
PROXIMITY_FILTERS = ("todas", "hoy", "7", "30", "vencidas")
PROXIMITY_LABELS = {
    "todas": "Todas",
    "hoy": "Vencen hoy",
    "7": "Próximos 7 días",
    "30": "Próximos 30 días",
    "vencidas": "Atrasadas",
}
SORT_OPTIONS = ("fecha", "prioridad", "asignatura", "tipo", "estado")
SORT_LABELS = {
    "fecha": "Fecha límite",
    "prioridad": "Prioridad",
    "asignatura": "Asignatura",
    "tipo": "Tipo",
    "estado": "Estado",
}
TYPE_ORDER = {"examen": 0, "trabajo": 1, "tarea": 2, "otro": 3}
STATUS_ORDER = {"pendiente": 0, "en_progreso": 1, "completada": 2}

NEW_TASK_KEYS = (
    "new_title",
    "new_subject",
    "new_type",
    "new_due",
    "new_minutes",
    "new_status",
    "new_priority",
    "new_description",
    "new_difficulty",
)


def _clear_new_task() -> None:
    for key in NEW_TASK_KEYS:
        st.session_state.pop(key, None)
    st.session_state["show_new_task_form"] = False


def _matches_filters(
    task: dict[str, Any],
    analysis: TaskAnalysis,
    *,
    subject: Any,
    status: str,
    task_type: str,
    proximity: str,
) -> bool:
    if subject != "todas" and task["subject_id"] != subject:
        return False
    if task_type != "todos" and task["task_type"] != task_type:
        return False
    pending = task["status"] != "completada"
    overdue = pending and analysis.days_left < 0
    if status == "pendientes" and not pending:
        return False
    if status in ("pendiente", "en_progreso", "completada") and task["status"] != status:
        return False
    if status == "atrasadas" and not overdue:
        return False
    if proximity == "hoy" and not (pending and analysis.days_left == 0):
        return False
    if proximity == "7" and not (pending and 0 <= analysis.days_left <= 7):
        return False
    if proximity == "30" and not (pending and 0 <= analysis.days_left <= 30):
        return False
    if proximity == "vencidas" and not overdue:
        return False
    return True


def _sort_key(task: dict[str, Any], analysis: TaskAnalysis, sort_by: str) -> tuple:
    completed = task["status"] == "completada"
    if sort_by == "prioridad":
        return (completed, not analysis.overdue, -analysis.score, task["due_date"], task["id"])
    if sort_by == "asignatura":
        return (task["subject_name"].lower(), task["due_date"], task["id"])
    if sort_by == "tipo":
        return (TYPE_ORDER.get(task["task_type"], 9), task["due_date"], task["id"])
    if sort_by == "estado":
        return (STATUS_ORDER.get(task["status"], 9), task["due_date"], task["id"])
    return (completed, task["due_date"], task["id"])


user = auth.require_login()
user_id = user["id"]
today = date.today()

ui.page_header(
    "Tareas, trabajos y exámenes",
    "Crea tus actividades, filtra las que te interesan y cambia su estado.",
)
ui.show_flash()

subjects = list_subjects(user_id)
tasks = list_tasks(user_id)

if not subjects:
    st.info("Primero crea al menos una asignatura para poder registrar tareas.", icon="📚")
    if st.button("Ir a Asignaturas", type="primary"):
        st.switch_page("pages/2_Asignaturas.py")
    st.stop()

subject_ids = [subject["id"] for subject in subjects]
subject_names = {subject["id"]: subject["name"] for subject in subjects}
analyses = {task["id"]: analyze_task(task, today) for task in tasks}

# --------------------------------------------------------------------------- #
# Nueva tarea
# --------------------------------------------------------------------------- #

if st.button("➕ Nueva tarea", type="primary"):
    st.session_state["show_new_task_form"] = True
    st.rerun()

if st.session_state.get("show_new_task_form"):
    with st.container(border=True):
        st.subheader("Nueva tarea")
        difficulty = st.selectbox(
            "Dificultad *",
            options=list(DIFFICULTY_LEVELS),
            index=1,
            format_func=str.capitalize,
            key="new_difficulty",
            help="El tiempo estimado se sugiere según la dificultad; puedes cambiarlo.",
        )
        # Mientras el usuario no escriba otro valor, el tiempo sugerido sigue a la dificultad.
        if st.session_state.get("new_minutes") in SUGGESTED_MINUTES.values():
            del st.session_state["new_minutes"]

        with st.form("new_task_form"):
            left, right = st.columns(2)
            left.text_input("Título *", max_chars=200, key="new_title")
            left.selectbox(
                "Asignatura *",
                options=subject_ids,
                format_func=lambda subject_id: subject_names[subject_id],
                key="new_subject",
            )
            left.selectbox(
                "Tipo *",
                options=list(TASK_TYPES),
                format_func=lambda task_type: ui.TYPE_LABELS[task_type],
                key="new_type",
            )
            left.date_input(
                "Fecha límite *",
                value=today + timedelta(days=7),
                format="DD/MM/YYYY",
                key="new_due",
            )
            right.number_input(
                "Tiempo estimado (min) *",
                min_value=1,
                max_value=MAX_ESTIMATED_MINUTES,
                value=SUGGESTED_MINUTES[difficulty],
                step=5,
                key="new_minutes",
                help="Minutos que necesitas para completarla.",
            )
            right.selectbox(
                "Estado *",
                options=list(TASK_STATUSES),
                format_func=lambda status: ui.STATUS_LABELS[status],
                key="new_status",
            )
            right.selectbox(
                "Prioridad",
                options=list(PRIORITY_OPTIONS),
                format_func=lambda priority: PRIORITY_OPTION_LABELS[priority],
                key="new_priority",
                help=(
                    "Se calcula automáticamente según urgencia, dificultad y esfuerzo. "
                    "Elige una opción si prefieres ajustarla a mano."
                ),
            )
            st.text_area("Descripción", max_chars=2000, height=80, key="new_description")
            col1, col2, _ = st.columns([1, 1, 3])
            save = col1.form_submit_button("Guardar", type="primary")
            cancel = col2.form_submit_button("Cancelar")

        if save:
            try:
                create_task(
                    user_id,
                    subject_id=st.session_state["new_subject"],
                    title=st.session_state["new_title"],
                    task_type=st.session_state["new_type"],
                    due_date=st.session_state["new_due"],
                    difficulty=difficulty,
                    estimated_minutes=st.session_state["new_minutes"],
                    status=st.session_state["new_status"],
                    priority_override=st.session_state["new_priority"],
                    description=st.session_state["new_description"],
                )
            except ValidationError as exc:
                st.error(str(exc))
            else:
                _clear_new_task()
                ui.set_flash("Tarea creada.")
                st.rerun()
        elif cancel:
            _clear_new_task()
            st.rerun()

# --------------------------------------------------------------------------- #
# Filtros y orden
# --------------------------------------------------------------------------- #

with st.container(border=True):
    f1, f2, f3, f4, f5 = st.columns(5)
    filter_subject = f1.selectbox(
        "Asignatura",
        options=["todas", *subject_ids],
        format_func=lambda value: "Todas" if value == "todas" else subject_names[value],
        key="filter_subject",
    )
    filter_status = f2.selectbox(
        "Estado",
        options=list(STATUS_FILTERS),
        format_func=lambda value: STATUS_FILTER_LABELS[value],
        key="filter_status",
    )
    filter_type = f3.selectbox(
        "Tipo",
        options=["todos", *TASK_TYPES],
        format_func=lambda value: "Todos" if value == "todos" else ui.TYPE_LABELS[value],
        key="filter_type",
    )
    filter_proximity = f4.selectbox(
        "Proximidad",
        options=list(PROXIMITY_FILTERS),
        format_func=lambda value: PROXIMITY_LABELS[value],
        key="filter_proximity",
    )
    sort_by = f5.selectbox(
        "Ordenar por",
        options=list(SORT_OPTIONS),
        format_func=lambda value: SORT_LABELS[value],
        key="filter_sort",
    )

visible = [
    task
    for task in tasks
    if _matches_filters(
        task,
        analyses[task["id"]],
        subject=filter_subject,
        status=filter_status,
        task_type=filter_type,
        proximity=filter_proximity,
    )
]
visible.sort(key=lambda task: _sort_key(task, analyses[task["id"]], sort_by))

st.caption(f"Mostrando {len(visible)} de {len(tasks)} actividades.")

# --------------------------------------------------------------------------- #
# Listado
# --------------------------------------------------------------------------- #

if not visible:
    st.info("No hay actividades que coincidan con los filtros seleccionados.")
    st.stop()

for task in visible:
    task_id = task["id"]
    analysis = analyses[task_id]
    editing = st.session_state.get("editing_task") == task_id
    confirming = st.session_state.get("confirm_delete_task") == task_id

    with st.container(border=True):
        if editing:
            with st.form(f"edit_task_form_{task_id}"):
                left, right = st.columns(2)
                left.text_input(
                    "Título *", value=task["title"], max_chars=200, key=f"edit_title_{task_id}"
                )
                left.selectbox(
                    "Asignatura *",
                    options=subject_ids,
                    index=subject_ids.index(task["subject_id"]),
                    format_func=lambda subject_id: subject_names[subject_id],
                    key=f"edit_subject_{task_id}",
                )
                left.selectbox(
                    "Tipo *",
                    options=list(TASK_TYPES),
                    index=list(TASK_TYPES).index(task["task_type"]),
                    format_func=lambda task_type: ui.TYPE_LABELS[task_type],
                    key=f"edit_type_{task_id}",
                )
                left.date_input(
                    "Fecha límite *",
                    value=task["due_date"],
                    format="DD/MM/YYYY",
                    key=f"edit_due_{task_id}",
                )
                right.selectbox(
                    "Dificultad *",
                    options=list(DIFFICULTY_LEVELS),
                    index=list(DIFFICULTY_LEVELS).index(task["difficulty"]),
                    format_func=str.capitalize,
                    key=f"edit_difficulty_{task_id}",
                )
                right.number_input(
                    "Tiempo estimado (min) *",
                    min_value=1,
                    max_value=MAX_ESTIMATED_MINUTES,
                    value=task["estimated_minutes"],
                    step=5,
                    key=f"edit_minutes_{task_id}",
                )
                right.selectbox(
                    "Estado *",
                    options=list(TASK_STATUSES),
                    index=list(TASK_STATUSES).index(task["status"]),
                    format_func=lambda status: ui.STATUS_LABELS[status],
                    key=f"edit_status_{task_id}",
                )
                right.selectbox(
                    "Prioridad",
                    options=list(PRIORITY_OPTIONS),
                    index=list(PRIORITY_OPTIONS).index(task["priority_override"] or "auto"),
                    format_func=lambda priority: PRIORITY_OPTION_LABELS[priority],
                    key=f"edit_priority_{task_id}",
                    help="Se calcula automáticamente; cámbiala solo si quieres ajustarla a mano.",
                )
                st.text_area(
                    "Descripción",
                    value=task["description"] or "",
                    max_chars=2000,
                    height=80,
                    key=f"edit_description_{task_id}",
                )
                col1, col2, _ = st.columns([1, 1, 3])
                save = col1.form_submit_button("Guardar cambios", type="primary")
                cancel = col2.form_submit_button("Cancelar")
            if save:
                try:
                    update_task(
                        user_id,
                        task_id,
                        subject_id=st.session_state[f"edit_subject_{task_id}"],
                        title=st.session_state[f"edit_title_{task_id}"],
                        task_type=st.session_state[f"edit_type_{task_id}"],
                        due_date=st.session_state[f"edit_due_{task_id}"],
                        difficulty=st.session_state[f"edit_difficulty_{task_id}"],
                        estimated_minutes=st.session_state[f"edit_minutes_{task_id}"],
                        status=st.session_state[f"edit_status_{task_id}"],
                        priority_override=st.session_state[f"edit_priority_{task_id}"],
                        description=st.session_state[f"edit_description_{task_id}"],
                    )
                except ValidationError as exc:
                    st.error(str(exc))
                else:
                    st.session_state.pop("editing_task", None)
                    ui.set_flash("Tarea actualizada.")
                    st.rerun()
            elif cancel:
                st.session_state.pop("editing_task", None)
                st.rerun()
            continue

        st.markdown(ui.task_header_html(task, analysis), unsafe_allow_html=True)
        if task["description"]:
            st.caption(task["description"])

        if confirming:
            st.warning(
                f"¿Eliminar «{task['title']}»? Las sesiones de estudio registradas se "
                "conservan, pero dejarán de estar vinculadas a esta tarea."
            )
            col1, col2, _ = st.columns([1, 1, 3])
            if col1.button(
                "Sí, eliminar", key=f"confirm_delete_task_{task_id}", type="primary"
            ):
                try:
                    delete_task(user_id, task_id)
                except ValidationError as exc:
                    st.error(str(exc))
                else:
                    st.session_state.pop("confirm_delete_task", None)
                    ui.set_flash("Tarea eliminada.")
                    st.rerun()
            if col2.button("Cancelar", key=f"cancel_delete_task_{task_id}"):
                st.session_state.pop("confirm_delete_task", None)
                st.rerun()
            continue

        status_actions: list[tuple[str, str, str]] = []
        if task["status"] == "pendiente":
            status_actions.append(("▶ Empezar", "en_progreso", "Tarea en progreso."))
        if task["status"] != "completada":
            status_actions.append(("✓ Completar", "completada", "Tarea completada."))
        else:
            status_actions.append(("↩ Reabrir", "pendiente", "Tarea reabierta."))

        columns = st.columns([1, 1, 1, 1, 2])
        for column, (label, new_status, message) in zip(columns, status_actions):
            if column.button(
                label, key=f"task_status_{task_id}_{new_status}", width="stretch"
            ):
                try:
                    set_task_status(user_id, task_id, new_status)
                except ValidationError as exc:
                    st.error(str(exc))
                else:
                    ui.set_flash(message)
                    st.rerun()
        if columns[2].button("✏️ Editar", key=f"edit_task_{task_id}", width="stretch"):
            st.session_state["editing_task"] = task_id
            st.rerun()
        if columns[3].button("🗑️ Eliminar", key=f"delete_task_{task_id}", width="stretch"):
            st.session_state["confirm_delete_task"] = task_id
            st.rerun()
