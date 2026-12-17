"""Estadísticas personales: progreso y hábitos de estudio del usuario."""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.express as px
import streamlit as st

import auth
import ui
from analytics import (
    on_time_stats,
    study_by_subject,
    task_status_summary,
    weekly_compliance,
    weekly_study,
)
from database import list_sessions, list_tasks

CHART_HEIGHT = 320
CHART_MARGIN = {"l": 10, "r": 10, "t": 20, "b": 10}
STATUS_COLORS = {
    "Completadas": "#16A34A",
    "En progreso": "#2563EB",
    "Pendientes": "#D97706",
    "Atrasadas": "#DC2626",
}


def _show_chart(figure) -> None:
    figure.update_layout(height=CHART_HEIGHT, margin=CHART_MARGIN)
    st.plotly_chart(figure, width="stretch")


user = auth.require_login()
user_id = user["id"]
today = date.today()

ui.page_header("Estadísticas", "Tu progreso y tus hábitos de estudio, con tus propios datos.")
ui.show_flash()

tasks = list_tasks(user_id)
sessions = list_sessions(user_id)

if not tasks and not sessions:
    st.info(
        "Todavía no hay datos. Registra tareas y sesiones de estudio para ver tus estadísticas."
    )
    st.stop()

# --------------------------------------------------------------------------- #
# Resumen
# --------------------------------------------------------------------------- #

status_summary = task_status_summary(tasks, today)
on_time = on_time_stats(tasks)
total_minutes = sum(session["duration_minutes"] for session in sessions)

card1, card2, card3, card4 = st.columns(4)
card1.metric("Horas estudiadas", f"{total_minutes / 60:.1f} h", border=True)
card2.metric("Tareas completadas", status_summary["completada"], border=True)
card3.metric("Tareas sin completar", status_summary["total"] - status_summary["completada"], border=True)
if on_time["enough"]:
    card4.metric(
        "Completadas a tiempo",
        f"{on_time['rate'] * 100:.0f} %",
        help=f"{on_time['on_time']} de {on_time['completed']} tareas completadas.",
        border=True,
    )
else:
    card4.metric(
        "Completadas a tiempo",
        "—",
        help=(
            f"Se necesitan al menos {on_time['min_required']} tareas completadas para "
            f"calcularlo; tienes {on_time['completed']}."
        ),
        border=True,
    )

# --------------------------------------------------------------------------- #
# Gráficos
# --------------------------------------------------------------------------- #

left, right = st.columns(2)

with left:
    st.subheader("Horas de estudio por semana")
    weekly = weekly_study(sessions, today)
    if weekly["minutos"].sum() == 0:
        st.info("Registra al menos una sesión de estudio para ver las horas por semana.")
    else:
        figure = px.bar(
            weekly,
            x="semana",
            y="horas",
            text_auto=".1f",
            labels={"semana": "Semana del", "horas": "Horas"},
        )
        figure.update_layout(showlegend=False)
        figure.update_yaxes(rangemode="tozero")
        _show_chart(figure)

with right:
    st.subheader("Tiempo dedicado a cada asignatura")
    by_subject = study_by_subject(sessions)
    if by_subject.empty:
        st.info("Registra al menos una sesión de estudio para ver el reparto por asignatura.")
    else:
        figure = px.pie(
            by_subject,
            names="asignatura",
            values="minutos",
            hole=0.5,
            color="asignatura",
            color_discrete_map={
                row.asignatura: row.color for row in by_subject.itertuples()
            },
        )
        figure.update_traces(
            textinfo="label+percent",
            hovertemplate="%{label}<br>%{value} min (%{percent})<extra></extra>",
        )
        figure.update_layout(showlegend=False)
        _show_chart(figure)

left, right = st.columns(2)

with left:
    st.subheader("Tareas completadas frente a pendientes")
    if not tasks:
        st.info("Crea tareas para ver cuántas tienes completadas y cuántas pendientes.")
    else:
        status_data = pd.DataFrame(
            {
                "estado": list(STATUS_COLORS),
                "cantidad": [
                    status_summary["completada"],
                    status_summary["en_progreso"],
                    status_summary["pendiente"],
                    status_summary["atrasada"],
                ],
            }
        )
        figure = px.bar(
            status_data,
            x="estado",
            y="cantidad",
            color="estado",
            text_auto=True,
            color_discrete_map=STATUS_COLORS,
            labels={"estado": "", "cantidad": "Tareas"},
        )
        figure.update_layout(showlegend=False)
        figure.update_yaxes(rangemode="tozero", dtick=1)
        _show_chart(figure)
        st.caption("Las tareas sin completar se reparten en pendientes, en progreso y atrasadas.")

with right:
    st.subheader("Evolución semanal del cumplimiento")
    compliance = weekly_compliance(tasks, today)
    if compliance["completadas"].sum() == 0:
        st.info(
            "Cuando completes tareas verás aquí qué porcentaje has entregado a tiempo cada semana."
        )
    else:
        figure = px.line(
            compliance,
            x="semana",
            y="porcentaje",
            markers=True,
            labels={"semana": "Semana de finalización", "porcentaje": "A tiempo"},
        )
        figure.update_layout(showlegend=False)
        figure.update_yaxes(range=[0, 100], ticksuffix=" %")
        _show_chart(figure)
        st.caption("Semanas sin tareas completadas: sin dato. No se inventan valores.")

# --------------------------------------------------------------------------- #
# Porcentaje de tareas completadas a tiempo
# --------------------------------------------------------------------------- #

st.subheader("Tareas completadas a tiempo")
if on_time["enough"]:
    st.write(
        f"Has completado a tiempo {on_time['on_time']} de {on_time['completed']} tareas "
        f"({on_time['rate'] * 100:.0f} %). Se considera a tiempo si la tarea se completó "
        "el mismo día de la entrega o antes."
    )
else:
    st.info(
        f"Necesitas al menos {on_time['min_required']} tareas completadas para calcular este "
        f"porcentaje; por ahora tienes {on_time['completed']}."
    )
