"""Módulo inteligente de StudySmart: prioridades, recomendaciones, riesgo y plan.

Toda la lógica es local, explicable y basada en reglas y puntuaciones. No se
entrena ningún modelo de aprendizaje automático ni se usan servicios externos.

La lógica está separada de la interfaz: recibe las tareas tal como las devuelve
``database.list_tasks`` y devuelve análisis, niveles de riesgo y textos listos
para mostrar. Todos los pesos, umbrales y ventanas están en ``AI_CONFIG``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping, Sequence

# --------------------------------------------------------------------------- #
# Configuración única de la lógica inteligente
# --------------------------------------------------------------------------- #

AI_CONFIG: dict[str, Any] = {
    # Pesos de la fórmula de prioridad. Deben sumar 1,0.
    "weights": {"urgency": 0.50, "difficulty": 0.30, "effort": 0.20},
    # Urgencia: 1,0 si la entrega es hoy o ya ha pasado; baja de forma lineal
    # hasta 0,0 cuando faltan tantos días como el horizonte o más.
    "urgency_horizon_days": 14,
    # Esfuerzo: tiempo estimado dividido entre este máximo (se corta en 1,0).
    "effort_max_minutes": 240,
    # Umbrales para convertir la puntuación en etiqueta.
    "thresholds": {"alta": 0.70, "media": 0.40},
    # Puntuación equivalente a una prioridad ajustada a mano en la tarea.
    "manual_priority_scores": {"baja": 0.20, "media": 0.50, "alta": 0.85},
    # Riesgo de retraso.
    "risk": {
        "default_daily_minutes": 120,  # se usa si el usuario no ha indicado otro
        "tight_ratio": 1.5,            # por debajo de este margen el riesgo es medio
        "load_window_days": 7,
        "load_task_count": 3,
    },
    # Plan de estudio sugerido.
    "plan": {"horizon_days": 7, "min_days": 3, "max_days": 14},
}

TYPE_ARTICLES = {
    "tarea": "la tarea",
    "trabajo": "el trabajo",
    "examen": "el examen",
    "otro": "la actividad",
}

_HOUR_WORDS = {
    1: "una", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis",
    7: "siete", 8: "ocho", 9: "nueve", 10: "diez", 11: "once", 12: "doce",
}


# --------------------------------------------------------------------------- #
# Resultados
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class TaskAnalysis:
    """Puntuación de prioridad y datos derivados de una tarea pendiente."""

    task: Mapping[str, Any]
    due_date: date
    days_left: int
    overdue: bool
    urgency: float
    difficulty: float
    effort: float
    computed_score: float
    computed_label: str
    manual_priority: str | None
    score: float
    label: str
    estimated_minutes: int
    logged_minutes: int
    remaining_minutes: int

    @property
    def task_id(self) -> int:
        return int(self.task["id"])

    @property
    def title(self) -> str:
        return str(self.task["title"])

    @property
    def subject_id(self) -> int:
        return int(self.task["subject_id"])

    @property
    def subject_name(self) -> str:
        return str(self.task["subject_name"])

    @property
    def task_type(self) -> str:
        return str(self.task["task_type"])


@dataclass(frozen=True)
class RiskAssessment:
    """Estimación del riesgo de retraso de una tarea y su motivo."""

    analysis: TaskAnalysis
    level: str  # "alto", "medio" o "bajo"
    overdue: bool
    capacity_minutes: int
    committed_minutes: int
    available_minutes: int
    required_minutes: int
    reason: str


@dataclass(frozen=True)
class PlanBlock:
    """Bloque de estudio propuesto para un día concreto."""

    plan_date: date
    task_id: int
    subject_id: int
    title: str
    subject_name: str
    subject_color: str | None
    minutes: int
    due_date: date
    priority_label: str


@dataclass(frozen=True)
class UnplacedTask:
    """Tarea que no cabe en el plan antes de su fecha límite."""

    task_id: int
    title: str
    missing_minutes: int
    due_date: date


@dataclass(frozen=True)
class StudyPlan:
    blocks: list[PlanBlock] = field(default_factory=list)
    unplaced: list[UnplacedTask] = field(default_factory=list)


@dataclass(frozen=True)
class Recommendations:
    ranking: list[TaskAnalysis]
    risks: list[RiskAssessment]
    load_warnings: list[str]

    @property
    def next_task(self) -> TaskAnalysis | None:
        return self.ranking[0] if self.ranking else None

    @property
    def at_risk(self) -> list[RiskAssessment]:
        return [risk for risk in self.risks if risk.level != "bajo"]


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #

def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def format_minutes(minutes: int) -> str:
    """«3 h 30 min», «45 min»..."""
    minutes = int(minutes)
    hours, rest = divmod(minutes, 60)
    if hours == 0:
        return f"{rest} min"
    if rest == 0:
        return f"{hours} h"
    return f"{hours} h {rest} min"


def humanize_minutes(minutes: int) -> str:
    """«tres horas», «una hora y media», «90 minutos»..."""
    minutes = int(minutes)
    if minutes < 60:
        return "1 minuto" if minutes == 1 else f"{minutes} minutos"
    hours, rest = divmod(minutes, 60)
    word = _HOUR_WORDS.get(hours, str(hours))
    if rest == 0:
        return f"{word} hora" if hours == 1 else f"{word} horas"
    if rest == 30:
        return f"{word} hora y media" if hours == 1 else f"{word} horas y media"
    return f"{hours} h {rest} min"


def due_phrase(days_left: int) -> str:
    """«vence mañana», «está atrasada 3 días»..."""
    if days_left < 0:
        late = -days_left
        return "está atrasada un día" if late == 1 else f"está atrasada {late} días"
    if days_left == 0:
        return "vence hoy"
    if days_left == 1:
        return "vence mañana"
    return f"vence en {days_left} días"


def _decimal(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


# --------------------------------------------------------------------------- #
# Cálculo de prioridad
# --------------------------------------------------------------------------- #

def days_left(due_date: date, today: date) -> int:
    return (due_date - today).days


def urgency_factor(days: int) -> float:
    """1,0 si vence hoy o ya ha pasado; baja linealmente hasta 0 en el horizonte."""
    if days <= 0:
        return 1.0
    horizon = AI_CONFIG["urgency_horizon_days"]
    return max(0.0, 1.0 - days / horizon)


def difficulty_factor(level: str) -> float:
    """Baja = 0,0; media = 0,5; alta = 1,0."""
    levels = {"baja": 1, "media": 2, "alta": 3}
    return (levels[level] - 1) / 2


def effort_factor(estimated_minutes: int) -> float:
    """Tiempo estimado normalizado entre 0 y 1."""
    return min(1.0, max(0.0, estimated_minutes / AI_CONFIG["effort_max_minutes"]))


def label_for_score(score: float) -> str:
    thresholds = AI_CONFIG["thresholds"]
    if score >= thresholds["alta"]:
        return "alta"
    if score >= thresholds["media"]:
        return "media"
    return "baja"


def analyze_task(task: Mapping[str, Any], today: date) -> TaskAnalysis:
    """Calcula la puntuación de prioridad de una tarea y sus factores."""
    due = _as_date(task["due_date"])
    days = days_left(due, today)
    overdue = days < 0
    urgency = urgency_factor(days)
    difficulty = difficulty_factor(task["difficulty"])
    effort = effort_factor(int(task["estimated_minutes"]))
    weights = AI_CONFIG["weights"]
    computed_score = (
        weights["urgency"] * urgency
        + weights["difficulty"] * difficulty
        + weights["effort"] * effort
    )
    computed_label = "alta" if overdue else label_for_score(computed_score)

    manual = task.get("priority_override") or None
    if manual:
        score = AI_CONFIG["manual_priority_scores"][manual]
        label = manual
    else:
        score = computed_score
        label = computed_label

    estimated = int(task["estimated_minutes"])
    logged = int(task.get("logged_minutes") or 0)
    return TaskAnalysis(
        task=task,
        due_date=due,
        days_left=days,
        overdue=overdue,
        urgency=urgency,
        difficulty=difficulty,
        effort=effort,
        computed_score=computed_score,
        computed_label=computed_label,
        manual_priority=manual,
        score=score,
        label=label,
        estimated_minutes=estimated,
        logged_minutes=logged,
        remaining_minutes=max(estimated - logged, 0),
    )


def rank_tasks(tasks: Iterable[Mapping[str, Any]], today: date) -> list[TaskAnalysis]:
    """Analiza las tareas no completadas y las ordena por prioridad.

    Orden: primero las atrasadas; después, de mayor a menor puntuación; en caso
    de empate, por fecha límite más próxima.
    """
    ranking = [
        analyze_task(task, today) for task in tasks if task["status"] != "completada"
    ]
    ranking.sort(key=lambda a: (not a.overdue, -a.score, a.due_date, a.task_id))
    return ranking


# --------------------------------------------------------------------------- #
# Recomendación de la siguiente tarea
# --------------------------------------------------------------------------- #

def explain_next_task(analysis: TaskAnalysis) -> str:
    """Explicación legible de por qué se recomienda una tarea."""
    article = TYPE_ARTICLES.get(analysis.task_type, "la actividad")
    parts = [due_phrase(analysis.days_left)]
    parts.append(f"tiene dificultad {analysis.task['difficulty']}")
    if analysis.remaining_minutes < analysis.estimated_minutes:
        if analysis.remaining_minutes == 0:
            effort = "ya has dedicado todo el tiempo estimado"
        else:
            effort = (
                f"te quedan unas {humanize_minutes(analysis.remaining_minutes)} "
                f"(ya has dedicado {format_minutes(analysis.logged_minutes)})"
            )
    else:
        effort = f"requiere unas {humanize_minutes(analysis.remaining_minutes)}"
    parts.append(effort)
    if analysis.manual_priority:
        parts.append(f"tiene prioridad {analysis.manual_priority} ajustada por ti")
    return (
        f"Te recomendamos empezar por {article} de {analysis.subject_name}, "
        f"«{analysis.title}», porque " + ", ".join(parts) + "."
    )


# --------------------------------------------------------------------------- #
# Riesgo de retraso
# --------------------------------------------------------------------------- #

def _remaining_phrase(analysis: TaskAnalysis) -> str:
    if analysis.days_left == 0:
        return "Vence hoy"
    if analysis.days_left == 1:
        return "Queda 1 día"
    return f"Quedan {analysis.days_left} días"


def assess_risks(
    ranking: Sequence[TaskAnalysis], daily_minutes: int | None = None
) -> list[RiskAssessment]:
    """Estima el riesgo de retraso de cada tarea con reglas comprensibles.

    Tiempo disponible = (días hasta la entrega + 1) × minutos diarios, menos los
    minutos que requieren las tareas más prioritarias que vencen antes.
    """
    daily = int(daily_minutes or AI_CONFIG["risk"]["default_daily_minutes"])
    tight_ratio = AI_CONFIG["risk"]["tight_ratio"]
    results: list[RiskAssessment] = []
    earlier: list[tuple[date, int]] = []  # (fecha límite, minutos) de tareas más prioritarias

    for analysis in ranking:
        required = analysis.remaining_minutes
        if analysis.overdue:
            late = -analysis.days_left
            when = "un día" if late == 1 else f"{late} días"
            results.append(
                RiskAssessment(
                    analysis=analysis,
                    level="alto",
                    overdue=True,
                    capacity_minutes=0,
                    committed_minutes=0,
                    available_minutes=0,
                    required_minutes=required,
                    reason=(
                        f"La fecha límite pasó hace {when} y la tarea sigue sin completarse."
                    ),
                )
            )
            earlier.append((analysis.due_date, required))
            continue

        capacity = (analysis.days_left + 1) * daily
        committed = sum(minutes for due, minutes in earlier if due <= analysis.due_date)
        available = max(capacity - committed, 0)
        phrase = _remaining_phrase(analysis)
        committed_note = (
            f" Las tareas más prioritarias que vencen antes ya consumen "
            f"{format_minutes(committed)}, así que te quedan {format_minutes(available)}."
            if committed
            else ""
        )

        if required == 0:
            level = "bajo"
            reason = "Ya has dedicado el tiempo estimado; solo falta marcarla como completada."
        elif available < required:
            level = "alto"
            reason = (
                f"{phrase} y tienes {format_minutes(capacity)} disponibles, pero la tarea "
                f"aún requiere {format_minutes(required)}.{committed_note}"
            )
        elif available < required * tight_ratio:
            level = "medio"
            reason = (
                f"{phrase} y el margen es estrecho: {format_minutes(available)} disponibles "
                f"frente a {format_minutes(required)} necesarios.{committed_note}"
            )
        else:
            level = "bajo"
            reason = (
                f"{phrase} y hay tiempo suficiente: {format_minutes(available)} disponibles "
                f"para {format_minutes(required)} necesarios.{committed_note}"
            )

        results.append(
            RiskAssessment(
                analysis=analysis,
                level=level,
                overdue=False,
                capacity_minutes=capacity,
                committed_minutes=committed,
                available_minutes=available,
                required_minutes=required,
                reason=reason,
            )
        )
        earlier.append((analysis.due_date, required))
    return results


def load_warnings(
    ranking: Sequence[TaskAnalysis], daily_minutes: int | None = None
) -> list[str]:
    """Avisos de carga: acumulación de entregas próximas."""
    daily = int(daily_minutes or AI_CONFIG["risk"]["default_daily_minutes"])
    window = AI_CONFIG["risk"]["load_window_days"]
    upcoming = [a for a in ranking if 0 <= a.days_left <= window]
    if not upcoming:
        return []
    total = sum(a.remaining_minutes for a in upcoming)
    warnings: list[str] = []
    if len(upcoming) >= AI_CONFIG["risk"]["load_task_count"]:
        warnings.append(
            f"Tienes {len(upcoming)} entregas en los próximos {window} días, que suman "
            f"{format_minutes(total)} de trabajo."
        )
    capacity = window * daily
    if total > capacity:
        warnings.append(
            f"La carga de los próximos {window} días ({format_minutes(total)}) supera tu "
            f"tiempo disponible ({format_minutes(capacity)})."
        )
    return warnings


def build_recommendations(
    tasks: Iterable[Mapping[str, Any]], today: date, daily_minutes: int | None = None
) -> Recommendations:
    """Informe completo: ranking de prioridad, riesgos y avisos de carga."""
    ranking = rank_tasks(tasks, today)
    return Recommendations(
        ranking=ranking,
        risks=assess_risks(ranking, daily_minutes),
        load_warnings=load_warnings(ranking, daily_minutes),
    )


# --------------------------------------------------------------------------- #
# Plan de estudio sugerido
# --------------------------------------------------------------------------- #

def build_study_plan(
    ranking: Sequence[TaskAnalysis],
    today: date,
    daily_minutes: int | None = None,
    horizon_days: int | None = None,
    accepted_items: Iterable[Mapping[str, Any]] = (),
) -> StudyPlan:
    """Propone bloques de estudio para los próximos días.

    Reparte el tiempo que falta de cada tarea, por orden de prioridad, en los días
    anteriores a su entrega y sin superar los minutos disponibles al día. Los
    bloques ya aceptados descuentan capacidad y tiempo pendiente.
    """
    daily = int(daily_minutes or AI_CONFIG["risk"]["default_daily_minutes"])
    horizon = int(horizon_days or AI_CONFIG["plan"]["horizon_days"])
    days = [today + timedelta(days=offset) for offset in range(horizon)]
    capacity = {day: daily for day in days}
    remaining = {analysis.task_id: analysis.remaining_minutes for analysis in ranking}

    for item in accepted_items:
        day = _as_date(item["plan_date"])
        minutes = int(item["minutes"])
        if day in capacity:
            capacity[day] -= minutes
        task_id = int(item["task_id"])
        if task_id in remaining:
            remaining[task_id] = max(remaining[task_id] - minutes, 0)

    blocks: list[PlanBlock] = []
    unplaced: list[UnplacedTask] = []
    for analysis in ranking:
        needed = remaining[analysis.task_id]
        if needed <= 0:
            continue
        # Nunca se planifica después de la entrega; lo atrasado se planifica para hoy.
        last_day = today if analysis.overdue else min(analysis.due_date, days[-1])
        for day in days:
            if needed <= 0 or day > last_day:
                break
            free = capacity[day]
            if free <= 0:
                continue
            minutes = min(free, needed)
            blocks.append(
                PlanBlock(
                    plan_date=day,
                    task_id=analysis.task_id,
                    subject_id=analysis.subject_id,
                    title=analysis.title,
                    subject_name=analysis.subject_name,
                    subject_color=analysis.task.get("subject_color"),
                    minutes=minutes,
                    due_date=analysis.due_date,
                    priority_label=analysis.label,
                )
            )
            capacity[day] -= minutes
            needed -= minutes
        if needed > 0:
            unplaced.append(
                UnplacedTask(
                    task_id=analysis.task_id,
                    title=analysis.title,
                    missing_minutes=needed,
                    due_date=analysis.due_date,
                )
            )
    blocks.sort(key=lambda block: (block.plan_date, block.title))
    return StudyPlan(blocks=blocks, unplaced=unplaced)


# --------------------------------------------------------------------------- #
# Documentación de las reglas (se muestra en la aplicación y en el README)
# --------------------------------------------------------------------------- #

def rules_markdown() -> str:
    """Descripción de la fórmula, los umbrales y las reglas, generada desde AI_CONFIG."""
    weights = AI_CONFIG["weights"]
    thresholds = AI_CONFIG["thresholds"]
    risk = AI_CONFIG["risk"]
    plan = AI_CONFIG["plan"]
    return f"""
**Fórmula de prioridad** (solo para tareas pendientes o en progreso):

`prioridad = {_decimal(weights['urgency'])} × urgencia + {_decimal(weights['difficulty'])} × dificultad + {_decimal(weights['effort'])} × esfuerzo`

- **Urgencia:** {_decimal(1)} si la entrega es hoy o ya ha pasado; baja de forma lineal
  hasta {_decimal(0)} cuando faltan {AI_CONFIG['urgency_horizon_days']} días o más.
- **Dificultad:** baja = {_decimal(0)}; media = {_decimal(0.5)}; alta = {_decimal(1)}.
- **Esfuerzo:** tiempo estimado dividido entre {AI_CONFIG['effort_max_minutes']} min
  (máximo {_decimal(1)}).
- **Etiqueta:** alta a partir de {_decimal(thresholds['alta'])}; media a partir de
  {_decimal(thresholds['media'])}; por debajo, baja.
- **Atrasadas:** una tarea vencida y no completada recibe prioridad alta, se marca como
  atrasada y se coloca la primera.
- **Prioridad manual:** si ajustas la prioridad en la tarea, se usa esa etiqueta y su
  puntuación equivalente (baja {_decimal(AI_CONFIG['manual_priority_scores']['baja'])},
  media {_decimal(AI_CONFIG['manual_priority_scores']['media'])},
  alta {_decimal(AI_CONFIG['manual_priority_scores']['alta'])}).

**Orden de recomendación:** tareas atrasadas primero; después, de mayor a menor
puntuación; en caso de empate, por fecha límite más próxima.

**Riesgo de retraso** (reglas, no una predicción):

- Fecha límite superada y tarea sin completar: **atrasada, riesgo alto**.
- Tiempo disponible menor que el tiempo que falta: **riesgo alto**.
- Tiempo disponible menor que {risk['tight_ratio']} veces el tiempo que falta: **riesgo medio**.
- En el resto de casos: **riesgo bajo**.

El tiempo disponible es (días hasta la entrega + 1) × minutos disponibles al día, menos
los minutos de las tareas más prioritarias que vencen antes. El tiempo que falta es el
estimado menos lo ya estudiado en sesiones vinculadas a la tarea.

**Aviso de carga:** {risk['load_task_count']} o más entregas en los próximos
{risk['load_window_days']} días, o una carga que supere el tiempo disponible en esa ventana.

**Plan sugerido:** reparte el tiempo que falta de cada tarea, por orden de prioridad, en
los próximos {plan['horizon_days']} días (configurable entre {plan['min_days']} y
{plan['max_days']}), sin superar los minutos diarios y sin pasar de la fecha de entrega.
"""
