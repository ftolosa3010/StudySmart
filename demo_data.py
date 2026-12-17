"""Datos ficticios de demostración.

Son opcionales y nunca sobrescriben datos reales: solo se cargan en cuentas que
no tienen asignaturas ni tareas. Todas las fechas son relativas al día en que se
cargan, para que la demostración siempre tenga entregas próximas.

Uso desde la aplicación: al crear la cuenta, marca «Cargar datos de demostración».
Uso desde el terminal: ``python demo_data.py`` crea la cuenta ``demo`` (contraseña
``demo1234``) y carga sus datos.
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from database import (
    ValidationError,
    create_session,
    create_subject,
    create_task,
    get_user_by_username,
    init_db,
    user_has_data,
)

# (nombre, color, descripción)
DEMO_SUBJECTS = (
    ("Matemáticas", "#2563EB", "Álgebra, geometría y análisis."),
    ("Historia", "#D97706", "Historia contemporánea."),
    ("Inglés", "#16A34A", "Gramática, vocabulario y comprensión."),
    ("Programación", "#7C3AED", "Python, estructuras de datos y prácticas."),
)

# Tareas pendientes: (asignatura, título, tipo, dificultad, días hasta la entrega,
# minutos estimados, estado, descripción)
DEMO_TASKS = (
    (
        "Matemáticas", "Ejercicios del tema 4", "tarea", "alta", 2, 120, "pendiente",
        "Ejercicios 1 a 10 del tema 4.",
    ),
    (
        "Historia", "Resumen de la Revolución Industrial", "trabajo", "media", 5, 90,
        "en_progreso", "Extensión máxima: 2 páginas.",
    ),
    (
        "Inglés", "Preparar vocabulario", "tarea", "baja", 8, 30, "pendiente",
        "Unidad 5: 40 palabras nuevas.",
    ),
    (
        "Programación", "Práctica de funciones", "trabajo", "alta", 1, 180, "pendiente",
        "Entregar el archivo funciones.py con sus pruebas.",
    ),
    (
        "Matemáticas", "Examen parcial de álgebra", "examen", "media", 6, 90, "pendiente",
        "Temas 1 a 4.",
    ),
)

# Tareas ya completadas para que las estadísticas tengan datos:
# (asignatura, título, tipo, dificultad, días hasta la entrega, minutos, días de
# diferencia entre la entrega y la finalización; negativo = antes de tiempo)
DEMO_COMPLETED = (
    ("Historia", "Lectura del tema 3", "tarea", "baja", -10, 45, -1),
    ("Programación", "Entrega de práctica 1", "trabajo", "media", -6, 150, 1),
    ("Inglés", "Ejercicios de vocabulario unidad 2", "tarea", "baja", -3, 40, -1),
    ("Matemáticas", "Control de fracciones", "examen", "media", -1, 90, 0),
)

# Sesiones: (asignatura, días atrás, minutos, tarea relacionada, notas)
DEMO_SESSIONS = (
    ("Programación", 0, 45, None, "Repaso de funciones y pruebas."),
    ("Programación", 1, 60, None, "Funciones recursivas."),
    ("Matemáticas", 2, 90, None, "Ejercicios 1 a 6 del tema 4."),
    ("Inglés", 3, 45, None, "Repaso de vocabulario."),
    ("Historia", 4, 60, "Resumen de la Revolución Industrial", "Lectura y esquema inicial."),
    ("Programación", 6, 120, "Entrega de práctica 1", "Últimos ajustes y entrega."),
    ("Matemáticas", 8, 60, None, "Repaso de fracciones."),
    ("Historia", 10, 45, "Lectura del tema 3", "Lectura del tema."),
    ("Inglés", 12, 30, None, "Comprensión oral y vocabulario."),
    ("Programación", 15, 90, None, "Práctica con listas."),
    ("Matemáticas", 17, 75, None, "Ejercicios de álgebra."),
    ("Historia", 20, 60, None, "Esquema del tema 2."),
    ("Inglés", 22, 45, None, "Gramática: tiempos verbales."),
)


def load_demo_data(user_id: int, today: date | None = None) -> None:
    """Carga los datos de ejemplo en una cuenta vacía. Lanza ValidationError si ya tiene datos."""
    if user_has_data(user_id):
        raise ValidationError(
            "Esta cuenta ya tiene datos. Los datos de demostración solo se cargan "
            "en cuentas vacías para no sobrescribir información real."
        )
    today = today or date.today()

    subject_ids: dict[str, int] = {}
    for name, color, description in DEMO_SUBJECTS:
        subject_ids[name] = create_subject(user_id, name, color, description)

    task_ids: dict[str, int] = {}
    for subject, title, task_type, difficulty, days, minutes, status, description in DEMO_TASKS:
        task_ids[title] = create_task(
            user_id,
            subject_id=subject_ids[subject],
            title=title,
            task_type=task_type,
            due_date=today + timedelta(days=days),
            difficulty=difficulty,
            estimated_minutes=minutes,
            status=status,
            description=description,
        )

    for subject, title, task_type, difficulty, days, minutes, delay in DEMO_COMPLETED:
        due = today + timedelta(days=days)
        task_ids[title] = create_task(
            user_id,
            subject_id=subject_ids[subject],
            title=title,
            task_type=task_type,
            due_date=due,
            difficulty=difficulty,
            estimated_minutes=minutes,
            status="completada",
            completed_at=due + timedelta(days=delay),
        )

    for subject, days_ago, minutes, task_title, notes in DEMO_SESSIONS:
        create_session(
            user_id,
            subject_id=subject_ids[subject],
            session_date=today - timedelta(days=days_ago),
            duration_minutes=minutes,
            task_id=task_ids.get(task_title) if task_title else None,
            notes=notes,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Crea una cuenta de demostración y carga sus datos de ejemplo."
    )
    parser.add_argument("--user", default="demo", help="Nombre de usuario (por defecto: demo)")
    parser.add_argument(
        "--password", default="demo1234", help="Contraseña (por defecto: demo1234)"
    )
    args = parser.parse_args()

    from auth import register_user  # importación diferida: solo el terminal necesita Streamlit

    init_db()
    user = get_user_by_username(args.user)
    if user is None:
        user = register_user(args.user, args.password, args.password)
        print(f"Cuenta «{args.user}» creada.")
    try:
        load_demo_data(user["id"])
    except ValidationError as exc:
        print(f"No se han cargado datos: {exc}")
    else:
        print("Datos de demostración cargados.")


if __name__ == "__main__":
    main()
