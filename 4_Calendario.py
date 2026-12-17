"""Calendario: vista mensual y semanal de las fechas límite."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any, Mapping

import streamlit as st

import auth
import ui
from ai_recommender import TaskAnalysis, analyze_task, format_minutes
from analytics import week_start
from database import ValidationError, list_tasks, set_task_status

MAX_EVENTS_PER_DAY = 4
TYPE_ORDER = {"examen": 0, "trabajo": 1, "tarea": 2, "otro": 3}


def _move_anchor(*, months: int = 0, days: int = 0) -> None:
    anchor: date = st.session_state["cal_anchor"]
    if months:
        index = anchor.month - 1 + months
        year = anchor.year + index // 12
        month = index % 12 + 1
        day = min(anchor.day, calendar.monthrange(year, month)[1])
        st.session_state["cal_anchor"] = date(year, month, day)
    else:
        st.session_state["cal_anchor"] = anchor + timedelta(days=days)


def _go_today() -> None:
    st.session_state["cal_anchor"] = date.today()


def _event_label(task: Mapping[str, Any], analysis: TaskAnalysis) -> str:
    if task["status"] == "completada":
        prefix = "✓ "
    elif analysis.days_left < 0:
        prefix = "⚠️ "
    else:
        prefix = ""
    icon = ui.TYPE_ICONS.get(task["task_type"], "📌")
    return f"{prefix}{icon} {ui.truncate(task['title'], 16)}"


def _render_events(day: date, events_by_day: dict[date, list[dict]], analyses: dict[int, TaskAnalysis]) -> None:
    day_events = events_by_day.get(day, [])
    for task in day_events[:MAX_EVENTS_PER_DAY]:
        if st.button(
            _event_label(task, analyses[task["id"]]),
            key=f"cal_event_{task['id']}",
            width="stretch",
        ):
            st.session_state["cal_selected"] = task["id"]
    if len(day_events) > MAX_EVENTS_PER_DAY:
        st.caption(f"+{len(day_events) - MAX_EVENTS_PER_DAY} más")


def _render_month(
    anchor: date,
    today: date,
    events_by_day: dict[date, list[dict]],
    analyses: dict[int, TaskAnalysis],
) -> None:
    first = date(anchor.year, anchor.month, 1)
    start = first - timedelta(days=first.weekday())
    weeks = (first.weekday() + calendar.monthrange(anchor.year, anchor.month)[1] + 6) // 7
    with st.container(key="calendar"):
        for column, name in zip(st.columns(7), ui.WEEKDAYS_SHORT):
            column.caption(name)
        for week in range(weeks):
            for offset, column in enumerate(st.columns(7)):
                day = start + timedelta(days=week * 7 + offset)
                with column, st.container(
                    border=True, height="stretch", key=f"cal_day_{day.isoformat()}"
                ):
                    if day == today:
                        css_class, text = "ss-day-today", f"{day.day} · hoy"
                    elif day.month == anchor.month:
                        css_class, text = "ss-day-number", str(day.day)
                    else:
                        css_class, text = "ss-day-outside", str(day.day)
                    st.markdown(f'<div class="{css_class}">{text}</div>', unsafe_allow_html=True)
                    _render_events(day, events_by_day, analyses)


def _render_week(
    anchor: date,
    today: date,
    events_by_day: dict[date, list[dict]],
    analyses: dict[int, TaskAnalysis],
) -> None:
    start = week_start(anchor)
    with st.container(key="calendar"):
        for offset, column in enumerate(st.columns(7)):
            day = start + timedelta(days=offset)
            with column, st.container(
                border=True, height="stretch", key=f"cal_week_day_{day.isoformat()}"
            ):
                css_class = "ss-day-today" if day == today else "ss-day-number"
                label = f"{ui.WEEKDAYS_SHORT[day.weekday()]} {day.day} {ui.MONTH_ABBR[day.month]}"
                st.markdown(f'<div class="{css_class}">{label}</div>', unsafe_allow_html=True)
                _render_events(day, events_by_day, analyses)
                pending_minutes = sum(
                    task["estimated_minutes"]
                    for task in events_by_day.get(day, [])
                    if task["status"] != "completada"
                )
                if pending_minutes:
                    st.caption(f"{format_minutes(pending_minutes)} estimados")


user = auth.require_login()
user_id = user["id"]
today = date.today()

ui.page_header("Calendario", "Consulta las fechas límite de tus tareas, trabajos y exámenes.")
ui.show_flash()

tasks = list_tasks(user_id)
if not tasks:
    st.info("Todavía no hay actividades que mostrar. Crea una tarea para verla en el calendario.")
    st.stop()

analyses = {task["id"]: analyze_task(task, today) for task in tasks}
events_by_day: dict[date, list[dict]] = {}
for task in tasks:
    events_by_day.setdefault(task["due_date"], []).append(task)
for day_events in events_by_day.values():
    day_events.sort(key=lambda task: (TYPE_ORDER.get(task["task_type"], 9), task["title"].lower()))

st.session_state.setdefault("cal_anchor", today)
anchor: date = st.session_state["cal_anchor"]

view = st.segmented_control(
    "Vista del calendario",
    options=["Mes", "Semana"],
    default="Mes",
    key="cal_view",
    label_visibility="collapsed",
) or "Mes"

nav1, nav2, nav3, nav4 = st.columns([1, 1, 1, 2])
nav1.button(
    "◀ Anterior",
    on_click=_move_anchor,
    kwargs={"days": -7} if view == "Semana" else {"months": -1},
    width="stretch",
)
nav2.button("Hoy", on_click=_go_today, width="stretch")
nav3.button(
    "Siguiente ▶",
    on_click=_move_anchor,
    kwargs={"days": 7} if view == "Semana" else {"months": 1},
    width="stretch",
)

if view == "Semana":
    start = week_start(anchor)
    st.subheader(f"{ui.format_date(start)} – {ui.format_date(start + timedelta(days=6))}")
    _render_week(anchor, today, events_by_day, analyses)
else:
    st.subheader(f"{ui.MONTHS[anchor.month].capitalize()} de {anchor.year}")
    _render_month(anchor, today, events_by_day, analyses)

st.caption("📝 Tarea · 📄 Trabajo · 🎓 Examen · 📌 Otro · ⚠️ Atrasada · ✓ Completada")

# Detalle del evento seleccionado
selected_id = st.session_state.get("cal_selected")
selected = next((task for task in tasks if task["id"] == selected_id), None)
if selected is not None:
    with st.container(border=True):
        st.subheader("Detalle de la actividad")
        st.markdown(ui.task_header_html(selected, analyses[selected["id"]]), unsafe_allow_html=True)
        if selected["description"]:
            st.write(selected["description"])
        col1, col2, col3, _ = st.columns([1.4, 1.2, 1, 2])
        if selected["status"] != "completada":
            if col1.button("✓ Marcar como completada", key="cal_complete", type="primary", width="stretch"):
                try:
                    set_task_status(user_id, selected["id"], "completada")
                except ValidationError as exc:
                    st.error(str(exc))
                else:
                    ui.set_flash("Actividad completada.")
                    st.rerun()
        if col2.button("✏️ Editar en Tareas", key="cal_edit", width="stretch"):
            st.session_state["editing_task"] = selected["id"]
            ui.reset_task_filters()
            st.switch_page("pages/3_Tareas.py")
        if col3.button("Cerrar", key="cal_close", width="stretch"):
            st.session_state.pop("cal_selected", None)
            st.rerun()
