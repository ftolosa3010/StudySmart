"""Asignaturas: crear, editar, consultar y eliminar."""

from __future__ import annotations

import streamlit as st

import auth
import ui
from ai_recommender import format_minutes
from database import (
    ValidationError,
    count_subject_dependencies,
    create_subject,
    delete_subject,
    list_subjects,
    update_subject,
)

NEW_SUBJECT_KEYS = (
    "new_subject_name",
    "new_subject_color",
    "new_subject_description",
)


def _clear_new_subject() -> None:
    for key in NEW_SUBJECT_KEYS:
        st.session_state.pop(key, None)
    st.session_state["show_new_subject"] = False


def _subject_header(subject: dict) -> str:
    color = subject["color"] if ui.is_valid_color(subject["color"]) else ui.DEFAULT_SUBJECT_COLOR
    description = ui.escape(subject["description"]) if subject["description"] else "Sin descripción"
    return (
        f'<div class="ss-title"><span class="ss-dot" style="background:{color};'
        f'margin-right:.5rem;"></span>{ui.escape(subject["name"])}</div>'
        f'<div class="ss-meta">{description}</div>'
        f'<div class="ss-meta">📌 {subject["pending_count"]} tareas pendientes de '
        f'{subject["task_count"]} · ⏱ {format_minutes(subject["studied_minutes"])} estudiados</div>'
    )


user = auth.require_login()
user_id = user["id"]

ui.page_header("Asignaturas", "Crea tus asignaturas, dales un color y consulta su carga.")
ui.show_flash()

subjects = list_subjects(user_id)

if st.button("➕ Nueva asignatura", type="primary"):
    st.session_state["show_new_subject"] = True
    st.rerun()

if st.session_state.get("show_new_subject"):
    with st.container(border=True):
        st.subheader("Nueva asignatura")
        with st.form("new_subject_form"):
            name = st.text_input("Nombre *", max_chars=80, key="new_subject_name")
            color = st.color_picker(
                "Color identificativo",
                value=ui.DEFAULT_SUBJECT_COLOR,
                key="new_subject_color",
            )
            description = st.text_area(
                "Descripción o notas", max_chars=500, height=80, key="new_subject_description"
            )
            col1, col2, _ = st.columns([1, 1, 3])
            save = col1.form_submit_button("Guardar", type="primary")
            cancel = col2.form_submit_button("Cancelar")
        if save:
            try:
                create_subject(user_id, name, color, description)
            except ValidationError as exc:
                st.error(str(exc))
            else:
                _clear_new_subject()
                ui.set_flash("Asignatura creada.")
                st.rerun()
        elif cancel:
            _clear_new_subject()
            st.rerun()

if not subjects:
    st.info("Todavía no tienes asignaturas. Crea la primera con el botón superior.")
else:
    for subject in subjects:
        subject_id = subject["id"]
        editing = st.session_state.get("editing_subject") == subject_id
        confirming = st.session_state.get("confirm_delete_subject") == subject_id

        with st.container(border=True):
            if editing:
                with st.form(f"edit_subject_form_{subject_id}"):
                    name = st.text_input(
                        "Nombre *",
                        value=subject["name"],
                        max_chars=80,
                        key=f"edit_subject_name_{subject_id}",
                    )
                    color = st.color_picker(
                        "Color identificativo",
                        value=subject["color"] or ui.DEFAULT_SUBJECT_COLOR,
                        key=f"edit_subject_color_{subject_id}",
                    )
                    description = st.text_area(
                        "Descripción o notas",
                        value=subject["description"] or "",
                        max_chars=500,
                        height=80,
                        key=f"edit_subject_description_{subject_id}",
                    )
                    col1, col2, _ = st.columns([1, 1, 3])
                    save = col1.form_submit_button("Guardar cambios", type="primary")
                    cancel = col2.form_submit_button("Cancelar")
                if save:
                    try:
                        update_subject(user_id, subject_id, name, color, description)
                    except ValidationError as exc:
                        st.error(str(exc))
                    else:
                        st.session_state.pop("editing_subject", None)
                        ui.set_flash("Asignatura actualizada.")
                        st.rerun()
                elif cancel:
                    st.session_state.pop("editing_subject", None)
                    st.rerun()
                continue

            st.markdown(_subject_header(subject), unsafe_allow_html=True)

            if confirming:
                dependencies = count_subject_dependencies(user_id, subject_id)
                st.warning(
                    f"¿Eliminar «{subject['name']}»? También se borrarán "
                    f"{dependencies['tasks']} tareas y {dependencies['sessions']} sesiones de "
                    "estudio asociadas. Esta acción no se puede deshacer."
                )
                col1, col2, _ = st.columns([1, 1, 3])
                if col1.button(
                    "Sí, eliminar", key=f"confirm_delete_subject_{subject_id}", type="primary"
                ):
                    try:
                        delete_subject(user_id, subject_id)
                    except ValidationError as exc:
                        st.error(str(exc))
                    else:
                        st.session_state.pop("confirm_delete_subject", None)
                        ui.set_flash("Asignatura eliminada.")
                        st.rerun()
                if col2.button("Cancelar", key=f"cancel_delete_subject_{subject_id}"):
                    st.session_state.pop("confirm_delete_subject", None)
                    st.rerun()
            else:
                col1, col2, _ = st.columns([1, 1, 4])
                if col1.button("✏️ Editar", key=f"edit_subject_{subject_id}", width="stretch"):
                    st.session_state["editing_subject"] = subject_id
                    st.rerun()
                if col2.button("🗑️ Eliminar", key=f"delete_subject_{subject_id}", width="stretch"):
                    st.session_state["confirm_delete_subject"] = subject_id
                    st.rerun()
