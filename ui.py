"""Elementos visuales compartidos: estilos, etiquetas, fechas y mensajes.

Concentra el aspecto común de todas las pantallas para que los colores de estado
y prioridad, las fechas y los mensajes sean consistentes en toda la aplicación.
"""

from __future__ import annotations

import html
from datetime import date
from typing import Any, Mapping

import streamlit as st

from ai_recommender import TaskAnalysis, format_minutes

DEFAULT_SUBJECT_COLOR = "#3B5BDB"

WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
WEEKDAYS_SHORT = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
MONTHS = (
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)
MONTH_ABBR = (
    "", "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
)

STATUS_LABELS = {
    "pendiente": "Pendiente",
    "en_progreso": "En progreso",
    "completada": "Completada",
    "atrasada": "Atrasada",
}
PRIORITY_LABELS = {"baja": "Baja", "media": "Media", "alta": "Alta"}
TYPE_LABELS = {"tarea": "Tarea", "trabajo": "Trabajo", "examen": "Examen", "otro": "Otro"}
TYPE_ICONS = {"tarea": "📝", "trabajo": "📄", "examen": "🎓", "otro": "📌"}
RISK_LABELS = {"alto": "Riesgo alto", "medio": "Riesgo medio", "bajo": "Riesgo bajo"}

# (fondo, texto) de cada etiqueta
BADGE_STYLES = {
    "pendiente": ("#FEF3C7", "#92400E"),
    "en_progreso": ("#DBEAFE", "#1E40AF"),
    "completada": ("#DCFCE7", "#166534"),
    "atrasada": ("#FEE2E2", "#991B1B"),
    "prioridad_baja": ("#F1F5F9", "#475569"),
    "prioridad_media": ("#FEF3C7", "#92400E"),
    "prioridad_alta": ("#FEE2E2", "#991B1B"),
    "tipo": ("#EEF2FF", "#3730A3"),
    "riesgo_alto": ("#FEE2E2", "#991B1B"),
    "riesgo_medio": ("#FEF3C7", "#92400E"),
    "riesgo_bajo": ("#DCFCE7", "#166534"),
    "neutro": ("#F1F5F9", "#334155"),
}

CSS = """
<style>
.block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1180px; }
[data-testid="stAppDeployButton"] { display: none; }

.ss-title { font-size: 1.05rem; font-weight: 650; color: #0F172A; margin: 0 0 .3rem; line-height: 1.35; }
.ss-meta { color: #475569; font-size: .86rem; margin: .2rem 0 0; line-height: 1.5; }
.ss-overdue { color: #B91C1C; font-weight: 600; }
.ss-badges { display: flex; flex-wrap: wrap; gap: .35rem; align-items: center; margin: .3rem 0 .1rem; }
.ss-badge {
    display: inline-flex; align-items: center; padding: .12rem .6rem; border-radius: 999px;
    font-size: .74rem; font-weight: 600; line-height: 1.5; white-space: nowrap;
}
.ss-chip {
    display: inline-flex; align-items: center; gap: .35rem; padding: .12rem .6rem; border-radius: 999px;
    font-size: .76rem; font-weight: 500; background: #F1F5F9; color: #334155; white-space: nowrap;
}
.ss-dot { width: .6rem; height: .6rem; border-radius: 50%; display: inline-block; flex: 0 0 auto; }

.ss-note {
    border-radius: .6rem; padding: .75rem .95rem; margin: .2rem 0 .7rem;
    font-size: .92rem; line-height: 1.5; color: #1E293B;
}
.ss-note-title { font-weight: 650; display: block; margin-bottom: .15rem; }
.ss-note-primary { background: #EEF2FF; border-left: 4px solid #3B5BDB; }
.ss-note-high { background: #FEF2F2; border-left: 4px solid #DC2626; }
.ss-note-medium { background: #FFFBEB; border-left: 4px solid #D97706; }
.ss-note-low { background: #F0FDF4; border-left: 4px solid #16A34A; }
.ss-note-neutral { background: #F8FAFC; border-left: 4px solid #94A3B8; }

.ss-row { padding: .5rem 0; border-bottom: 1px solid #E2E8F0; }
.ss-row:last-child { border-bottom: none; }
.ss-row-top { display: flex; justify-content: space-between; gap: .75rem; align-items: baseline; }
.ss-row-title { font-weight: 600; color: #0F172A; font-size: .95rem; }
.ss-row-due { font-size: .8rem; color: #475569; white-space: nowrap; }
.ss-row-sub { font-size: .8rem; color: #64748B; margin-top: .15rem; }

.ss-day-number { font-size: .82rem; font-weight: 600; color: #334155; margin-bottom: .15rem; }
.ss-day-outside { font-size: .82rem; color: #94A3B8; margin-bottom: .15rem; }
.ss-day-today { font-size: .82rem; font-weight: 700; color: #3B5BDB; margin-bottom: .15rem; }
/* Altura mínima de las celdas del calendario (todas las de una semana igualan su altura). */
.st-key-calendar [class*="st-key-cal_day_"] { min-height: 7.5rem; }
.st-key-calendar [class*="st-key-cal_week_day_"] { min-height: 14rem; }

@media (max-width: 640px) {
    .block-container { padding-left: .8rem; padding-right: .8rem; }
}
</style>
"""


def inject_styles() -> None:
    st.html(CSS)


def hide_sidebar() -> None:
    """Oculta el panel lateral mientras se muestra la pantalla de acceso."""
    st.html("<style>[data-testid='stSidebar'] { display: none; }</style>")


# --------------------------------------------------------------------------- #
# Textos y fechas
# --------------------------------------------------------------------------- #

def escape(text: Any) -> str:
    return html.escape(str(text))


def format_date(day: date) -> str:
    return f"{day.day} {MONTH_ABBR[day.month]} {day.year}"


def format_date_long(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()]}, {day.day} de {MONTHS[day.month]} de {day.year}"


def due_label(days_left: int) -> str:
    if days_left < 0:
        late = -days_left
        return "Atrasada 1 día" if late == 1 else f"Atrasada {late} días"
    if days_left == 0:
        return "Vence hoy"
    if days_left == 1:
        return "Vence mañana"
    return f"En {days_left} días"


def truncate(text: str, length: int = 20) -> str:
    text = str(text)
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def is_valid_color(color: Any) -> bool:
    if not isinstance(color, str) or len(color) != 7 or not color.startswith("#"):
        return False
    return all(char in "0123456789abcdefABCDEF" for char in color[1:])


# --------------------------------------------------------------------------- #
# Etiquetas HTML
# --------------------------------------------------------------------------- #

def badge(text: str, kind: str = "neutro") -> str:
    background, foreground = BADGE_STYLES.get(kind, BADGE_STYLES["neutro"])
    return (
        f'<span class="ss-badge" style="background:{background};color:{foreground};">'
        f"{escape(text)}</span>"
    )


def subject_chip(name: str, color: str | None) -> str:
    safe_color = color if is_valid_color(color) else DEFAULT_SUBJECT_COLOR
    return (
        f'<span class="ss-chip"><span class="ss-dot" style="background:{safe_color};"></span>'
        f"{escape(name)}</span>"
    )


def priority_badge(label: str, manual: bool = False) -> str:
    text = f"Prioridad {PRIORITY_LABELS.get(label, label)}"
    if manual:
        text += " (manual)"
    return badge(text, f"prioridad_{label}")


def task_header_html(task: Mapping[str, Any], analysis: TaskAnalysis) -> str:
    """Cabecera de una tarea: título, etiquetas y datos básicos."""
    completed = task["status"] == "completada"
    parts = [f'<div class="ss-title">{escape(task["title"])}</div>', '<div class="ss-badges">']
    parts.append(subject_chip(task["subject_name"], task.get("subject_color")))
    parts.append(badge(TYPE_LABELS.get(task["task_type"], task["task_type"]), "tipo"))
    if completed:
        parts.append(badge(STATUS_LABELS["completada"], "completada"))
    else:
        if analysis.overdue:
            parts.append(badge(STATUS_LABELS["atrasada"], "atrasada"))
        else:
            parts.append(badge(STATUS_LABELS.get(task["status"], task["status"]), task["status"]))
        parts.append(priority_badge(analysis.label, bool(analysis.manual_priority)))
    parts.append("</div>")

    due = task["due_date"]
    if completed:
        meta = f"📅 Fecha límite: {format_date(due)}"
        if task.get("completed_at"):
            meta += f" · Completada el {format_date(task['completed_at'])}"
    else:
        due_class = ' class="ss-overdue"' if analysis.days_left < 0 else ""
        meta = (
            f"📅 {format_date(due)} · <span{due_class}>{due_label(analysis.days_left)}</span>"
        )
    meta += f" · Dificultad {task['difficulty']} · ⏱ {format_minutes(task['estimated_minutes'])}"
    if analysis.logged_minutes:
        meta += f" (ya has dedicado {format_minutes(analysis.logged_minutes)})"
    parts.append(f'<div class="ss-meta">{meta}</div>')
    return "".join(parts)


def compact_row_html(task: Mapping[str, Any], analysis: TaskAnalysis) -> str:
    """Fila compacta para listados de próximas entregas."""
    due_class = "ss-row-due ss-overdue" if analysis.days_left < 0 else "ss-row-due"
    return (
        '<div class="ss-row">'
        '<div class="ss-row-top">'
        f'<span class="ss-row-title">{escape(task["title"])}</span>'
        f'<span class="{due_class}">{due_label(analysis.days_left)}</span>'
        "</div>"
        '<div class="ss-row-sub">'
        f'<span class="ss-dot" style="background:'
        f'{task.get("subject_color") if is_valid_color(task.get("subject_color")) else DEFAULT_SUBJECT_COLOR};'
        'margin-right:.35rem;"></span>'
        f'{escape(task["subject_name"])} · {TYPE_LABELS.get(task["task_type"], "")} · '
        f"{format_date(task['due_date'])} · {priority_badge(analysis.label)}"
        "</div></div>"
    )


def note(title: str, body: str, kind: str = "neutral") -> None:
    """Bloque destacado (recomendación, aviso de riesgo o de carga)."""
    css_kind = {
        "primary": "ss-note-primary",
        "alto": "ss-note-high",
        "medio": "ss-note-medium",
        "bajo": "ss-note-low",
    }.get(kind, "ss-note-neutral")
    st.markdown(
        f'<div class="ss-note {css_kind}"><span class="ss-note-title">{escape(title)}</span>'
        f"{escape(body)}</div>",
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------- #
# Página y mensajes
# --------------------------------------------------------------------------- #

def page_header(title: str, subtitle: str = "") -> None:
    st.title(title)
    if subtitle:
        st.caption(subtitle)


def set_flash(message: str, kind: str = "success") -> None:
    """Guarda un mensaje que se mostrará tras el siguiente ``st.rerun()``."""
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    flash = st.session_state.pop("_flash", None)
    if not flash:
        return
    kind, message = flash
    if kind == "error":
        st.error(message)
    elif kind == "warning":
        st.warning(message)
    else:
        st.toast(message, icon="✅" if kind == "success" else "ℹ️")


def reset_task_filters() -> None:
    """Deja los filtros de la página de tareas en sus valores por defecto.

    Se usa antes de saltar a una tarea concreta desde otra página, para que
    siempre esté visible en el listado.
    """
    st.session_state["filter_subject"] = "todas"
    st.session_state["filter_status"] = "todos"
    st.session_state["filter_type"] = "todos"
    st.session_state["filter_proximity"] = "todas"
    st.session_state["filter_sort"] = "fecha"
