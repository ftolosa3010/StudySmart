"""Dashboard: resumen académico, próximas entregas y recomendaciones destacadas."""

from __future__ import annotations

from datetime import date

import streamlit as st

import auth
import ui
from ai_recommender import analyze_task, build_recommendations, explain_next_task
from analytics import UPCOMING_EXAM_DAYS, dashboard_metrics
from database import ValidationError, list_sessions, list_subjects, list_tasks
from demo_data import load_demo_data

user = auth.require_login()
user_id = user["id"]
today = date.today()

ui.page_header("Dashboard", "Resumen de tu actividad académica")
ui.show_flash()

tasks = list_tasks(user_id)
sessions = list_sessions(user_id)
subjects = list_subjects(user_id)

if not tasks and not sessions:
    with st.container(border=True):
        st.subheader("¡Bienvenido a StudySmart!")
        st.write(
            "Tu cuenta está vacía. Empieza creando tus asignaturas y registra después "
            "tus tareas, trabajos y exámenes. También puedes cargar datos de ejemplo "
            "para explorar la aplicación."
        )
        col1, col2 = st.columns(2)
        if col1.button("📚 Crear asignaturas", type="primary", width="stretch"):
            st.switch_page("pages/2_Asignaturas.py")
        if col2.button("🎓 Cargar datos de demostración", width="stretch"):
            try:
                load_demo_data(user_id)
            except ValidationError as exc:
                ui.set_flash(str(exc), "error")
            else:
                ui.set_flash("Datos de demostración cargados.")
            st.rerun()
    st.stop()

# Accesos rápidos
quick1, quick2, quick3 = st.columns(3)
if quick1.button("➕ Añadir tarea", type="primary", width="stretch", disabled=not subjects):
    st.session_state["show_new_task_form"] = True
    st.switch_page("pages/3_Tareas.py")
if quick2.button("⏱️ Registrar sesión", width="stretch", disabled=not subjects):
    st.switch_page("pages/5_Sesiones_de_estudio.py")
if quick3.button("💡 Ver recomendaciones", width="stretch"):
    st.switch_page("pages/7_Recomendaciones.py")

# Tarjetas de resumen
metrics = dashboard_metrics(tasks, sessions, today)
card1, card2, card3, card4 = st.columns(4)
card1.metric(
    "Tareas pendientes",
    metrics["pending"],
    help="Tareas pendientes o en progreso, incluidas las atrasadas.",
    border=True,
)
card2.metric("Tareas completadas", metrics["completed"], border=True)
card3.metric(
    "Próximos exámenes",
    metrics["upcoming_exams"],
    help=f"Exámenes sin completar en los próximos {UPCOMING_EXAM_DAYS} días.",
    border=True,
)
card4.metric(
    "Horas esta semana",
    f"{metrics['week_minutes'] / 60:.1f} h",
    help="Tiempo registrado en las sesiones de estudio de esta semana.",
    border=True,
)

if metrics["total"]:
    rate = metrics["completion_rate"]
    st.progress(
        rate,
        text=(
            f"{rate * 100:.0f} % de tareas completadas "
            f"({metrics['completed']} de {metrics['total']})"
        ),
    )

left, right = st.columns([1.15, 1])

with left:
    st.subheader("Próximas entregas")
    pending = sorted(
        (task for task in tasks if task["status"] != "completada"),
        key=lambda task: (task["due_date"], task["id"]),
    )
    if not pending:
        st.success("No tienes entregas pendientes.")
    else:
        with st.container(border=True):
            for task in pending[:6]:
                st.markdown(
                    ui.compact_row_html(task, analyze_task(task, today)),
                    unsafe_allow_html=True,
                )
            if len(pending) > 6:
                st.caption(f"Y {len(pending) - 6} más.")
        if st.button("Ver todas las tareas", key="dashboard_all_tasks"):
            st.switch_page("pages/3_Tareas.py")

with right:
    st.subheader("Recomendaciones inteligentes")
    recommendations = build_recommendations(tasks, today, user["daily_available_minutes"])
    if recommendations.next_task is None:
        st.success("No hay tareas pendientes que recomendar.")
    else:
        ui.note(
            "Tarea prioritaria",
            explain_next_task(recommendations.next_task),
            "primary",
        )
    for risk in recommendations.at_risk[:3]:
        ui.note(
            f"{ui.RISK_LABELS[risk.level]} · {risk.analysis.title}",
            risk.reason,
            risk.level,
        )
    for warning in recommendations.load_warnings[:2]:
        ui.note("Aviso de carga", warning, "medio")
    if st.button("Ver todas las recomendaciones", key="dashboard_all_recommendations"):
        st.switch_page("pages/7_Recomendaciones.py")
