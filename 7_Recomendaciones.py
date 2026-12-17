"""Recomendaciones: tarea prioritaria, riesgo de retraso, carga y plan sugerido."""

from __future__ import annotations

from datetime import date
from itertools import groupby
from typing import Any

import pandas as pd
import streamlit as st

import auth
import ui
from ai_recommender import (
    AI_CONFIG,
    PlanBlock,
    build_recommendations,
    build_study_plan,
    explain_next_task,
    format_minutes,
    rules_markdown,
)
from database import (
    MAX_ESTIMATED_MINUTES,
    TASK_STATUSES,
    ValidationError,
    clear_ignored_plan_items,
    delete_plan_item,
    list_plan_items,
    list_tasks,
    save_plan_item,
    set_task_status,
    update_task,
)


def _block_html(block: PlanBlock) -> str:
    return (
        f'<div class="ss-title">{ui.escape(block.title)}</div>'
        '<div class="ss-badges">'
        f"{ui.subject_chip(block.subject_name, block.subject_color)}"
        f'{ui.badge(format_minutes(block.minutes), "neutro")}'
        f"{ui.priority_badge(block.priority_label)}"
        "</div>"
        f'<div class="ss-meta">Entrega: {ui.format_date(block.due_date)}</div>'
    )


def _store_block(block: PlanBlock, status: str) -> None:
    try:
        save_plan_item(
            user_id,
            plan_date=block.plan_date,
            subject_id=block.subject_id,
            task_id=block.task_id,
            minutes=block.minutes,
            status=status,
        )
    except ValidationError as exc:
        ui.set_flash(str(exc), "error")
    else:
        ui.set_flash("Bloque añadido a tu plan." if status == "accepted" else "Propuesta ignorada.")
    st.rerun()


user = auth.require_login()
user_id = user["id"]
today = date.today()
daily = int(user["daily_available_minutes"])

ui.page_header(
    "Recomendaciones",
    "Qué conviene hacer, cuánto tiempo reservar y qué entregas están en riesgo.",
)
ui.show_flash()

tasks = list_tasks(user_id)
tasks_by_id = {task["id"]: task for task in tasks}
recommendations = build_recommendations(tasks, today, daily)

with st.expander("Cómo se calculan estas recomendaciones"):
    st.markdown(rules_markdown())

# --------------------------------------------------------------------------- #
# Tarea prioritaria
# --------------------------------------------------------------------------- #

st.subheader("Tarea prioritaria")
next_task = recommendations.next_task
if next_task is None:
    st.success("No tienes tareas pendientes. Cuando añadas una, aquí verás cuál conviene empezar.")
else:
    ui.note("Empieza por esta", explain_next_task(next_task), "primary")
    col1, col2, _ = st.columns([1.4, 1.3, 3])
    if col1.button("✓ Marcar como completada", key="rec_complete", type="primary", width="stretch"):
        try:
            set_task_status(user_id, next_task.task_id, "completada")
        except ValidationError as exc:
            st.error(str(exc))
        else:
            ui.set_flash("Tarea completada.")
            st.rerun()
    if col2.button("✏️ Editar en Tareas", key="rec_edit", width="stretch"):
        st.session_state["editing_task"] = next_task.task_id
        ui.reset_task_filters()
        st.switch_page("pages/3_Tareas.py")

# --------------------------------------------------------------------------- #
# Orden de prioridad
# --------------------------------------------------------------------------- #

st.subheader("Orden de prioridad")
if not recommendations.ranking:
    st.info("No hay tareas pendientes que ordenar.")
else:
    rows = [
        {
            "Tarea": analysis.title,
            "Asignatura": analysis.subject_name,
            "Vence": f"{ui.due_label(analysis.days_left)} · {ui.format_date(analysis.due_date)}",
            "Dificultad": analysis.task["difficulty"].capitalize(),
            "Minutos": analysis.remaining_minutes,
            "Urgencia": round(analysis.urgency, 2),
            "Dificultad (0-1)": round(analysis.difficulty, 2),
            "Esfuerzo": round(analysis.effort, 2),
            "Puntuación": round(analysis.score, 2),
            "Prioridad": ui.PRIORITY_LABELS[analysis.label]
            + (" (manual)" if analysis.manual_priority else ""),
        }
        for analysis in recommendations.ranking
    ]
    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
        column_config={
            "Minutos": st.column_config.NumberColumn("Minutos", format="%d min"),
            "Urgencia": st.column_config.NumberColumn("Urgencia", format="%.2f"),
            "Dificultad (0-1)": st.column_config.NumberColumn("Dificultad (0-1)", format="%.2f"),
            "Esfuerzo": st.column_config.NumberColumn("Esfuerzo", format="%.2f"),
            "Puntuación": st.column_config.NumberColumn("Puntuación", format="%.2f"),
        },
    )
    st.caption("Las tareas atrasadas van primero. Después se ordenan de mayor a menor puntuación.")

# --------------------------------------------------------------------------- #
# Riesgo de retraso
# --------------------------------------------------------------------------- #

st.subheader("Riesgo de retraso")
at_risk = recommendations.at_risk
if not at_risk:
    st.success("Ninguna tarea pendiente presenta riesgo de retraso con tu tiempo disponible actual.")
else:
    for risk in at_risk:
        ui.note(f"{ui.RISK_LABELS[risk.level]} · {risk.analysis.title}", risk.reason, risk.level)

    st.markdown("##### Actualizar el tiempo estimado o el estado")
    st.caption(
        "Edita las celdas y pulsa «Guardar cambios». El riesgo se vuelve a calcular "
        "con los nuevos datos."
    )
    original = pd.DataFrame(
        [
            {
                "id": risk.analysis.task_id,
                "Tarea": risk.analysis.title,
                "Tiempo estimado (min)": risk.analysis.estimated_minutes,
                "Estado": risk.analysis.task["status"],
            }
            for risk in at_risk
        ]
    )
    edited = st.data_editor(
        original,
        hide_index=True,
        width="stretch",
        disabled=["id", "Tarea"],
        column_config={
            "id": None,
            "Tarea": st.column_config.TextColumn("Tarea"),
            "Tiempo estimado (min)": st.column_config.NumberColumn(
                "Tiempo estimado (min)",
                min_value=1,
                max_value=MAX_ESTIMATED_MINUTES,
                step=5,
                required=True,
            ),
            "Estado": st.column_config.SelectboxColumn(
                "Estado",
                options=list(TASK_STATUSES),
                format_func=lambda status: ui.STATUS_LABELS[status],
                required=True,
            ),
        },
        key=f"risk_editor_{st.session_state.get('risk_editor_version', 0)}",
    )
    if st.button("Guardar cambios", type="primary", key="risk_save"):
        changes = 0
        error = None
        for (_, old), (_, new) in zip(original.iterrows(), edited.iterrows()):
            minutes: Any = new["Tiempo estimado (min)"]
            status = new["Estado"]
            if old["Tiempo estimado (min)"] == minutes and old["Estado"] == status:
                continue
            if pd.isna(minutes) or pd.isna(status):
                error = "El tiempo estimado y el estado son obligatorios."
                break
            task = tasks_by_id[int(old["id"])]
            try:
                update_task(
                    user_id,
                    task["id"],
                    subject_id=task["subject_id"],
                    title=task["title"],
                    task_type=task["task_type"],
                    due_date=task["due_date"],
                    difficulty=task["difficulty"],
                    estimated_minutes=int(minutes),
                    status=status,
                    priority_override=task["priority_override"],
                    description=task["description"],
                )
            except ValidationError as exc:
                error = str(exc)
                break
            changes += 1
        if error:
            st.error(error)
        elif changes == 0:
            st.info("No hay cambios que guardar.")
        else:
            st.session_state["risk_editor_version"] = (
                st.session_state.get("risk_editor_version", 0) + 1
            )
            ui.set_flash(f"{changes} tarea(s) actualizada(s).")
            st.rerun()

# --------------------------------------------------------------------------- #
# Carga de trabajo
# --------------------------------------------------------------------------- #

st.subheader("Carga de trabajo")
if not recommendations.load_warnings:
    st.success("No hay acumulación de entregas en los próximos días.")
else:
    for warning in recommendations.load_warnings:
        ui.note("Aviso de carga", warning, "medio")

# --------------------------------------------------------------------------- #
# Plan de estudio sugerido
# --------------------------------------------------------------------------- #

st.subheader("Plan de estudio sugerido")
plan_config = AI_CONFIG["plan"]
horizon = st.number_input(
    "Días a planificar",
    min_value=plan_config["min_days"],
    max_value=plan_config["max_days"],
    value=plan_config["horizon_days"],
    step=1,
    key="plan_horizon",
)
st.caption(
    f"Propuesta para los próximos {horizon} días con {format_minutes(daily)} disponibles al "
    "día. Aceptar un bloque lo guarda en tu plan e ignorar lo descarta. No se modifican las "
    "tareas ni se reservan horas en el calendario."
)

plan_items = list_plan_items(user_id)
accepted = [item for item in plan_items if item["status"] == "accepted"]
ignored = {(item["plan_date"], item["task_id"]) for item in plan_items if item["status"] == "ignored"}
plan = build_study_plan(recommendations.ranking, today, daily, horizon, accepted)
proposed = [block for block in plan.blocks if (block.plan_date, block.task_id) not in ignored]

if not recommendations.ranking:
    st.success("No hay tareas pendientes que planificar.")
else:
    for item in plan.unplaced:
        ui.note(
            "No cabe en el plan",
            f"«{item.title}» necesita {format_minutes(item.missing_minutes)} más y no hay "
            f"tiempo suficiente antes de su entrega ({ui.format_date(item.due_date)}).",
            "alto",
        )

    if proposed:
        col1, col2, _ = st.columns([1.3, 1.3, 3])
        if col1.button("✓ Aceptar todo", type="primary", width="stretch", key="plan_accept_all"):
            try:
                for block in proposed:
                    save_plan_item(
                        user_id,
                        plan_date=block.plan_date,
                        subject_id=block.subject_id,
                        task_id=block.task_id,
                        minutes=block.minutes,
                        status="accepted",
                    )
            except ValidationError as exc:
                ui.set_flash(str(exc), "error")
            else:
                ui.set_flash(f"{len(proposed)} bloques añadidos a tu plan.")
            st.rerun()
        if col2.button("✕ Ignorar todo", width="stretch", key="plan_ignore_all"):
            try:
                for block in proposed:
                    save_plan_item(
                        user_id,
                        plan_date=block.plan_date,
                        subject_id=block.subject_id,
                        task_id=block.task_id,
                        minutes=block.minutes,
                        status="ignored",
                    )
            except ValidationError as exc:
                ui.set_flash(str(exc), "error")
            else:
                ui.set_flash("Propuesta ignorada.")
            st.rerun()

        for day, day_blocks in groupby(proposed, key=lambda block: block.plan_date):
            blocks = list(day_blocks)
            st.markdown(
                f"**{ui.format_date_long(day).capitalize()}** · "
                f"{format_minutes(sum(block.minutes for block in blocks))}"
            )
            for block in blocks:
                with st.container(border=True):
                    info, accept, ignore = st.columns([4, 1, 1])
                    info.markdown(_block_html(block), unsafe_allow_html=True)
                    if accept.button(
                        "Aceptar",
                        key=f"plan_accept_{block.plan_date}_{block.task_id}",
                        width="stretch",
                    ):
                        _store_block(block, "accepted")
                    if ignore.button(
                        "Ignorar",
                        key=f"plan_ignore_{block.plan_date}_{block.task_id}",
                        width="stretch",
                    ):
                        _store_block(block, "ignored")
    else:
        st.info("No hay bloques nuevos que proponer con los datos actuales.")

if accepted:
    st.markdown("#### Plan aceptado")
    for day, day_items in groupby(accepted, key=lambda item: item["plan_date"]):
        items = list(day_items)
        st.markdown(
            f"**{ui.format_date_long(day).capitalize()}** · "
            f"{format_minutes(sum(item['minutes'] for item in items))}"
        )
        for item in items:
            with st.container(border=True):
                info, remove = st.columns([5, 1])
                info.markdown(
                    f'<div class="ss-title">{ui.escape(item["task_title"])}</div>'
                    '<div class="ss-badges">'
                    f'{ui.subject_chip(item["subject_name"], item["subject_color"])}'
                    f'{ui.badge(format_minutes(item["minutes"]), "neutro")}'
                    "</div>"
                    f'<div class="ss-meta">Entrega: {ui.format_date(item["task_due_date"])}</div>',
                    unsafe_allow_html=True,
                )
                if remove.button("Quitar", key=f"plan_remove_{item['id']}", width="stretch"):
                    delete_plan_item(user_id, item["id"])
                    ui.set_flash("Bloque retirado del plan.")
                    st.rerun()

if ignored:
    if st.button(f"Recuperar {len(ignored)} propuestas ignoradas", key="plan_restore"):
        clear_ignored_plan_items(user_id)
        ui.set_flash("Propuestas ignoradas recuperadas.")
        st.rerun()
