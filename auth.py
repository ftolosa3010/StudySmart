"""Autenticación de StudySmart: registro, inicio de sesión y sesión activa.

Las contraseñas nunca se guardan en texto plano: se almacenan como hash
PBKDF2-HMAC-SHA256 con sal aleatoria y se comparan en tiempo constante.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Any

import streamlit as st

from database import ValidationError, create_user, get_user, get_user_by_username

HASH_ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 600_000
SALT_BYTES = 16

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.@-]{3,50}$")
MIN_PASSWORD_LENGTH = 8

# Hash ficticio para gastar el mismo tiempo de cálculo cuando el usuario no existe.
_DUMMY_HASH = f"{HASH_ALGORITHM}${PBKDF2_ITERATIONS}$00$00"


# --------------------------------------------------------------------------- #
# Contraseñas
# --------------------------------------------------------------------------- #

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"{HASH_ALGORITHM}${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored_hash.split("$")
        if algorithm != HASH_ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


# --------------------------------------------------------------------------- #
# Registro e inicio de sesión
# --------------------------------------------------------------------------- #

def register_user(username: str, password: str, confirm_password: str) -> dict[str, Any]:
    username = (username or "").strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValidationError(
            "El usuario debe tener entre 3 y 50 caracteres y solo puede incluir "
            "letras, números y los signos . _ - @"
        )
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres."
        )
    if password != confirm_password:
        raise ValidationError("Las contraseñas no coinciden.")
    user_id = create_user(username, hash_password(password))
    user = get_user(user_id)
    if user is None:  # pragma: no cover - no debería ocurrir
        raise ValidationError("No se ha podido crear la cuenta.")
    return user


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    user = get_user_by_username(username or "")
    if user is None:
        # Se calcula un hash igualmente para que el tiempo de respuesta no delate
        # si el usuario existe o no.
        verify_password(password or "", _DUMMY_HASH)
        return None
    if not verify_password(password or "", user["password_hash"]):
        return None
    user.pop("password_hash", None)
    return user


# --------------------------------------------------------------------------- #
# Sesión en la aplicación
# --------------------------------------------------------------------------- #

def login_user(user: dict[str, Any]) -> None:
    st.session_state["user_id"] = user["id"]
    st.session_state["username"] = user["username"]


def logout_user() -> None:
    for key in ("user_id", "username", "daily_minutes"):
        st.session_state.pop(key, None)


def current_user() -> dict[str, Any] | None:
    """Devuelve el usuario de la sesión, o None si no hay sesión válida."""
    user_id = st.session_state.get("user_id")
    if user_id is None:
        return None
    user = get_user(user_id)
    if user is None:
        logout_user()
        return None
    return user


def require_login() -> dict[str, Any]:
    """Garantiza que la página solo se muestra con sesión iniciada."""
    user = current_user()
    if user is None:
        st.warning("Inicia sesión para acceder a esta página.")
        st.switch_page("app.py")
    return user
