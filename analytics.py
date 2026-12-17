"""Estadísticas individuales de StudySmart.

Todas las funciones reciben las tareas y sesiones del usuario y devuelven
DataFrames o diccionarios. No inventan datos: si no hay información suficiente,
devuelven estructuras vacías o ``None`` y la interfaz muestra un mensaje.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping

import pandas as pd

MONTH_ABBR = (
    "", "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
)

# Datos mínimos para dar por bueno un porcentaje.
ON_TIME_MIN_COMPLETED = 3
# Ventana para considerar un examen como «próximo».
UPCOMING_EXAM_DAYS = 14
DEFAULT_SUBJECT_COLOR = "#3B5BDB"


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def week_start(day: date) -> date:
    """Lunes de la semana a la que pertenece el día."""
    return day - timedelta(days=day.weekday())


def week_label(start: date) -> str:
    return f"{start.day} {MONTH_ABBR[start.month]}"


def _week_starts(today: date, weeks: int) -> list[date]:
    current = week_start(today)
    return [current - timedelta(weeks=offset) for offset in range(weeks - 1, -1, -1)]


# --------------------------------------------------------------------------- #
# Sesiones de estudio
# --------------------------------------------------------------------------- #

def weekly_study(
    sessions: Iterable[Mapping[str, Any]], today: date, weeks: int = 8
) -> pd.DataFrame:
    """Minutos y horas estudiadas en cada una de las últimas semanas."""
    starts = _week_starts(today, weeks)
    totals = dict.fromkeys(starts, 0)
    for session in sessions:
        start = week_start(_as_date(session["session_date"]))
        if start in totals:
            totals[start] += int(session["duration_minutes"])
    minutes = [totals[start] for start in starts]
    return pd.DataFrame(
        {
            "inicio": starts,
            "semana": [week_label(start) for start in starts],
            "minutos": minutes,
            "horas": [round(value / 60, 2) for value in minutes],
        }
    )


def study_by_subject(sessions: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
    """Tiempo total dedicado a cada asignatura."""
    totals: dict[str, dict[str, Any]] = {}
    for session in sessions:
        entry = totals.setdefault(
            session["subject_name"],
            {"minutos": 0, "color": session.get("subject_color") or DEFAULT_SUBJECT_COLOR},
        )
        entry["minutos"] += int(session["duration_minutes"])
    rows = [
        {
            "asignatura": name,
            "minutos": entry["minutos"],
            "horas": round(entry["minutos"] / 60, 2),
            "color": entry["color"],
        }
        for name, entry in sorted(totals.items(), key=lambda item: -item[1]["minutos"])
    ]
    return pd.DataFrame(rows, columns=["asignatura", "minutos", "horas", "color"])


def minutes_this_week(sessions: Iterable[Mapping[str, Any]], today: date) -> int:
    current = week_start(today)
    return sum(
        int(session["duration_minutes"])
        for session in sessions
        if week_start(_as_date(session["session_date"])) == current
    )


# --------------------------------------------------------------------------- #
# Tareas
# --------------------------------------------------------------------------- #

def task_status_summary(
    tasks: Iterable[Mapping[str, Any]], today: date
) -> dict[str, Any]:
    """Recuento por estado (las atrasadas se cuentan aparte) y porcentaje completado."""
    counts = {"pendiente": 0, "en_progreso": 0, "completada": 0, "atrasada": 0}
    total = 0
    for task in tasks:
        total += 1
        if task["status"] == "completada":
            counts["completada"] += 1
        elif _as_date(task["due_date"]) < today:
            counts["atrasada"] += 1
        else:
            counts[task["status"]] += 1
    return {
        **counts,
        "total": total,
        "completion_rate": counts["completada"] / total if total else None,
    }


def on_time_stats(
    tasks: Iterable[Mapping[str, Any]], min_completed: int = ON_TIME_MIN_COMPLETED
) -> dict[str, Any]:
    """Porcentaje de tareas completadas a tiempo, solo si hay datos suficientes."""
    completed = [
        task
        for task in tasks
        if task["status"] == "completada" and task.get("completed_at")
    ]
    on_time = [
        task
        for task in completed
        if _as_date(task["completed_at"]) <= _as_date(task["due_date"])
    ]
    enough = len(completed) >= min_completed
    return {
        "completed": len(completed),
        "on_time": len(on_time),
        "enough": enough,
        "min_required": min_completed,
        "rate": len(on_time) / len(completed) if enough else None,
    }


def weekly_compliance(
    tasks: Iterable[Mapping[str, Any]], today: date, weeks: int = 8
) -> pd.DataFrame:
    """Porcentaje de tareas completadas a tiempo en cada semana.

    Se agrupa por la semana en que se completó la tarea. Las semanas sin tareas
    completadas quedan sin dato (``None``), no como un 0 % inventado.
    """
    completed = [
        task
        for task in tasks
        if task["status"] == "completada" and task.get("completed_at")
    ]
    rows = []
    for start in _week_starts(today, weeks):
        in_week = [
            task for task in completed if week_start(_as_date(task["completed_at"])) == start
        ]
        on_time = [
            task
            for task in in_week
            if _as_date(task["completed_at"]) <= _as_date(task["due_date"])
        ]
        rows.append(
            {
                "inicio": start,
                "semana": week_label(start),
                "completadas": len(in_week),
                "a_tiempo": len(on_time),
                "porcentaje": (len(on_time) / len(in_week) * 100) if in_week else None,
            }
        )
    return pd.DataFrame(rows)


def upcoming_exams(
    tasks: Iterable[Mapping[str, Any]], today: date, days: int = UPCOMING_EXAM_DAYS
) -> list[Mapping[str, Any]]:
    """Exámenes sin completar que se celebran entre hoy y los próximos ``days`` días."""
    limit = today + timedelta(days=days)
    return sorted(
        (
            task
            for task in tasks
            if task["task_type"] == "examen"
            and task["status"] != "completada"
            and today <= _as_date(task["due_date"]) <= limit
        ),
        key=lambda task: _as_date(task["due_date"]),
    )


# --------------------------------------------------------------------------- #
# Resumen para el dashboard
# --------------------------------------------------------------------------- #

def dashboard_metrics(
    tasks: Iterable[Mapping[str, Any]],
    sessions: Iterable[Mapping[str, Any]],
    today: date,
) -> dict[str, Any]:
    tasks = list(tasks)
    sessions = list(sessions)
    pending = [task for task in tasks if task["status"] != "completada"]
    completed = [task for task in tasks if task["status"] == "completada"]
    exams = upcoming_exams(tasks, today)
    overdue = [task for task in pending if _as_date(task["due_date"]) < today]
    return {
        "pending": len(pending),
        "completed": len(completed),
        "total": len(tasks),
        "completion_rate": len(completed) / len(tasks) if tasks else None,
        "upcoming_exams": len(exams),
        "next_exam": exams[0] if exams else None,
        "week_minutes": minutes_this_week(sessions, today),
        "overdue": len(overdue),
    }
