"""Acceso a datos de StudySmart (SQLite).

Aquí se concentran la conexión, la creación del esquema y todas las operaciones
de lectura y escritura. La interfaz nunca ejecuta SQL directamente: llama a las
funciones de este módulo, que usan consultas parametrizadas y filtran siempre
por usuario para que nadie vea datos ajenos.
"""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "studysmart.db"

TASK_TYPES = ("tarea", "trabajo", "examen", "otro")
TASK_STATUSES = ("pendiente", "en_progreso", "completada")
DIFFICULTY_LEVELS = ("baja", "media", "alta")
PRIORITY_LEVELS = ("baja", "media", "alta")
PLAN_STATUSES = ("accepted", "ignored")

MAX_ESTIMATED_MINUTES = 1440
MAX_SESSION_MINUTES = 1440
MIN_DAILY_MINUTES = 15
MAX_DAILY_MINUTES = 1440
DEFAULT_DAILY_MINUTES = 120

COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")


class ValidationError(Exception):
    """Error en los datos de entrada. La interfaz lo muestra tal cual al usuario."""


# --------------------------------------------------------------------------- #
# Conexión y esquema
# --------------------------------------------------------------------------- #

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    daily_available_minutes INTEGER NOT NULL DEFAULT 120
        CHECK (daily_available_minutes BETWEEN 15 AND 1440),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    color TEXT,
    description TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT,
    task_type TEXT NOT NULL CHECK (task_type IN ('tarea', 'trabajo', 'examen', 'otro')),
    due_date TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK (difficulty IN ('baja', 'media', 'alta')),
    estimated_minutes INTEGER NOT NULL CHECK (estimated_minutes > 0),
    priority_override TEXT CHECK (priority_override IN ('baja', 'media', 'alta')),
    status TEXT NOT NULL DEFAULT 'pendiente'
        CHECK (status IN ('pendiente', 'en_progreso', 'completada')),
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS study_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    session_date TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_plan_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_date TEXT NOT NULL,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    minutes INTEGER NOT NULL CHECK (minutes > 0),
    status TEXT NOT NULL CHECK (status IN ('accepted', 'ignored')),
    created_at TEXT NOT NULL,
    UNIQUE (user_id, plan_date, task_id)
);

CREATE INDEX IF NOT EXISTS idx_subjects_user ON subjects(user_id);
CREATE INDEX IF NOT EXISTS idx_tasks_user_due ON tasks(user_id, due_date);
CREATE INDEX IF NOT EXISTS idx_sessions_user_date ON study_sessions(user_id, session_date);
CREATE INDEX IF NOT EXISTS idx_plan_user_date ON study_plan_items(user_id, plan_date);
"""

# Columnas añadidas después de la primera versión del esquema.
MIGRATIONS = (
    ("users", "daily_available_minutes", "INTEGER NOT NULL DEFAULT 120"),
    ("tasks", "priority_override", "TEXT"),
)


def get_db_path() -> Path:
    """Ruta de la base de datos. La variable STUDYSMART_DB permite usar otra (pruebas)."""
    override = os.environ.get("STUDYSMART_DB")
    return Path(override) if override else DEFAULT_DB_PATH


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Crea las tablas si no existen y aplica las migraciones pendientes."""
    with get_connection() as conn:
        conn.executescript(SCHEMA)
        for table, column, definition in MIGRATIONS:
            columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


# --------------------------------------------------------------------------- #
# Utilidades internas
# --------------------------------------------------------------------------- #

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _to_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _clean_text(value: Any, field: str, max_length: int, *, required: bool = False) -> str | None:
    text = (value or "").strip()
    if required and not text:
        raise ValidationError(f"El campo «{field}» es obligatorio.")
    if len(text) > max_length:
        raise ValidationError(f"El campo «{field}» no puede superar los {max_length} caracteres.")
    return text or None


def _to_minutes(value: Any, field: str, maximum: int) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"El campo «{field}» debe ser un número entero de minutos.") from None
    if not 1 <= minutes <= maximum:
        raise ValidationError(f"El campo «{field}» debe estar entre 1 y {maximum} minutos.")
    return minutes


def _task_from_row(row: sqlite3.Row) -> dict[str, Any]:
    task = dict(row)
    task["due_date"] = _to_date(task["due_date"])
    task["completed_at"] = _to_date(task.get("completed_at"))
    task["logged_minutes"] = int(task.get("logged_minutes") or 0)
    return task


def _require_subject(conn: sqlite3.Connection, user_id: int, subject_id: Any) -> int:
    try:
        subject_id = int(subject_id)
    except (TypeError, ValueError):
        raise ValidationError("Selecciona una asignatura válida.") from None
    row = conn.execute(
        "SELECT id FROM subjects WHERE id = ? AND user_id = ?", (subject_id, user_id)
    ).fetchone()
    if row is None:
        raise ValidationError("Selecciona una asignatura válida.")
    return subject_id


def _require_task(
    conn: sqlite3.Connection, user_id: int, task_id: Any, *, subject_id: int | None = None
) -> int:
    try:
        task_id = int(task_id)
    except (TypeError, ValueError):
        raise ValidationError("Selecciona una tarea válida.") from None
    row = conn.execute(
        "SELECT id, subject_id FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id)
    ).fetchone()
    if row is None:
        raise ValidationError("Selecciona una tarea válida.")
    if subject_id is not None and row["subject_id"] != subject_id:
        raise ValidationError("La tarea seleccionada no pertenece a esa asignatura.")
    return task_id


def _validate_task(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    subject_id: Any,
    title: Any,
    task_type: Any,
    due_date: Any,
    difficulty: Any,
    estimated_minutes: Any,
    status: Any,
    priority_override: Any = None,
    description: Any = None,
) -> dict[str, Any]:
    if task_type not in TASK_TYPES:
        raise ValidationError("Selecciona un tipo de actividad válido.")
    if difficulty not in DIFFICULTY_LEVELS:
        raise ValidationError("Selecciona una dificultad válida.")
    if status not in TASK_STATUSES:
        raise ValidationError("Selecciona un estado válido.")
    if priority_override in ("", "auto"):
        priority_override = None
    if priority_override is not None and priority_override not in PRIORITY_LEVELS:
        raise ValidationError("Selecciona una prioridad válida.")
    due = _to_date(due_date)
    if due is None:
        raise ValidationError("Indica una fecha límite válida.")
    return {
        "subject_id": _require_subject(conn, user_id, subject_id),
        "title": _clean_text(title, "Título", 200, required=True),
        "description": _clean_text(description, "Descripción", 2000),
        "task_type": task_type,
        "due_date": due.isoformat(),
        "difficulty": difficulty,
        "estimated_minutes": _to_minutes(
            estimated_minutes, "Tiempo estimado", MAX_ESTIMATED_MINUTES
        ),
        "priority_override": priority_override,
        "status": status,
    }


# --------------------------------------------------------------------------- #
# Usuarios
# --------------------------------------------------------------------------- #

def create_user(username: str, password_hash: str) -> int:
    with get_connection() as conn:
        try:
            cursor = conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, password_hash, _now()),
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError("Ya existe una cuenta con ese nombre de usuario.") from exc
        return int(cursor.lastrowid)


def get_user(user_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, username, daily_available_minutes, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return dict(row) if row else None


def get_user_by_username(username: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, username, password_hash, daily_available_minutes, created_at "
            "FROM users WHERE username = ?",
            ((username or "").strip(),),
        ).fetchone()
    return dict(row) if row else None


def update_daily_available_minutes(user_id: int, minutes: Any) -> None:
    try:
        value = int(minutes)
    except (TypeError, ValueError):
        raise ValidationError("El tiempo disponible debe ser un número entero de minutos.") from None
    if not MIN_DAILY_MINUTES <= value <= MAX_DAILY_MINUTES:
        raise ValidationError(
            f"El tiempo disponible debe estar entre {MIN_DAILY_MINUTES} y {MAX_DAILY_MINUTES} minutos."
        )
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET daily_available_minutes = ? WHERE id = ?", (value, user_id)
        )


# --------------------------------------------------------------------------- #
# Asignaturas
# --------------------------------------------------------------------------- #

def list_subjects(user_id: int) -> list[dict[str, Any]]:
    """Asignaturas del usuario con el número de tareas y el tiempo estudiado."""
    sql = """
        SELECT s.id, s.name, s.color, s.description, s.created_at,
               COUNT(t.id) AS task_count,
               COALESCE(SUM(CASE WHEN t.status != 'completada' THEN 1 ELSE 0 END), 0) AS pending_count,
               COALESCE((
                   SELECT SUM(ss.duration_minutes)
                   FROM study_sessions ss
                   WHERE ss.subject_id = s.id AND ss.user_id = s.user_id
               ), 0) AS studied_minutes
        FROM subjects s
        LEFT JOIN tasks t ON t.subject_id = s.id AND t.user_id = s.user_id
        WHERE s.user_id = ?
        GROUP BY s.id
        ORDER BY s.name COLLATE NOCASE
    """
    with get_connection() as conn:
        rows = conn.execute(sql, (user_id,)).fetchall()
    subjects = []
    for row in rows:
        subject = dict(row)
        subject["pending_count"] = int(subject["pending_count"])
        subject["task_count"] = int(subject["task_count"])
        subject["studied_minutes"] = int(subject["studied_minutes"])
        subjects.append(subject)
    return subjects


def get_subject(user_id: int, subject_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, name, color, description, created_at FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
    return dict(row) if row else None


def _validate_subject(name: Any, color: Any, description: Any) -> tuple[str, str | None, str | None]:
    clean_name = _clean_text(name, "Nombre", 80, required=True)
    clean_color = (color or "").strip() or None
    if clean_color is not None and not COLOR_PATTERN.fullmatch(clean_color):
        raise ValidationError("El color debe tener el formato #RRGGBB.")
    return clean_name, clean_color, _clean_text(description, "Descripción", 500)


def create_subject(
    user_id: int, name: str, color: str | None = None, description: str | None = None
) -> int:
    clean_name, clean_color, clean_description = _validate_subject(name, color, description)
    with get_connection() as conn:
        try:
            cursor = conn.execute(
                "INSERT INTO subjects (user_id, name, color, description, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, clean_name, clean_color, clean_description, _now()),
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError("Ya tienes una asignatura con ese nombre.") from exc
        return int(cursor.lastrowid)


def update_subject(
    user_id: int,
    subject_id: int,
    name: str,
    color: str | None = None,
    description: str | None = None,
) -> None:
    clean_name, clean_color, clean_description = _validate_subject(name, color, description)
    with get_connection() as conn:
        try:
            cursor = conn.execute(
                "UPDATE subjects SET name = ?, color = ?, description = ? WHERE id = ? AND user_id = ?",
                (clean_name, clean_color, clean_description, subject_id, user_id),
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError("Ya tienes una asignatura con ese nombre.") from exc
        if cursor.rowcount == 0:
            raise ValidationError("La asignatura no existe.")


def count_subject_dependencies(user_id: int, subject_id: int) -> dict[str, int]:
    """Cuántas tareas y sesiones se borrarán al eliminar una asignatura."""
    with get_connection() as conn:
        tasks = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE subject_id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()[0]
        sessions = conn.execute(
            "SELECT COUNT(*) FROM study_sessions WHERE subject_id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()[0]
    return {"tasks": int(tasks), "sessions": int(sessions)}


def delete_subject(user_id: int, subject_id: int) -> None:
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM subjects WHERE id = ? AND user_id = ?", (subject_id, user_id)
        )
        if cursor.rowcount == 0:
            raise ValidationError("La asignatura no existe.")


# --------------------------------------------------------------------------- #
# Tareas, trabajos y exámenes
# --------------------------------------------------------------------------- #

def list_tasks(user_id: int) -> list[dict[str, Any]]:
    """Todas las tareas del usuario, con su asignatura y los minutos ya estudiados."""
    sql = """
        SELECT t.id, t.subject_id, t.title, t.description, t.task_type, t.due_date,
               t.difficulty, t.estimated_minutes, t.priority_override, t.status,
               t.created_at, t.completed_at,
               s.name AS subject_name, s.color AS subject_color,
               COALESCE((
                   SELECT SUM(ss.duration_minutes)
                   FROM study_sessions ss
                   WHERE ss.task_id = t.id AND ss.user_id = t.user_id
               ), 0) AS logged_minutes
        FROM tasks t
        JOIN subjects s ON s.id = t.subject_id
        WHERE t.user_id = ?
        ORDER BY t.due_date ASC, t.id ASC
    """
    with get_connection() as conn:
        rows = conn.execute(sql, (user_id,)).fetchall()
    return [_task_from_row(row) for row in rows]


def get_task(user_id: int, task_id: int) -> dict[str, Any] | None:
    for task in list_tasks(user_id):
        if task["id"] == task_id:
            return task
    return None


def create_task(
    user_id: int,
    *,
    subject_id: int,
    title: str,
    task_type: str,
    due_date: date,
    difficulty: str,
    estimated_minutes: int,
    status: str = "pendiente",
    priority_override: str | None = None,
    description: str | None = None,
    completed_at: date | None = None,
) -> int:
    """Crea una tarea. ``completed_at`` solo se admite en tareas ya completadas."""
    with get_connection() as conn:
        data = _validate_task(
            conn,
            user_id,
            subject_id=subject_id,
            title=title,
            task_type=task_type,
            due_date=due_date,
            difficulty=difficulty,
            estimated_minutes=estimated_minutes,
            status=status,
            priority_override=priority_override,
            description=description,
        )
        if data["status"] != "completada":
            if completed_at is not None:
                raise ValidationError(
                    "Solo se puede indicar la fecha de finalización en tareas completadas."
                )
            completed_value = None
        else:
            completed_value = (_to_date(completed_at) or date.today()).isoformat()
        cursor = conn.execute(
            """
            INSERT INTO tasks (user_id, subject_id, title, description, task_type, due_date,
                               difficulty, estimated_minutes, priority_override, status,
                               created_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id, data["subject_id"], data["title"], data["description"],
                data["task_type"], data["due_date"], data["difficulty"],
                data["estimated_minutes"], data["priority_override"], data["status"],
                _now(), completed_value,
            ),
        )
        return int(cursor.lastrowid)


def update_task(
    user_id: int,
    task_id: int,
    *,
    subject_id: int,
    title: str,
    task_type: str,
    due_date: date,
    difficulty: str,
    estimated_minutes: int,
    status: str,
    priority_override: str | None = None,
    description: str | None = None,
) -> None:
    with get_connection() as conn:
        data = _validate_task(
            conn,
            user_id,
            subject_id=subject_id,
            title=title,
            task_type=task_type,
            due_date=due_date,
            difficulty=difficulty,
            estimated_minutes=estimated_minutes,
            status=status,
            priority_override=priority_override,
            description=description,
        )
        current = conn.execute(
            "SELECT status, completed_at FROM tasks WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        ).fetchone()
        if current is None:
            raise ValidationError("La tarea no existe.")
        if data["status"] == "completada":
            completed_at = current["completed_at"] or date.today().isoformat()
        else:
            completed_at = None
        conn.execute(
            """
            UPDATE tasks
            SET subject_id = ?, title = ?, description = ?, task_type = ?, due_date = ?,
                difficulty = ?, estimated_minutes = ?, priority_override = ?, status = ?,
                completed_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                data["subject_id"], data["title"], data["description"], data["task_type"],
                data["due_date"], data["difficulty"], data["estimated_minutes"],
                data["priority_override"], data["status"], completed_at, task_id, user_id,
            ),
        )
        if data["status"] == "completada":
            conn.execute(
                "DELETE FROM study_plan_items WHERE task_id = ? AND user_id = ?",
                (task_id, user_id),
            )


def set_task_status(user_id: int, task_id: int, status: str) -> None:
    if status not in TASK_STATUSES:
        raise ValidationError("Selecciona un estado válido.")
    with get_connection() as conn:
        current = conn.execute(
            "SELECT status, completed_at FROM tasks WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        ).fetchone()
        if current is None:
            raise ValidationError("La tarea no existe.")
        if status == "completada":
            completed_at = current["completed_at"] or date.today().isoformat()
        else:
            completed_at = None
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ? AND user_id = ?",
            (status, completed_at, task_id, user_id),
        )
        if status == "completada":
            conn.execute(
                "DELETE FROM study_plan_items WHERE task_id = ? AND user_id = ?",
                (task_id, user_id),
            )


def delete_task(user_id: int, task_id: int) -> None:
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id)
        )
        if cursor.rowcount == 0:
            raise ValidationError("La tarea no existe.")


# --------------------------------------------------------------------------- #
# Sesiones de estudio
# --------------------------------------------------------------------------- #

def list_sessions(user_id: int, limit: int | None = None) -> list[dict[str, Any]]:
    sql = """
        SELECT ss.id, ss.subject_id, ss.task_id, ss.session_date, ss.duration_minutes, ss.notes,
               s.name AS subject_name, s.color AS subject_color, t.title AS task_title
        FROM study_sessions ss
        JOIN subjects s ON s.id = ss.subject_id
        LEFT JOIN tasks t ON t.id = ss.task_id
        WHERE ss.user_id = ?
        ORDER BY ss.session_date DESC, ss.id DESC
    """
    params: list[Any] = [user_id]
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    sessions = []
    for row in rows:
        session = dict(row)
        session["session_date"] = _to_date(session["session_date"])
        sessions.append(session)
    return sessions


def create_session(
    user_id: int,
    *,
    subject_id: int,
    session_date: date,
    duration_minutes: int,
    task_id: int | None = None,
    notes: str | None = None,
) -> int:
    with get_connection() as conn:
        clean_subject = _require_subject(conn, user_id, subject_id)
        clean_task = (
            _require_task(conn, user_id, task_id, subject_id=clean_subject)
            if task_id not in (None, "", 0)
            else None
        )
        day = _to_date(session_date)
        if day is None:
            raise ValidationError("Indica una fecha de sesión válida.")
        minutes = _to_minutes(duration_minutes, "Duración", MAX_SESSION_MINUTES)
        clean_notes = _clean_text(notes, "Notas", 1000)
        cursor = conn.execute(
            """
            INSERT INTO study_sessions (user_id, subject_id, task_id, session_date,
                                        duration_minutes, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, clean_subject, clean_task, day.isoformat(), minutes, clean_notes, _now()),
        )
        return int(cursor.lastrowid)


def delete_session(user_id: int, session_id: int) -> None:
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM study_sessions WHERE id = ? AND user_id = ?", (session_id, user_id)
        )
        if cursor.rowcount == 0:
            raise ValidationError("La sesión no existe.")


# --------------------------------------------------------------------------- #
# Plan de estudio (propuestas aceptadas o ignoradas)
# --------------------------------------------------------------------------- #

def list_plan_items(user_id: int) -> list[dict[str, Any]]:
    sql = """
        SELECT p.id, p.plan_date, p.subject_id, p.task_id, p.minutes, p.status,
               t.title AS task_title, t.due_date AS task_due_date,
               s.name AS subject_name, s.color AS subject_color
        FROM study_plan_items p
        JOIN tasks t ON t.id = p.task_id
        JOIN subjects s ON s.id = p.subject_id
        WHERE p.user_id = ?
        ORDER BY p.plan_date ASC, p.id ASC
    """
    with get_connection() as conn:
        rows = conn.execute(sql, (user_id,)).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["plan_date"] = _to_date(item["plan_date"])
        item["task_due_date"] = _to_date(item["task_due_date"])
        items.append(item)
    return items


def save_plan_item(
    user_id: int,
    *,
    plan_date: date,
    subject_id: int,
    task_id: int,
    minutes: int,
    status: str,
) -> None:
    if status not in PLAN_STATUSES:
        raise ValidationError("Estado de propuesta no válido.")
    with get_connection() as conn:
        clean_task = _require_task(conn, user_id, task_id)
        clean_subject = _require_subject(conn, user_id, subject_id)
        day = _to_date(plan_date)
        if day is None:
            raise ValidationError("Indica una fecha válida para el plan.")
        clean_minutes = _to_minutes(minutes, "Duración", MAX_SESSION_MINUTES)
        conn.execute(
            """
            INSERT INTO study_plan_items (user_id, plan_date, subject_id, task_id, minutes, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, plan_date, task_id)
            DO UPDATE SET minutes = excluded.minutes, status = excluded.status
            """,
            (user_id, day.isoformat(), clean_subject, clean_task, clean_minutes, status, _now()),
        )


def delete_plan_item(user_id: int, item_id: int) -> None:
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM study_plan_items WHERE id = ? AND user_id = ?", (item_id, user_id)
        )


def clear_ignored_plan_items(user_id: int) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM study_plan_items WHERE user_id = ? AND status = 'ignored'", (user_id,)
        )
        return cursor.rowcount


# --------------------------------------------------------------------------- #
# Estado general
# --------------------------------------------------------------------------- #

def user_has_data(user_id: int) -> bool:
    """Indica si el usuario ya tiene asignaturas o tareas (para no pisar datos reales)."""
    with get_connection() as conn:
        subjects = conn.execute(
            "SELECT COUNT(*) FROM subjects WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        tasks = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
    return bool(subjects or tasks)
